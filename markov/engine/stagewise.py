"""Stagewise Markov decision chain and joint finish solver."""

from __future__ import annotations

from markov.data.ddragon import is_boots
from markov.engine.aggregation import actually_built, depth_baseline
from markov.engine.compat import ItemCompatibility
from markov.engine.evolution import (
    PURPOSES,
    determine_damage_profile,
    get_adaptive_counter_items,
)
from markov.engine.math_utils import (
    ci95,
    hierarchical_tilde,
    late_utility,
    lookup,
    prob_better,
    score,
    score_path,
    std_error,
    unknown_utility,
)

ITEMS_BY_TAG = {
    "hypercarry": ("3036", "3302", "3026"),
    "tanky_dps": ("3036", "3153", "3302", "3135", "3137"),
    "crit_adc": ("3026", "3036", "3072"),
    "poke_adc": ("3026", "3036"),
    "ap_burst": ("3102", "3156", "3091", "3157"),
    "tank": ("3036", "3302", "3153", "3135", "3137"),
    "assassin": ("3026", "3157", "6673", "3156"),
    "support": ("3026", "3102"),
    "generic": ("3026", "3036"),
}

CHAMP_TAGS = {
    22: {"crit_adc"},  # Ashe
    51: {"crit_adc"},  # Caitlyn
    81: {"poke_adc"},  # Ezreal
    202: {"crit_adc"},  # Jhin
    222: {"crit_adc", "hypercarry"},  # Jinx
    429: {"crit_adc"},  # Kalista
    96: {"hypercarry", "tanky_dps"},  # Kog'Maw
    236: {"crit_adc"},  # Lucian
    21: {"crit_adc"},  # Miss Fortune
    145: {"generic"},  # Kai'Sa
    360: {"crit_adc"},  # Samira
    15: {"crit_adc"},  # Sivir
    901: {"poke_adc"},  # Smolder
    18: {"crit_adc"},  # Tristana
    29: {"crit_adc"},  # Twitch
    110: {"poke_adc"},  # Varus
    67: {"crit_adc"},  # Vayne
    498: {"crit_adc"},  # Xayah
    221: {"crit_adc"},  # Zeri
    523: {"crit_adc"},  # Aphelios
    235: {"support"},  # Senna
    800: {"ap_burst"},  # Mel
    99: {"ap_burst"},  # Lux
    101: {"ap_burst"},  # Xerath
    112: {"ap_burst"},  # Viktor
    157: {"assassin"},  # Yasuo
    238: {"assassin"},  # Zed
    91: {"assassin"},  # Talon
    55: {"assassin"},  # Katarina
    121: {"assassin"},  # Khazix
    64: {"assassin"},  # Lee Sin
    86: {"tank"},  # Garen
    54: {"tank"},  # Malphite
    122: {"tank"},  # Darius
    14: {"tank"},  # Sion
}


def rank_paths(
    agg: dict,
    p0: float,
    p_avg: float,
    alpha: float,
    n_min: float,
    lam: float = 0.55,
    evidence=None,
) -> list[tuple[str, dict]]:
    """Ranks all paths at a given depth by utility U, filtering by sample floor n_min."""
    rows: list[tuple[str, dict]] = []
    for path, (games, _wins) in agg.items():
        if games < n_min:
            continue
        s = score_path(agg, path, p0, p_avg, alpha, n_min, lam, evidence)
        if s and not s["reject"] and s["U"] is not None:
            rows.append((path, s))
    rows.sort(key=lambda row: row[1]["U"], reverse=True)
    return rows


def most_common_extension(
    agg: dict,
    prefix: str,
    exclude: set[str] | None = None,
) -> dict | None:
    """Finds the most popular next item extending a prefix path as a robust fallback."""
    exclude = exclude or set()
    best_id = None
    best_n = -1.0
    for path, (games, _wins) in agg.items():
        if prefix and not path.startswith(prefix + "_"):
            continue
        last = path.split("_")[-1]
        if last in exclude:
            continue
        if games > best_n:
            best_n = games
            best_id = last
    if best_id is None:
        return None
    return {
        "id": best_id,
        "U": None,
        "n": best_n,
        "fallback": True,
        "source": "most_common",
    }


