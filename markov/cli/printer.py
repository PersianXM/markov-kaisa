"""Console summary formatter with color and evolution status."""

from __future__ import annotations

from pathlib import Path

from markov.client.installer import league_client_running
from markov.data.ddragon import path_name


def print_backtest(cfg: dict, result: dict, items: dict[int, str]) -> None:
    """Prints the patch-to-patch backtest: model core vs most-played core, out of sample."""
    print()
    print("=" * 64)
    print(f"  Backtest  {cfg.get('champion_name', cfg.get('champion'))}")
    band = "+".join(str(t).title() for t in result.get("pool_tiers") or [result["tier"]])
    print(f"  picked on {band} / {str(result['region']).upper()}")
    print(f"  scored on {str(result['tier']).title()} alone, one patch later")
    print("=" * 64)
    if not result["pairs"]:
        print("No consecutive patches with usable data.")
        return
    for row in result["pairs"]:
        m, pop = row["model"], row["popular"]
        print(f"\nPicked on {row['train']}, scored on {row['test']}")
        print(
            f"  model   {path_name(items, row['model_core'])}\n"
            f"          adv={m['advantage']*100:+.2f} +/-{1.96*m['se']*100:.2f}  n={m['n']:.0f}"
        )
        if row["same_pick"]:
            print("  popular (same core: this pair says nothing about the model)")
        else:
            print(
                f"  popular {path_name(items, row['popular_core'])}\n"
                f"          adv={pop['advantage']*100:+.2f} +/-{1.96*pop['se']*100:.2f}  n={pop['n']:.0f}"
            )
            print(f"  edge    {row['edge']*100:+.2f} +/-{1.96*row['edge_se']*100:.2f}")
    summary = result["summary"]
    print()
    if summary["edge"] is None:
        print("Model and most-played core were the same on every pair: no edge to measure.")
    else:
        print(
            f"Pooled edge over the most-played core: {summary['edge']*100:+.2f} "
            f"+/-{1.96*summary['edge_se']*100:.2f} winrate points "
            f"({summary['informative_pairs']} of {summary['pairs']} pairs differ)  "
            f"P(model better)={summary['p_model_better']:.2f}"
        )
    gain = result.get("summary_vs_single") or {}
    if gain.get("edge") is not None:
        print(
            f"Edge over scoring each patch alone: {gain['edge']*100:+.2f} "
            f"+/-{1.96*gain['edge_se']*100:.2f} "
            f"({gain['informative_pairs']} of {gain['pairs']} pairs differ)"
        )
    elif gain.get("pairs"):
        print("Carried evidence did not change the core on any pair.")
    err = result.get("prediction_error")
    if err:
        print(
            "Forecast error on the next patch, 3 to 5 item paths (squared points, lower is better):\n"
            f"  carried evidence {err['carried']:.2f}   this patch alone {err['single']:.2f}   "
            f"assume no difference {err['zero']:.2f}"
        )
    print(result["note"])


