"""End-to-end Markov decision pipeline orchestration."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone

from markov.data.ddragon import (
    item_name,
    load_champion_classes,
    load_champions,
    load_item_details,
    load_patches,
    path_name,
)
from markov.data.lolalytics import (
    choose_start_items,
    fetch_baseline,
    fetch_champion_page,
    fetch_counters,
    fetch_itemsets,
    fetch_past_itemsets,
    parse_runes,
    parse_skill_order,
    resolve_live_patch,
)
from markov.engine.aggregation import (
    actually_built,
    apply_share_floor,
    champion_sample_n,
    depth_baseline,
    scale_sample_floors,
)
from markov.engine.backtest import previous_patches
from markov.engine.carryover import CarriedEvidence, build_evidence
from markov.engine.compat import ItemCompatibility
from markov.engine.evidence import choose_core, local_check
from markov.engine.evolution import (
    get_early_components,
    track_evolution_progress,
)
from markov.engine.gem_hunter import gem_search_config, hunt_gem_paths
from markov.engine.grid import compute_hyper_grid, select_hyperparams
from markov.engine.math_utils import score, score_path
from markov.engine.pooling import (
    FETCH_WORKERS,
    disjoint_plus_tier,
    drop_unsold,
    fetch_earlier,
    fetch_pooled,
    pool_tiers_for,
    shares_games,
)
from markov.engine.stagewise import joint_finish, live_matchup_branches, rank_paths
from markov.engine.validation import (
    active_blacklist,
    last_finish,
    last_selected_core,
    load_history,
)


def _load_sample(
    cfg: dict, tiers: list[str], pool_region: str
) -> tuple[dict, dict, list[str], str]:
    """Loads the scored sample. Returns (pooled, own rank, ranks used, region used).

    In the first hours of a patch there is almost nothing to score. The previous
    patch is then scored instead and ``cfg["patch"]`` is moved back to it. A rank that
    is thin on both patches is scored on whichever has more games.
    """
    region = str(cfg["region"])
    floor = float(cfg.get("min_patch_games", 2000))
    live = cfg["patch"]
    error: Exception | None = None
    best: tuple[float, str, tuple[dict, dict, list[str], str]] | None = None
    for patch in [live] + previous_patches(live, 1, load_patches()):
        cfg["patch"] = patch
        for tier_list, area in ((tiers, pool_region), ([cfg["tier"]], region)):
            try:
                pooled, own, used = fetch_pooled(cfg, fetch_itemsets, tier_list, area)
            except Exception as exc:
                error = exc
                print(f"  {area.upper()} sample for patch {patch} failed ({exc}).")
                continue
            games = champion_sample_n(pooled)
            if games > (best[0] if best else 0.0):
                best = (games, patch, (pooled, own, used, area))
            break
        if best and best[0] >= floor:
            break
    if best is None:
        raise RuntimeError(
            f"No games for {cfg['tier']} {cfg['champion']} on patch {live}."
            + (f" Last error: {error}" if error else "")
        )
    games, cfg["patch"], sample = best
    if cfg["patch"] != live:
        print(f"Patch {live} has too few games so far; scoring patch {cfg['patch']}.")
    if games < floor:
        print(f"Thin sample: {games:.0f} games. Expect wide intervals, or pick a broader rank.")
    return sample


def _load_prior(cfg: dict) -> dict:
    """Loads the higher-rank sample, falling back to its second region."""
    try:
        return fetch_itemsets(cfg, cfg["prior_tier"], cfg["prior_region"])
    except Exception as exc:
        print(f"Primary prior failed ({exc}); using {cfg['fallback_prior_region']}.")
        try:
            return fetch_itemsets(cfg, cfg["prior_tier"], cfg["fallback_prior_region"])
        except Exception as second:
            print(f"No higher-rank sample ({second}); scoring without it.")
            return {}


def build_decision(
    cfg: dict,
    items: dict[int, str],
    item_details: dict[str, dict] | None = None,
) -> tuple[dict, dict, float, float, float, CarriedEvidence]:
    """Main decision pipeline: fetches data, scores paths, evaluates evolutions, and selects build."""
    item_details = item_details or {}
    html = fetch_champion_page(cfg)
    cfg["patch"] = resolve_live_patch(cfg, html or None)

    # Likelihood: the chosen rank and its neighbours, pooled over every region. One
    # rank in one region is too thin to separate builds (a 1pp gap needs ~40k games
    # per build). Region does not change which builds win, and adjacent ranks agree
    # closely enough that pooling them predicts the chosen rank better than it alone.
    region = str(cfg["region"])
    pool_region = str(cfg.get("pool_region") or region)
    pool_tiers = pool_tiers_for(
        cfg["tier"],
        int(cfg.get("pool_tier_span", 1)),
        exclude={str(cfg.get("prior_tier") or "")},
    )
    band = "+".join(t.title() for t in pool_tiers)
    print(f"Fetching {band} {pool_region.upper()} item sets (pooled sample)...")
    live_patch = cfg["patch"]
    silver, own_rank, pool_tiers, pool_region = _load_sample(cfg, pool_tiers, pool_region)
    if cfg["patch"] != live_patch:
        # Last patch's builds are about to be played on this patch's shop.
        item_details = load_item_details(refresh=True) or item_details
        silver, own_rank = (drop_unsold(row, item_details) for row in (silver, own_rank))

    print(
        f"Fetching {cfg['tier'].title()} {region.upper()} (local check), "
        f"{cfg['prior_tier'].title()} {cfg['prior_region'].upper()} (higher rank), counters..."
    )
    with ThreadPoolExecutor(FETCH_WORKERS) as pool:
        local_job = (
            pool.submit(fetch_itemsets, cfg, cfg["tier"], region) if pool_region != region else None
        )
        prior_job = pool.submit(_load_prior, cfg)
        counter_job = pool.submit(fetch_counters, cfg)
    local = None
    if local_job is not None:
        try:
            local = local_job.result()
        except Exception as exc:
            print(f"Local sample failed ({exc}); skipping the local check.")
    prior = prior_job.result()

    # Earlier patches measured mostly the same builds. Their evidence is carried
    # forward, discounted for the drift between patches (see ``carryover``).
    count = int(cfg.get("carry_patches", 4))
    wanted = list(reversed(previous_patches(cfg["patch"], count, load_patches()))) if count > 0 else []
    earlier: list[tuple[str, dict]] = []
    if wanted:
        print(f"Loading earlier patches {', '.join(wanted)} (kept on disk)...")
        earlier = fetch_earlier(cfg, fetch_past_itemsets, pool_tiers, pool_region, wanted)
    higher = None if shares_games(pool_tiers, str(cfg["prior_tier"])) else prior
    evidence = build_evidence(cfg, earlier, higher, cfg["patch"])
    compat = ItemCompatibility([sample for _patch, sample in earlier] + [silver])

    p0, p_avg = fetch_baseline(cfg, html or None)
    today = date.today().isoformat()
    history = load_history()
    total_n = champion_sample_n(silver)
    cfg, scaled_floors = scale_sample_floors(cfg, total_n)
    if scaled_floors:
        print(f"Early patch sample n={total_n:.0f}. Scaled n floors:")
        for key, (old, new) in scaled_floors.items():
            print(f"  {key}: {old:g} -> {new:g}")

    # Each depth is scored against its own pooled winrate: winrate rises with build
    # depth (lost games end early), so one shared baseline would reward depth itself.
    agg1 = actually_built(silver, 1)
    agg2 = actually_built(silver, 2)
    agg3 = actually_built(silver, 3)
    b1 = depth_baseline(agg1, fallback=p0)
    b2 = depth_baseline(agg2, fallback=b1)
    b3 = depth_baseline(agg3, fallback=b2)

    grid = compute_hyper_grid(silver, b3, b3, cfg, total_n, evidence)
    alpha, lam, hyper = select_hyperparams(history, today, silver, b3, b3, cfg, grid)
    print(
        f"Champion WR p0={p0:.4f}  depth baselines "
        f"1={b1:.4f} 2={b2:.4f} 3={b3:.4f}  "
        f"alpha={alpha:g}  lambda={lam:g}  ({hyper.get('status')})"
    )
    item1_rows = apply_share_floor(
        rank_paths(agg1, b1, b1, alpha, cfg["n_min_item1"], lam, evidence),
        total_n,
        float(cfg.get("min_pick_share_item1", 0.03)),
    )
    if not item1_rows:
        if not agg1:
            raise RuntimeError("No Item 1 data from Lolalytics.")
        path, (games, wins) = max(agg1.items(), key=lambda row: row[1][0])
        scored = score(wins, games, b1, b1, alpha, 0, lam)
        item1_rows = [(path, scored)]
        print(f"Item 1 below floor; using most common n={games:.0f}")
    greedy_item1 = item1_rows[0][0]

    item2_all = apply_share_floor(
        rank_paths(agg2, b2, b2, alpha, cfg["n_min_item2"], lam, evidence),
        total_n,
        float(cfg.get("min_pick_share_pair", 0.015)),
    )
    greedy_pairs = [row for row in item2_all if row[0].startswith(greedy_item1 + "_")]

    core_all = apply_share_floor(
        rank_paths(agg3, b3, b3, alpha, cfg["n_min_core"], lam, evidence),
        total_n,
        float(cfg.get("min_pick_share_core", 0.01)),
    )
    banned = active_blacklist(today, cfg.get("tier"), cfg.get("champion"))
    if banned:
        print("Blacklisted cores: " + ", ".join(path_name(items, c) for c in sorted(banned)))
    core_pool = [row for row in core_all if row[0] not in banned] or core_all
    if not core_pool:
        raise RuntimeError("No reliable core candidates.")
    greedy = (
        [row for row in core_pool if row[0].startswith(greedy_pairs[0][0] + "_")]
        if greedy_pairs
        else []
    )
    greedy_core = (greedy or core_pool)[0][0]

    # The core is chosen on core-level evidence alone. Late-item scores come from
    # smaller, longer-game samples and must not overrule it. Cores the data cannot
    # separate from the top one are reported as tied, and a tied previous default
    # is kept so the build does not flip on noise.
    confidence = float(cfg.get("tie_confidence", 0.90))
    previous_core = last_selected_core(history, cfg.get("tier"), cfg.get("champion"))
    if previous_core in banned:
        previous_core = None
    # A previous default that slipped just under the pick-share floor is still a
    # measured core. It stays comparable, so a small change in popularity alone
    # cannot force a switch; it is never the top candidate itself.
    candidates = list(core_pool)
    if previous_core and all(path != previous_core for path, _ in core_pool):
        prev_score = score_path(agg3, previous_core, b3, b3, alpha, cfg["n_min_core"], lam, evidence)
        if prev_score and prev_score["U"] is not None:
            candidates.append((previous_core, prev_score))
    selected_core, core_score, tier_rows, core_reason = choose_core(
        candidates, previous_core, confidence
    )
    tied = [row for row in tier_rows if row["tied"]]
    print(f"Core evidence (advantage vs depth-3 mean {b3*100:.2f}%):")
    for row in tier_rows[:6]:
        mark = "*" if row["path"] == selected_core else " "
        status = "tied" if row["tied"] else f"top better p={row['p_top_better']:.2f}"
        print(
            f" {mark} {path_name(items, row['path'])}  wr={row['wr']*100:.2f}%  "
            f"adv={row['advantage']*100:+.2f}  U={row['U']*100:+.2f}  "
            f"n={row['n']:.0f}  [{status}]"
        )
    print(f"Core choice: {core_reason}  ({len(tied)} core(s) statistically tied)")
    agree = sum(1 for spec in grid.values() if spec.get("core") == tier_rows[0]["path"])
    hyper["top_core_votes"] = agree
    print(f"Sensitivity: {agree} of {len(grid)} alpha/lambda settings rank the same core first")

    pair = "_".join(selected_core.split("_")[:2])
    item1 = selected_core.split("_")[0]
    finished = joint_finish(
        items,
        silver,
        prior,
        selected_core,
        pair,
        b3,
        b3,
        alpha,
        lam,
        cfg,
        evidence,
        compat,
        last_finish(history, selected_core, cfg.get("tier"), cfg.get("champion")),
    )
    finish_choice = finished["finish_choice"]
    print(f"Items 4-5: {finish_choice['items45']}  item 6: {finish_choice['item6']}")
    # What the past alone predicted for this core, next to what this patch measured.
    expected, strength = evidence.path_prior(selected_core, b3, alpha, agg3.get(selected_core))
    carried = {
        "patches": [patch for patch, _sample in earlier],
        "higher_rank": cfg["prior_tier"] if evidence.higher_rank else None,
        "expected_advantage": expected - b3,
        "worth_games": strength,
        "measured_advantage": core_score["wr"] - b3,
    }
    print(
        f"Carried evidence: expected {carried['expected_advantage']*100:+.2f} "
        f"(worth {strength:.0f} games), this patch measured "
        f"{carried['measured_advantage']*100:+.2f} on n={core_score['n']:.0f}"
    )
    item1_score = score_path(agg1, item1, b1, b1, alpha, 0, lam, evidence) or item1_rows[0][1]
    item2_score = score_path(agg2, pair, b2, b2, alpha, 0, lam, evidence) or {}
    rank_check = (
        local_check(own_rank, selected_core, core_score) if len(pool_tiers) > 1 else None
    )
    check = local_check(local, selected_core, core_score)
    for label, row in (
        (f"{cfg['tier'].title()} {pool_region.upper()} alone", rank_check),
        (f"{cfg['tier'].title()} {region.upper()} alone", check),
    ):
        if row and row.get("n"):
            print(
                f"Check {label}: wr={row['wr']*100:.2f}%  "
                f"adv={row['advantage']*100:+.2f} +/-{row['ci95']*100:.2f}  "
                f"n={row['n']:.0f}  ({row['status']})"
            )

    boots = finished["boots"]["id"]
    item4 = finished["item4"]["id"]
    item5 = finished["item5"]["id"]
    item6 = finished["item6"]["id"]
    print(
        f"Selected core {path_name(items, selected_core)}  "
        f"boots={item_name(items, boots)}  "
        f"4={item_name(items, item4)}  "
        f"5={item_name(items, item5)}  "
        f"6={item_name(items, item6)}"
    )

    start, start_score = choose_start_items(
        html, p0, p0, alpha, lam, cfg.get("n_min_start", 2000)
    )
    if start_score:
        print(
            f"Start n>={cfg.get('n_min_start', 2000)}: "
            f"{' + '.join(item_name(items, i) for i in start)} "
            f"U={start_score['U']*100:+.2f} n={start_score['n']:.0f}"
        )
    else:
        print("Start: no set met n floor; fallback Doran's Blade + Potion")

    skills = parse_skill_order(html, p0, p0, alpha, lam, cfg.get("n_min_start", 2000))
    runes = parse_runes(html)

    core_ids = selected_core.split("_")
    buy_order = [core_ids[0], boots, core_ids[1], core_ids[2], item4, item5, item6]
    chosen = set(buy_order)
    situational = []
    for row in finished.get("leftovers") or []:
        iid = row.get("id")
        if iid and iid not in chosen and iid not in situational and not row.get("fallback"):
            situational.append(iid)
        if len(situational) >= 6:
            break

    champions = load_champions()
    classes = load_champion_classes()
    try:
        counter_payload = counter_job.result()
    except Exception as exc:
        print(f"Counter fetch failed ({exc}); using archetype branches only.")
        counter_payload = {}

    branches, weak_rows = live_matchup_branches(
        cfg,
        champions,
        chosen,
        payload=counter_payload,
        item_details=item_details,
        core_ids=core_ids,
        pool=finished["counter_pool"],
        classes=classes,
    )
    if weak_rows:
        print(
            "Hard lanes (live): "
            + ", ".join(
                f"{row['name']} vsWR={row['vs_wr']*100:.1f}% n={row['n']:.0f}"
                for row in weak_rows
            )
        )
    for branch in branches:
        if branch["ids"]:
            print(
                f"  {branch['title']}: "
                + ", ".join(item_name(items, iid) for iid in branch["ids"])
            )

    # Calculate Early Components for Item 1 and Item 2
    early_comp_ids = get_early_components([core_ids[0], core_ids[1]], item_details, max_components=6)
    early_comp_details = [
        {
            "id": cid,
            "name": item_name(items, cid),
            "gold": item_details.get(str(cid), {}).get("gold", {}),
        }
        for cid in early_comp_ids
    ]

    # Evaluate Kai'Sa Evolutions if applicable
    evolution_data = {}
    if cfg.get("champion") == "kaisa" and item_details:
        evolution_data = track_evolution_progress(
            buy_order,
            item_details,
            champion_slug=cfg["champion"],
            start_ids=start,
        )
        # If Q evolves late, suggest top AD components to rush Q evolve
        if not evolution_data.get("q", {}).get("evolved") or (evolution_data.get("q", {}).get("level_estimate", 18) > 9):
            evolution_data["q_rush_items"] = [cid for cid in early_comp_ids if float((item_details.get(str(cid), {}).get("stats", {})).get("FlatPhysicalDamageMod", 0)) >= 20][:3]

    buy_order_with_gold = []
    total_build_gold = 0
    for iid in buy_order:
        detail = item_details.get(str(iid)) or {}
        g_val = detail.get("gold", {}).get("total", 0)
        total_build_gold += int(g_val or 0)
        buy_order_with_gold.append({
            "id": iid,
            "name": item_name(items, iid),
            "gold": g_val,
        })

    decision = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "context": {
            "tier": cfg["tier"],
            "region": cfg["region"],
            "pool_region": pool_region,
            "pool_tiers": pool_tiers,
            "patch": cfg["patch"],
            "p0": p0,
            "p_avg": p_avg,
            "baselines": {"item1": b1, "pair": b2, "core": b3},
            "tie_confidence": confidence,
            "core_choice": core_reason,
            "finish_choice": finish_choice,
            "alpha": alpha,
            "lambda": lam,
            "hyper": hyper,
            "sample_n": total_n,
            "carried": carried,
            "blacklisted": sorted(banned),
        },
        "item1": {"id": item1, "name": item_name(items, item1), **item1_score},
        "item2": {
            "id": pair.split("_")[1],
            "path": pair,
            "name": path_name(items, pair),
            **item2_score,
        },
        "core": {
            "path": selected_core,
            "name": path_name(items, selected_core),
            "greedy": path_name(items, greedy_core),
            **{k: core_score[k] for k in ("wr", "tilde", "delta", "base", "U", "n")},
        },
        "core_tier": [
            {**row, "name": path_name(items, row["path"])}
            for row in tier_rows
            if row in tier_rows[:8] or row["path"] == selected_core
        ],
        "rank_check": rank_check,
        "local_check": check,
        "boots": {"id": boots, "name": item_name(items, boots)},
        "item4": {"id": item4, "name": item_name(items, item4)},
        "item5": {"id": item5, "name": item_name(items, item5)},
        "item6": {"id": item6, "name": item_name(items, item6)},
        "start": [{"id": i, "name": item_name(items, i)} for i in start],
        "buy_order": buy_order_with_gold,
        "total_gold": total_build_gold,
        "early_components": early_comp_ids,
        "early_components_details": early_comp_details,
        "situational": [{"id": i, "name": item_name(items, i)} for i in situational],
        "policy_branches": [
            {
                "key": branch["key"],
                "title": branch["title"],
                "source": branch["source"],
                "champions": branch.get("champions") or [],
                "items": [
                    {"id": iid, "name": item_name(items, iid)} for iid in branch["ids"]
                ],
            }
            for branch in branches
            if branch.get("ids")
        ],
        "policy": {
            branch["key"]: [
                {"id": iid, "name": item_name(items, iid)} for iid in branch["ids"]
            ]
            for branch in branches
            if branch.get("ids")
        },
        "skills": skills,
        "runes": runes,
        "matchups": [
            {
                "champion": row["name"],
                "n": row["n"],
                "wr": row["vs_wr"],
                "lane": row.get("lane"),
            }
            for row in weak_rows
        ],
        "joint": {
            "u_joint": finished["u_joint"],
            "u45": finished["u45"],
        },
        "evolution": evolution_data,
        "grid": grid,
    }

    gem_cfg = gem_search_config(cfg)
    # A gem has to replicate in games the pooled sample has never seen.
    gem_cfg["gem_prior_tier"], independent = disjoint_plus_tier(
        pool_tiers, str(cfg.get("gem_prior_tier") or "platinum_plus")
    )
    if not independent:
        print("Gem hunter: no rank above the pooled sample; replication is not independent.")
    decision["gems"] = hunt_gem_paths(
        items,
        gem_cfg,
        silver,
        prior,
        selected_core,
        b3,
        b3,
        alpha,
        lam,
        start,
        skills,
        runes,
        champions,
        counter_payload,
        total_n,
        weak_rows,
        item_details=item_details,
        compat=compat,
        classes=classes,
    )
    return decision, silver, p0, p_avg, alpha, evidence