def most_common_sixth(silver: dict, core: str, owned: set[str]) -> dict | None:
    """Finds the most common 6th item among builds containing a given core."""
    core_ids = core.split("_")
    counts: dict[str, float] = {}
    for path, (games, _wins) in actually_built(silver, 5).items():
        ids = path.split("_")
        if not all(part in ids for part in core_ids):
            continue
        for iid in ids:
            if iid in owned:
                continue
            counts[iid] = counts.get(iid, 0.0) + games
    if not counts:
        return None
    best_id = max(counts, key=counts.get)
    return {
        "id": best_id,
        "U": None,
        "n": counts[best_id],
        "fallback": True,
        "source": "most_common",
    }


def list_boot_candidates(
    items: dict[int, str],
    itemsets: dict,
    first_two: str,
    p0: float,
    p_avg: float,
    alpha: float,
    lam: float,
    n_min: float = 800,
    limit: int = 4,
    evidence=None,
) -> list[dict]:
    """Lists and scores boot options compatible with the first two core items.

    Each option is scored against the pooled winrate of the competing boot paths
    (``p0`` / ``p_avg`` are only a fallback when there are none).
    """
    first, second = first_two.split("_")[:2]

    def tally(sample: dict) -> dict[str, tuple[float, float]]:
        # The same boots appear once per purchase order; those games belong together.
        totals: dict[str, list[float]] = {}
        for path, (games, wins) in actually_built(sample, 3, boot=True).items():
            ids = path.split("_")
            if first not in ids or second not in ids:
                continue
            for iid in ids:
                if is_boots(items, iid):
                    bucket = totals.setdefault(iid, [0.0, 0.0])
                    bucket[0] += games
                    bucket[1] += wins
                    break
        return {k: (v[0], v[1]) for k, v in totals.items()}

    options = tally(itemsets)
    base = depth_baseline(options, fallback=p_avg)
    pair = "_".join(sorted((first, second)))
    found: list[dict] = []
    for boots, (games, wins) in options.items():
        centre, strength = base, alpha
        if evidence is not None:
            centre, strength = evidence.prior(
                ("boots", pair), tally, boots, base, alpha, (games, wins)
            )
        s = score(wins, games, centre, base, strength, n_min, lam)
        if s and s["U"] is not None:
            found.append({"id": boots, "U": s["U"], "n": s["n"], "wr": s["wr"], "tilde": s["tilde"]})
    found.sort(key=lambda row: row["U"], reverse=True)
    return found[:limit]


def choose_boots(
    items: dict[int, str],
    itemsets: dict,
    first_two: str,
    p0: float,
    p_avg: float,
    alpha: float,
) -> str:
    """Legacy boot selection: picks the highest-U boots for a given first-two pair."""
    a, b = first_two.split("_")[:2]
    boot3 = actually_built(itemsets, 3, boot=True)
    best_id = "3006"
    best_u = None
    for path, (games, wins) in boot3.items():
        ids = path.split("_")
        if a not in ids or b not in ids:
            continue
        s = score(wins, games, p0, p_avg, alpha, 800)
        if not s or s["U"] is None:
            continue
        boots = [item_id for item_id in ids if is_boots(items, item_id)]
        if not boots:
            continue
        if best_u is None or s["U"] > best_u:
            best_u = s["U"]
            best_id = boots[0]
    return best_id


def pick_late_item(
    silver_agg: dict,
    prior_agg: dict,
    prefix: str,
    p0: float,
    p_avg: float,
    alpha: float,
    n_min: float,
    exclude: set[str] | None = None,
    lam: float = 0.55,
) -> dict | None:
    """Picks the single best late item extending a prefix path."""
    rows = list_late_items(
        silver_agg, prior_agg, prefix, p0, p_avg, alpha, n_min, exclude, lam, 1
    )
    return rows[0] if rows else None