def print_summary(
    cfg: dict, decision: dict, dest: Path | None, index_path: Path | None
) -> None:
    """Prints a comprehensive formatted summary of the build decision to stdout."""
    print()
    print("=" * 64)
    print(f"  {cfg['build_title']}")
    ctx = decision.get("context") or {}
    pool = str(ctx.get("pool_region") or cfg["region"])
    band = "+".join(str(t).title() for t in ctx.get("pool_tiers") or [cfg["tier"]])
    print(f"  Scored on {band} / {pool.upper()} / Patch {cfg['patch']}")
    print(f"  For {cfg['tier'].title()} {cfg['region'].upper()}")
    if ctx.get("alpha") is not None:
        print(f"  alpha={ctx['alpha']:g}  lambda={ctx.get('lambda')}  {ctx.get('hyper', {}).get('status', '')}")
    print("=" * 64)

    # Starting items & Early Components
    start_str = ", ".join(row["name"] for row in decision.get("start") or [])
    print(f"Start  : {start_str}")
    early_comp = decision.get("early_components_details") or []
    if early_comp:
        print("Spikes : " + ", ".join(f"{c['name']} ({c.get('gold', {}).get('total', '')}g)" for c in early_comp[:4]))

    # Core items
    print(f"Item 1 : {decision['item1']['name']}")
    print(f"Boots  : {decision['boots']['name']}")
    core = decision["core"]
    print(f"Core   : {core['name']}")
    base = core.get("base")
    base_txt = "" if base is None else f" vs {base*100:.2f}% for all 3-item builds"
    print(
        f"         wr={core['wr']*100:.2f}%{base_txt}  "
        f"adv={core['delta']*100:+.2f}  U={core['U']*100:+.2f}  n={core['n']:.0f}"
    )

    carried = ctx.get("carried") or {}
    if carried.get("patches") or carried.get("higher_rank"):
        sources = [f"patches {', '.join(carried['patches'])}"] if carried.get("patches") else []
        if carried.get("higher_rank"):
            sources.append(str(carried["higher_rank"]).title())
        print(
            f"         {' + '.join(sources)} predicted {carried['expected_advantage']*100:+.2f}, "
            f"this patch measured {carried['measured_advantage']*100:+.2f}"
        )

    # Evidence tier: which cores the data can and cannot separate
    tier = decision.get("core_tier") or []
    if tier:
        conf = float(ctx.get("tie_confidence") or 0.90)
        print(f"\nCore evidence (tied = cannot be told apart at {conf*100:.0f}%)")
        for row in tier[:6]:
            mark = "*" if row["path"] == core["path"] else " "
            status = "tied" if row["tied"] else f"top better p={row['p_top_better']:.2f}"
            print(
                f" {mark} {row['name']}\n"
                f"     wr={row['wr']*100:.2f}%  adv={row['advantage']*100:+.2f}  "
                f"n={row['n']:.0f}  [{status}]"
            )
        reasons = {
            "top_u": "highest U",
            "kept_previous_tied": "previous default kept: still tied with the top core",
            "switched_clear_evidence": "switched: the previous default is clearly behind",
            "kept_previous_measured": "previous choice kept: the alternative has no measured score",
            "fallback": "most common option (too little data to score)",
        }
        print(f"  Default: {reasons.get(ctx.get('core_choice'), ctx.get('core_choice'))}")
        for slot, label in (("items45", "Items 4-5"), ("item6", "Item 6")):
            why = (ctx.get("finish_choice") or {}).get(slot)
            if why:
                print(f"  {label}: {reasons.get(why, why)}")
        hyper = ctx.get("hyper") or {}
        if hyper.get("top_core_votes") is not None:
            print(
                f"  Sensitivity: {hyper['top_core_votes']} of {hyper.get('cells')} "
                "alpha/lambda settings rank the same core first"
            )
    for label, check in (
        (f"{cfg['tier'].title()} {pool.upper()} alone", decision.get("rank_check") or {}),
        (f"{cfg['tier'].title()} {cfg['region'].upper()} alone", decision.get("local_check") or {}),
    ):
        if check.get("n"):
            print(
                f"  {label}: wr={check['wr']*100:.2f}%  "
                f"adv={check['advantage']*100:+.2f} +/-{check['ci95']*100:.2f}  "
                f"n={check['n']:.0f}  ({check['status']})"
            )

    # Buy order with gold
    total_gold = decision.get("total_gold")
    gold_str = f"  (Total: {total_gold}g)" if total_gold else ""
    print(f"\nBuy order:{gold_str}")
    for i, row in enumerate(decision["buy_order"], 1):
        g = row.get("gold")
        g_txt = f" [{g}g]" if g else ""
        print(f"  {i}. {row['name']}{g_txt}")

    # Kai'Sa Evolution Status
    ev = decision.get("evolution") or {}
    if ev.get("supported"):
        print("\nKai'Sa Evolutions:")
        q = ev.get("q", {})
        if q.get("evolved"):
            lvl_str = f" (Level ~{q.get('level_estimate')})" if q.get("level_estimate") else ""
            print(f"  [Q] Evolved at {q.get('step')}{lvl_str}  [+{q.get('final_ad')} AD]")
        else:
            print(f"  [Q] Not reached  [+{q.get('final_ad')} / 100 AD]")

        e = ev.get("e", {})
        if e.get("evolved"):
            lvl_e = f" (Level ~{e.get('level_estimate')})" if e.get("level_estimate") else ""
            print(f"  [E] Evolved at {e.get('step')}{lvl_e}  [+{e.get('final_as_percent')}% AS]")
        else:
            print(f"  [E] Not reached  [+{e.get('final_as_percent')}% / 100% AS]")

        w = ev.get("w", {})
        if w.get("evolved"):
            print(f"  [W] Evolved at {w.get('step')}  [+{w.get('final_ap')} AP]")
        elif w.get("final_ap", 0) > 0:
            print(f"  [W] Not reached  [+{w.get('final_ap')} / 100 AP]")

    # Daily validation
    validation = decision.get("validation") or {}
    print("\nDaily validation")
    if validation.get("status") == "waiting":
        print(f"  {validation.get('message')}")
    elif validation.get("status") == "compared":
        print(f"  Previous snapshot: {validation.get('previous_date')}  patch {validation.get('previous_patch')}")
        print(f"  Yesterday's core: {validation.get('previous_core')}")
        if validation.get("policy_changed"):
            print("  Policy changed: today's selected core is different.")
        for check in validation.get("checks") or []:
            y = check.get("yesterday") or {}
            t = check.get("today") or {}
            du = check.get("delta_U")
            du_txt = "n/a" if du is None else f"{du*100:+.2f}pp"
            yn = y.get("n")
            tn = t.get("n")
            yu = y.get("U")
            tu = t.get("U")
            yu_txt = "n/a" if yu is None else f"{yu*100:+.2f}"
            tu_txt = "n/a" if tu is None else f"{tu*100:+.2f}"
            print(
                f"  {check['label']:<6} {check['verdict']:<8} "
                f"U {yu_txt} -> {tu_txt}  dU={du_txt}  "
                f"n {yn if yn is not None else '-'} -> {tn if tn is not None else '-'}"
            )
        print(f"  {validation.get('note')}")

    # Matchup branches
    policy_branches = decision.get("policy_branches") or []
    if policy_branches:
        print("\nMatchup branches (adaptive late swaps)")
        for branch in policy_branches:
            champs = branch.get("champions") or []
            suffix = f"  [{', '.join(champs)}]" if champs else ""
            print(
                f"  {branch['title']}: "
                + ", ".join(row["name"] for row in branch.get("items") or [])
                + suffix
            )

    # Gem Hunter
    gems = decision.get("gems") or []
    if gems:
        print("\nGem Hunter")
        for gem in gems:
            g = gem.get("gem") or {}
            share = g.get("share")
            share_txt = "n/a" if share is None else f"{share*100:.1f}%"
            gu = (gem.get("core") or {}).get("U")
            tu = "n/a" if gu is None else f"{gu*100:+.2f}"
            gg = g.get("G")
            gg_txt = "n/a" if gg is None else f"{gg*100:+.2f}"
            print(f"  {gem.get('set_title')}")
            print(
                f"    core {(gem.get('core') or {}).get('name')}  "
                f"U={tu}  G={gg_txt}  share={share_txt}  "
                f"n={(gem.get('core') or {}).get('n')}"
            )
            if g.get("conf_rank") is not None:
                print(
                    f"    beats baseline: your rank band p={g['conf_rank']:.2f}, "
                    f"higher ranks p={g['conf_prior']:.2f} (n={g.get('n_prior'):.0f})"
                )
            print(
                "    buy: "
                + " -> ".join(row["name"] for row in gem.get("buy_order") or [])
            )

    champ_name = cfg.get("champion_name") or cfg.get("champion", "Kai'Sa").title()
    if dest is None:
        print("\nNothing was installed (--no-install). The item sets are in the output folder.")
        return
    print(f"\nChampion file:\n  {dest}")
    print(f"Client index:\n  {index_path}")
    if league_client_running():
        print("\nLeague is open. Close the client completely, then reopen it.")
        print("Otherwise the client may overwrite ItemSets.json on exit.")
    else:
        print(f"\nOpen League and select {champ_name}. The sets appear under Item Sets.")
        print(f"{cfg['build_title']} is the U path. Gem Hunter sets are named by the core's winrate in your rank band.")
