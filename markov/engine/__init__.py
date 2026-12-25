"""Markov decision, evolution, and evaluation engine."""

from markov.engine.aggregation import (
    actually_built,
    apply_share_floor,
    champion_sample_n,
    depth_baseline,
    max_set_depth,
    scale_sample_floors,
)
from markov.engine.backtest import previous_patches, run_backtest
from markov.engine.carryover import CarriedEvidence, build_evidence
from markov.engine.compat import ItemCompatibility
from markov.engine.evidence import choose_core, core_contenders, local_check
from markov.engine.evolution import (
    calculate_item_stats,
    determine_damage_profile,
    get_adaptive_counter_items,
    get_early_components,
    track_evolution_progress,
)
from markov.engine.gem_hunter import (
    buy_plan,
    compact_path_decision,
    core_identity,
    fetch_gem_prior,
    gem_search_config,
    gem_set_title,
    gem_uid,
    hunt_gem_paths,
    rank_gem_cores,
    score_gem_path,
)
from markov.engine.grid import (
    HYPER_GRID,
    compute_hyper_grid,
    consensus_hyperparams,
    select_hyperparams,
)
from markov.engine.math_utils import (
    ci95,
    compact_score,
    hierarchical_tilde,
    late_utility,
    lookup,
    prob_better,
    score,
    score_path,
    shrink,
    unknown_utility,
)
from markov.engine.pipeline import build_decision
from markov.engine.pooling import (
    RANK_LADDER,
    disjoint_plus_tier,
    fetch_earlier,
    fetch_pooled,
    merge_itemsets,
    pool_tiers_for,
    shares_games,
)
from markov.engine.stagewise import (
    CHAMP_TAGS,
    ITEMS_BY_TAG,
    champion_tags,
    choose_boots,
    choose_late_items,
    items_for_tags,
    joint_finish,
    list_boot_candidates,
    list_late_items,
    list_presence_items,
    live_matchup_branches,
    most_common_extension,
    most_common_sixth,
    pick_late_item,
    rank_paths,
    short_champ_name,
)
from markov.engine.validation import (
    active_blacklist,
    append_history,
    compare_metric,
    last_selected_core,
    load_blacklist,
    load_history,
    previous_calendar_entry,
    rescore_selection,
    save_blacklist,
    update_blacklist,
    validate_against_previous,
    verdict_from_delta,
)