def choose_late_items(
    silver_sets: dict,
    prior_sets: dict,
    core: str,
    p0: float,
    p_avg: float,
    alpha: float,
    n_min4: float,
    n_min5: float,
) -> tuple[dict | None, dict | None]:
    """Selects items 4 and 5 sequentially after the core."""
    item4 = pick_late_item(
        actually_built(silver_sets, 4),
        actually_built(prior_sets, 4),
        core,
        p0,
        p_avg,
        alpha,
        n_min4,
    )
    prefix = core + (f"_{item4['id']}" if item4 else "")
    exclude = {item4["id"]} if item4 else set()
    item5 = pick_late_item(
        actually_built(silver_sets, 5),
        actually_built(prior_sets, 5),
        prefix,
        p0,
        p_avg,
        alpha,
        n_min5,
        exclude=exclude,
    )
    return item4, item5


def list_late_items(
    silver_agg: dict,
    prior_agg: dict,
    prefix: str,
    p0: float,
    p_avg: float,
    alpha: float,
    n_min: float,
    exclude: set[str] | None = None,
    lam: float = 0.55,
    limit: int = 1,
    evidence=None,
) -> list[dict]:
    """Lists and ranks late items extending a prefix path using hierarchical empirical Bayes.

    With ``evidence`` the higher rank is already part of it, so ``prior_agg`` is unused.
    """
    exclude = exclude or set()
    found: list[dict] = []
    base = depth_baseline(silver_agg, prefix, fallback=p_avg)
    prior_base = depth_baseline(prior_agg, prefix)
    for path, (games, wins) in silver_agg.items():
        if not path.startswith(prefix + "_"):
            continue
        last = path.split("_")[-1]
        if last in exclude or games < n_min:
            continue
        if evidence is not None:
            s = score_path(silver_agg, path, base, base, alpha, n_min, lam, evidence, prefix)
            tilde, utility = s["tilde"], s["U"]
        else:
            prior_row = lookup(prior_agg, path) if prior_base is not None else None
            tilde = hierarchical_tilde((games, wins), prior_row, base, alpha, prior_base)
            if tilde is None:
                continue
            utility = late_utility(tilde, games, base, alpha, lam)
        found.append(
            {
                "id": last,
                "path": path,
                "n": games,
                "wr": wins / games,
                "tilde": tilde,
                "base": base,
                "U": utility,
            }
        )
    found.sort(key=lambda row: row["U"], reverse=True)
    return found[:limit]


def list_presence_items(
    silver_sets: dict,
    prior_sets: dict,
    core: str,
    p_avg: float,
    alpha: float,
    n_min: float,
    lam: float = 0.55,
    evidence=None,
) -> list[dict]:
    """Scores every legendary by the winrate of finished builds that hold it after ``core``.

    Lolalytics stops at five legendaries, so this stands in for item 6 and ranks the
    situational swaps. Each finished build is counted once: the boots variant of the
    API lists the same games again.
    """
    core_ids = set(core.split("_"))

    def tally(sample: dict) -> dict[str, tuple[float, float]]:
        totals: dict[str, list[float]] = {}
        for path, (games, wins) in actually_built(sample, 5).items():
            if not path.startswith(core + "_"):
                continue
            for iid in set(path.split("_")) - core_ids:
                if is_boots({}, iid):
                    continue
                bucket = totals.setdefault(iid, [0.0, 0.0])
                bucket[0] += games
                bucket[1] += wins
        return {k: (v[0], v[1]) for k, v in totals.items()}

    options = tally(silver_sets)
    base = depth_baseline(options, fallback=p_avg)
    prior_options = tally(prior_sets) if evidence is None else {}
    prior_base = depth_baseline(prior_options)
    rows: list[dict] = []
    for iid, (games, wins) in options.items():
        if games < n_min:
            continue
        strength = alpha
        if evidence is not None:
            centre, strength = evidence.prior(
                ("presence", core), tally, iid, base, alpha, (games, wins)
            )
            s = score(wins, games, centre, base, strength, n_min, lam)
            tilde, utility = s["tilde"], s["U"]
        else:
            row = prior_options.get(iid) if prior_base is not None else None
            tilde = hierarchical_tilde((games, wins), row, base, alpha, prior_base)
            utility = late_utility(tilde, games, base, alpha, lam)
        rows.append(
            {
                "id": iid,
                "n": games,
                "wr": wins / games,
                "tilde": tilde,
                "base": base,
                "U": utility,
                "sd": std_error(tilde, games + strength),
                "best_case": tilde - base + ci95(tilde, games + strength),
                "source": "late-presence",
            }
        )
    rows.sort(key=lambda row: row["U"], reverse=True)
    return rows


def _settle(ranked: list[dict], measured, is_previous, confidence: float) -> tuple[dict, str]:
    """Picks the first of the options (best first) unless the previous one is still tied with it.

    ``measured`` returns an option's score dict (tilde, sd) or None. An option is tied
    while P(first is better) stays below ``confidence``.
    """
    top = ranked[0]
    previous = next((row for row in ranked if is_previous(row)), None)
    if previous is None or previous is top:
        return top, "top_u"
    lead, held = measured(top), measured(previous)
    if held is None:
        return top, "top_u"
    if lead is None:
        # The first option is only a "most common" guess; the previous one was measured.
        return previous, "kept_previous_measured"
    if prob_better(lead["tilde"], lead["sd"], held["tilde"], held["sd"]) < confidence:
        return previous, "kept_previous_tied"
    return top, "switched_clear_evidence"


def joint_finish(
    items: dict[int, str],
    silver: dict,
    prior: dict,
    core: str,
    pair: str,
    p0: float,
    p_avg: float,
    alpha: float,
    lam: float,
    cfg: dict,
    evidence=None,
    compat: ItemCompatibility | None = None,
    previous: tuple[str, str, str] | None = None,
) -> dict:
    """Searches over all combinations of boots, items 4-6 to find the optimal joint finish.

    Every term is an advantage over the sibling options at that slot. A slot filled
    by a "most common" fallback has no measured U; it gets ``unknown_utility`` so it
    cannot beat a measured option just by lacking data. Items that exclude each other
    are never combined.

    Late slots are thin, so the best score often leads by less than its noise. Items 4
    and 5 (in order), then item 6, are therefore settled like the core: ``previous``
    (last run's items 4-6 for this core) stays while it is tied with the best finish.
    """
    unknown = unknown_utility(p_avg, alpha, lam)
    compat = compat or ItemCompatibility([silver])
    core_ids = core.split("_")

    def u_of(row: dict) -> float:
        if row.get("fallback") or row.get("U") is None:
            return unknown
        return row["U"]

    def fallback(row: dict | None, default: str, owned: set[str]) -> dict:
        """The most common option, or a default that fits what is already owned."""
        if row:
            return row
        choices = [default, "3157", "3026", "3089", "3036", "3072", "3031"]
        chosen = next((i for i in choices if i not in owned and compat.fits(i, owned)), default)
        return {"id": chosen, "U": None, "n": 0, "fallback": True, "source": "default"}

    # Boots do not interact with the other slots, so the best pair is best everywhere.
    boots = list_boot_candidates(
        items, silver, pair, p0, p_avg, alpha, lam, float(cfg.get("n_min_boots", 800)), 1, evidence
    )
    if boots:
        boot = boots[0]
    else:
        seen = {
            iid: games
            for path, (games, _wins) in sorted(
                actually_built(silver, 3, boot=True).items(), key=lambda row: row[1][0]
            )
            if set(pair.split("_")) <= set(path.split("_"))
            for iid in path.split("_")
            if is_boots(items, iid)
        }
        boot = {
            "id": max(seen, key=seen.get) if seen else "3006",
            "U": None,
            "n": max(seen.values()) if seen else 0,
            "fallback": True,
            "source": "most_common",
        }

    silver4 = actually_built(silver, 4)
    silver5 = actually_built(silver, 5)
    prior4 = actually_built(prior, 4)
    prior5 = actually_built(prior, 5)
    core_set = set(core_ids)

    i4s = list_late_items(
        silver4, prior4, core, p0, p_avg, alpha, cfg["n_min_item4"], core_set, lam, 5, evidence
    ) or [fallback(most_common_extension(silver4, core, core_set), "3157", core_set)]

    base45 = depth_baseline(silver5, core, fallback=p_avg)
    # Counter items are situational and therefore rarer than a regular sixth item.
    swap_floor = max(5.0, float(cfg["n_min_item6"]) / 5.0)
    swaps = list_presence_items(silver, prior, core, p_avg, alpha, swap_floor, lam, evidence)
    presence = [row for row in swaps if row["n"] >= cfg["n_min_item6"]]
    # The previous finish stays in the running when it drops off the shortlist or under
    # the sample floor; its wider interval already accounts for the thinner sample.
    held4, held5 = previous[:2] if previous else (None, None)
    held_floor = min(20.0, float(cfg["n_min_item5"]))
    if held4 and all(row["id"] != held4 for row in i4s):
        i4s += [
            row
            for row in list_late_items(
                silver4, prior4, core, p0, p_avg, alpha, held_floor, core_set, lam, 99, evidence
            )
            if row["id"] == held4
        ]

    finishes: list[dict] = []
    for i4 in i4s:
        owned4 = core_set | {i4["id"]}
        prefix = f"{core}_{i4['id']}"
        i5s = list_late_items(
            silver5, prior5, prefix, p0, p_avg, alpha, cfg["n_min_item5"], owned4, lam, 4, evidence
        ) or [fallback(most_common_extension(silver5, prefix, owned4), "3089", owned4)]
        if i4["id"] == held4 and all(row["id"] != held5 for row in i5s):
            i5s += [
                row
                for row in list_late_items(
                    silver5, prior5, prefix, p0, p_avg, alpha, held_floor, owned4, lam, 99, evidence
                )
                if row["id"] == held5
            ]
        for i5 in i5s:
            owned = owned4 | {i5["id"]}
            sixths = [
                r for r in presence if r["id"] not in owned and compat.fits(r["id"], owned)
            ]
            i6 = sixths[0] if sixths else None
            if i6 is None:
                common = most_common_sixth(silver, core, owned)
                if common and not compat.fits(common["id"], owned):
                    common = None
                i6 = fallback(common, "4645", owned)
            scored45 = score_path(
                silver5,
                f"{prefix}_{i5['id']}",
                base45,
                base45,
                alpha,
                held_floor if (i4["id"], i5["id"]) == (held4, held5) else cfg["n_min_item5"],
                lam,
                evidence,
                core,
            )
            if scored45 and scored45["U"] is not None:
                u45 = scored45["U"]
            else:
                # Exact pair below the floor: fall back to the two slots' own
                # scores, so an unmeasured 5th item still costs.
                u45 = 0.5 * (u_of(i4) + u_of(i5))
            u_joint = 0.50 * u45 + 0.25 * u_of(boot) + 0.25 * u_of(i6)
            finishes.append(
                {
                    "boots": boot,
                    "item4": i4,
                    "item5": i5,
                    "item6": i6,
                    "u_joint": u_joint,
                    "u45": u45,
                    "sixths": sixths,
                    "pair": scored45 if scored45 and scored45["U"] is not None else None,
                }
            )

    finishes.sort(key=lambda row: row["u_joint"], reverse=True)
    confidence = float(cfg.get("finish_confidence", 0.80))
    best, reason45 = _settle(
        finishes,
        lambda row: row["pair"],
        lambda row: (row["item4"]["id"], row["item5"]["id"]) == (held4, held5),
        confidence,
    )
    sixths = best.pop("sixths")
    best.pop("pair")
    reason6 = "fallback"
    if sixths:
        best["item6"], reason6 = _settle(
            sixths, lambda row: row, lambda row: bool(previous) and row["id"] == previous[2], confidence
        )
    best["u_joint"] = (
        0.50 * best["u45"] + 0.25 * u_of(best["boots"]) + 0.25 * u_of(best["item6"])
    )
    best["finish_choice"] = {"items45": reason45, "item6": reason6}
    # Best first: the general swaps, and the wider list the counter branches choose from.
    # A swap replaces one of items 4-6, so it has to fit the core and at least two of
    # them. Counter items are bought in hard games, hence some slack before the data
    # rules one out.
    late = [best[slot]["id"] for slot in ("item4", "item5", "item6")]
    slack = float(cfg.get("swap_slack", 0.01))
    clashes: dict[str, list[str]] = {}
    for row in swaps:
        iid = row["id"]
        if iid in late or row["best_case"] < -slack or not compat.fits(iid, core_ids):
            continue
        blocked = [other for other in late if not compat.compatible(iid, other)]
        if len(blocked) <= 1:
            clashes[iid] = blocked
    best["leftovers"] = [row for row in presence if clashes.get(row["id"]) == []]
    best["counter_pool"] = clashes
    return best


# Riot's champion classes mapped to the threat they pose to a marksman.
CLASS_THREATS = {
    "Mage": "ap_burst",
    "Assassin": "assassin",
    "Tank": "tank",
    "Fighter": "tank",
    "Marksman": "crit_adc",
    "Support": "support",
}


def champion_tags(
    cid: int,
    default_lane: str | None = None,
    classes: dict[int, list[str]] | None = None,
) -> set[str]:
    """Returns archetype tags for a champion ID.

    Hand-made tags win, then Riot's main class, then a guess from the lane.
    """
    if cid in CHAMP_TAGS:
        return set(CHAMP_TAGS[cid])
    main = next(iter((classes or {}).get(cid) or []), None)
    if main in CLASS_THREATS:
        return {CLASS_THREATS[main]}
    lane = (default_lane or "").lower()
    if lane == "bottom":
        return {"crit_adc"}
    if lane == "middle":
        return {"ap_burst"}
    if lane == "support":
        return {"support"}
    if lane in {"jungle", "top"}:
        return {"assassin", "tank"}
    return {"generic"}


def items_for_tags(
    tags: set[str],
    chosen: set[str],
    limit: int = 3,
    ranked: list[str] | None = None,
) -> list[str]:
    """Returns situational item IDs appropriate for given archetype tags.

    ``ranked`` lists the items measured with this core, best first. When given, only
    those are offered, so a build never gets a swap nobody finishes it with.
    """
    picked: list[str] = []
    if ranked is not None:
        wanted = {iid for tag in tags for iid in ITEMS_BY_TAG.get(tag, ())}
        return [iid for iid in ranked if iid in wanted and iid not in chosen][:limit]
    for tag in sorted(tags):
        for iid in ITEMS_BY_TAG.get(tag, ()):
            if iid in chosen or iid in picked:
                continue
            picked.append(iid)
            if len(picked) >= limit:
                return picked
    for iid in ITEMS_BY_TAG["generic"]:
        if iid in chosen or iid in picked:
            continue
        picked.append(iid)
        if len(picked) >= limit:
            break
    return picked


def short_champ_name(name: str) -> str:
    """Shortens a champion display name for compact branch labels."""
    cleaned = name.replace("'", "").replace(".", "")
    parts = cleaned.split()
    if len(parts) >= 2:
        return "".join(p[:3] for p in parts)[:8]
    return cleaned[:8]


def live_matchup_branches(
    cfg: dict,
    champions: dict[int, str],
    chosen: set[str],
    n_min: float = 80,
    weak_limit: int = 3,
    payload: dict | None = None,
    item_details: dict[str, dict] | None = None,
    core_ids: list[str] | None = None,
    pool: dict[str, list[str]] | None = None,
    classes: dict[int, list[str]] | None = None,
) -> tuple[list[dict], list[dict]]:
    """Build pre-game late-item branches from live Lolalytics counters with damage-profile adaptivity.

    ``pool`` limits every branch to swaps players of this core really finish: items
    best first, each with the default late item it cannot be combined with, if any.
    """
    if payload is None:
        try:
            from markov.data.lolalytics import fetch_counters

            payload = fetch_counters(cfg)
        except Exception as exc:
            print(f"Counter fetch failed ({exc}); using archetype branches only.")
            payload = {}

    ranked = None if pool is None else list(pool)
    rows = list(payload.get("counters") or [])
    stats = payload.get("stats") or {}
    weak_ids = [int(x) for x in (stats.get("counters") or {}).get("weak") or []]
    by_cid = {int(row["cid"]): row for row in rows if "cid" in row}

    weak_rows: list[dict] = []
    for cid in weak_ids:
        row = by_cid.get(cid)
        if not row:
            continue
        games = float(row.get("n") or 0)
        if games < n_min:
            continue
        weak_rows.append(
            {
                "id": cid,
                "name": champions.get(cid, str(cid)),
                "vs_wr": float(row.get("vsWr") or 50) / 100.0,
                "n": games,
                "lane": row.get("defaultLane") or stats.get("vsLane") or "bottom",
            }
        )
    if not weak_rows:
        by_winrate = []
        for row in rows:
            games = float(row.get("n") or 0)
            if games < n_min:
                continue
            cid = int(row["cid"])
            by_winrate.append(
                {
                    "id": cid,
                    "name": champions.get(cid, str(cid)),
                    "vs_wr": float(row.get("vsWr") or 50) / 100.0,
                    "n": games,
                    "lane": row.get("defaultLane") or "bottom",
                }
            )
        by_winrate.sort(key=lambda r: (r["vs_wr"], -r["n"]))
        weak_rows = by_winrate[:weak_limit]
    else:
        weak_rows.sort(key=lambda r: (r["vs_wr"], -r["n"]))
        weak_rows = weak_rows[:weak_limit]

    branches: list[dict] = []
    if weak_rows:
        tags: set[str] = set()
        for row in weak_rows:
            tags |= champion_tags(row["id"], row.get("lane"), classes)
        ids = items_for_tags(tags, chosen, limit=3, ranked=ranked)
        label = "/".join(short_champ_name(row["name"]) for row in weak_rows)
        branches.append(
            {
                "key": "vs_weak",
                "title": f"Vs {label} (late)",
                "ids": ids,
                "source": "live_counter",
                "champions": [row["name"] for row in weak_rows],
            }
        )

    # Determine adaptive archetype items matched to build damage profile
    damage_profile = "ad_crit"
    if item_details and core_ids:
        damage_profile = determine_damage_profile(core_ids, item_details)

    adaptive_items = get_adaptive_counter_items(
        damage_profile, chosen, item_details or {}, ranked
    )

    archetype_titles = {
        "vs_tanks": "Vs tanks (late)",
        "vs_burst": "Vs burst (late)",
        "vs_ap": "Vs AP (late)",
    }

    for key, title in archetype_titles.items():
        ids = adaptive_items.get(key, [])
        branches.append(
            {
                "key": key,
                "title": title,
                "ids": ids,
                "source": f"adaptive_{damage_profile}",
                "champions": [],
            }
        )

    for branch in branches:
        _settle_clashes(branch, pool or {}, item_details or {})
    return branches, weak_rows


def _settle_clashes(branch: dict, pool: dict[str, list[str]], item_details: dict) -> None:
    """Keeps a block buyable next to the default items 4-6.

    Swaps that fit everywhere win. When a block only has swaps that exclude one
    default item, its title says which item to leave out. Trading one item for another
    of the same kind (Lord Dominik's for Mortal Reminder) is no answer to anything.
    """
    free = [iid for iid in branch["ids"] if not pool.get(iid)]
    if free or not branch["ids"]:
        branch["ids"] = free
        return
    useful = [
        iid
        for iid in branch["ids"]
        if not any(
            iid in wanted and pool[iid][0] in wanted
            for wanted in (PURPOSES["vs_tanks"], PURPOSES["vs_ap"])
        )
    ]
    replaced = pool[useful[0]][0] if useful else None
    branch["ids"] = [iid for iid in useful if pool[iid][0] == replaced]
    if replaced:
        name = (item_details.get(replaced) or {}).get("name", replaced)
        branch["title"] = branch["title"].replace("(late)", f"(instead of {name})")
