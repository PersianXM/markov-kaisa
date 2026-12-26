<div align="center">

<img src="docs/assets/hero.png" alt="Markov Kai'Sa block mark: a brick-built M and a seven-slot buy path" width="720">

# MARKOV KAISA

**Live Lolalytics in. A 7-slot item set out. Maximize $U$, not raw winrate.**

[![version](https://img.shields.io/badge/version-2.1.0-E85A3C?style=flat-square&labelColor=1A1A1A)](https://github.com/PersianXM/markov-kaisa/releases)
[![multi champion](https://img.shields.io/badge/champions-24%20marksmen-E85A3C?style=flat-square&labelColor=1A1A1A)](RUN.bat)
[![any rank](https://img.shields.io/badge/rank-any%20tier-E85A3C?style=flat-square&labelColor=1A1A1A)](RUN.bat)
[![live patch](https://img.shields.io/badge/patch-live-1A1A1A?style=flat-square&labelColor=E85A3C)](https://lolalytics.com/lol/kaisa/build/)
[![python](https://img.shields.io/badge/runtime-python%203-2C4A4A?style=flat-square&labelColor=1A1A1A)](markov_kaisa.py)
[![one click](https://img.shields.io/badge/launch-RUN.bat-F6F1E7?style=flat-square&labelColor=1A1A1A)](RUN.bat)

[Repo](https://github.com/PersianXM/markov-kaisa)
·
[Lolalytics](https://lolalytics.com/lol/kaisa/build/)
·
[Source](markov_kaisa.py)

<p><sub>■ ■ ■  ■ ■</sub></p>

</div>

## Overview

Markov Kai'Sa is a one-key generator for League of Legends item sets. It reads live champion ADC data from Lolalytics, pools your rank with its neighbours, scores each item path against the other paths at the same build depth, and writes up to **three item sets** into the client — one U-max default plus up to two Gem Hunter alternatives that replicated in your own rank.

**Supported champions:**

24 bottom-lane marksmen: Kai'Sa, Tristana, Aphelios, Ashe, Caitlyn, Corki, Draven, Ezreal, Jhin, Jinx, Kalista, Kog'Maw, Lucian, Miss Fortune, Samira, Senna, Sivir, Smolder, Twitch, Varus, Vayne, Xayah, Yunara and Zeri. The evolution tracker is Kai'Sa only.

The launcher lets you pick your champion with arrow keys before every run. Your rank comes from `tier` in `config.json`.

Silver is only the **default**. The same protocol runs on any Lolalytics bracket.

```text
YOU  ■  CHAMPION  ■  LOLALYTICS  ■  SCORE U  ■  ITEMSETS.JSON
```

<p align="center"><sub>■  ■ ■ ■ ■ ■  ■</sub></p>

## Features

<table>
<tr>
<td width="33%" valign="top">
<img src="docs/assets/icon-live.png" alt="stacked live-data bricks" width="40"><br>
<strong>LIVE PATCH</strong><br>
Reads the patch Lolalytics is serving now. No hardcoded version.
</td>
<td width="33%" valign="top">
<img src="docs/assets/icon-rank.png" alt="three rank bricks" width="40"><br>
<strong>ANY RANK</strong><br>
Set <code>tier</code> in <code>config.json</code>. Iron through Challenger, plus the <code>+ / all</code> filters.
</td>
<td width="33%" valign="top">
<img src="docs/assets/icon-utility.png" alt="U-shaped brick" width="40"><br>
<strong>U, NOT RAW WR</strong><br>
Shrinkage, advantage over same-depth builds, then an uncertainty penalty.
</td>
</tr>
<tr>
<td width="33%" valign="top">
<img src="docs/assets/icon-slots.png" alt="seven inventory bricks" width="40"><br>
<strong>7 SLOTS</strong><br>
Six legendaries and boots. Item 6 uses late presence when the API stops at 5.
</td>
<td width="33%" valign="top">
<img src="docs/assets/icon-check.png" alt="check built from bricks" width="40"><br>
<strong>NEXT-DAY CHECK</strong><br>
Yesterday's core is rescored on today's sample. <code>--backtest</code> scores picks on the next patch.
</td>
<td width="33%" valign="top">
<img src="docs/assets/icon-prior.png" alt="two-layer prior bricks" width="40"><br>
<strong>RANK + PRIOR</strong><br>
Your rank and its neighbours are the likelihood. The last four patches and a higher rank lend their <em>advantages</em> as the prior.
</td>
</tr>
<tr>
<td width="33%" valign="top">
<img src="docs/assets/icon-utility.png" alt="U-shaped brick" width="40"><br>
<strong>GEM HUNTER</strong><br>
Underpicked cores that beat the baseline in your rank <em>and</em> in higher ranks. Zero to two extra sets.
</td>
<td width="33%" valign="top">
<img src="docs/assets/icon-rank.png" alt="champion pick bricks" width="40"><br>
<strong>MULTI CHAMPION</strong><br>
Pick any of 24 marksmen in the launcher. Each champion gets its own history and item sets.
</td>
<td width="33%" valign="top">
<img src="docs/assets/icon-live.png" alt="counter bricks" width="40"><br>
<strong>LIVE COUNTERS</strong><br>
Pre-built late-item branches for your hardest matchups from live counter data.
</td>
</tr>
</table>

<p align="center"><sub>■ ■    ■ ■ ■</sub></p>

## Architecture

<div align="center">
<img src="docs/assets/architecture.png" alt="Block pipeline: YOU to LOLALYTICS to SCORE U to ITEM SET" width="720">
</div>

```text
┌──────────┐     ┌──────────────┐     ┌──────────┐     ┌───────────┐
│   YOU    │ ──► │  LOLALYTICS  │ ──► │  SCORE U │ ──► │ 3 SETS    │
│  champ + │     │ Actually-    │     │ shrink,  │     │ U + 2 gem │
│  rank +  │     │ Built paths  │     │ Δ, CI, G │     │ hunters   │
│  RUN.bat │     │ + counters   │     │          │     │           │
└──────────┘     └──────────────┘     └──────────┘     └───────────┘
```

State is the items already bought. Action is the next brick. Reward is conditional $U$: the advantage over the other options at that same decision point.

<p align="center"><sub>■ ■ ■ ■  ■</sub></p>

## Installation

Needs **Python 3**. No pip packages — stdlib only. Clone, then double-click the launcher.

```bat
git clone https://github.com/PersianXM/markov-kaisa.git
cd markov-kaisa
RUN.bat
```

League install path is in `config.json` (`league_root`). Default points at `G:\Riot Games\League of Legends`.

<p align="center"><sub>■  ■ ■  ■</sub></p>

## Quick Start

1. Run `RUN.bat`.
2. **Up / Down** to pick a champion. **Enter** confirms. **Esc** cancels.
3. Wait for the fetch + score pass. The first run per champion also downloads four earlier patches.
4. Fully close League, then reopen it. Your own item sets are kept; `ItemSets.json.bak` holds the file as it was before the run.
5. Select your champion. Open **Item Sets**. Use **Markov \<Champion\>**.

The launcher does not ask for a rank. To change it, edit `tier` in `config.json`.

```bat
RUN.bat
```

<p align="center"><sub>■ ■ ■  ■ ■ ■</sub></p>

## Usage

### Launcher (recommended)

```bat
RUN.bat
```

The launcher shows the champion menu, reads your rank from `tier` in `config.json`, lists the ranks pooled around it, runs the protocol, and installs the default item set plus any Gem Hunter sets that passed replication.

### Command line

```bash
# Interactive champion + rank picker
python markov_kaisa.py --pick-champ
python markov_kaisa.py --pick-tier

# Direct run with arguments
python markov_kaisa.py --champion kaisa --tier silver
python markov_kaisa.py --champion tristana --tier gold
python markov_kaisa.py --champion kaisa --tier emerald_plus

# Out-of-sample check: pick on each of the last 5 patches, score on the next one
python markov_kaisa.py --champion kaisa --tier silver --backtest 5
```

| Flag | Effect |
| :--- | :--- |
| `--champion`, `--champ` | Champion to build for (`kaisa`, `jinx`, `"miss fortune"`, ...). An unknown name is an error |
| `--pick-champion`, `--pick-champ` | Interactive champion picker menu |
| `--tier` | Lolalytics rank filter (`iron` … `challenger`, `platinum_plus`, `all`) |
| `--pick-tier` | Interactive rank picker menu |
| `--print-pool` | Print the ranks pooled into the scored sample for `--tier`, then exit |
| `--backtest [N]` | Patch-to-patch backtest over the last `N` patches (default 4). Installs nothing |
| `--no-install` | Score and write `output/` only. Leaves League and the history untouched |

### Output files

| Brick | Writes |
| :--- | :--- |
| `output/decision.json` | Scores, $U$, grid, gem data |
| `output/validation.json` | Daily validation results |
| `output/RIOT_ItemSet_Markov.json` | Main U-max item set |
| `output/RIOT_ItemSet_GemHunter_1.json` | Gem Hunter slot 1 |
| `output/RIOT_ItemSet_GemHunter_2.json` | Gem Hunter slot 2 |
| `output/backtest.json` | Last `--backtest` result |
| `output/samples/` | Finished patches, downloaded once |
| `history/daily.jsonl` | Validation snapshots |
| `Config\Champions\<Champ>\Recommended\` | Client item sets |
| `Config\ItemSets.json` | Client item set index |

<p align="center"><sub>■ ■  ■  ■ ■</sub></p>

## Configuration

Edit `config.json` for paths and floors. Champion and rank do **not** belong there for daily use — pick them in the launcher.

| Key | Role | Default |
| :--- | :--- | :--- |
| `league_root` | League install path | `G:\Riot Games\League of Legends` |
| `region` | Your server. Used only as a consistency check | `euw` |
| `pool_region` | Region filter of the scored sample | `all` |
| `pool_tier_span` | Neighbouring ranks pooled on each side of yours (`0` = your rank only) | `1` |
| `carry_patches` | Earlier patches whose evidence is carried forward (`0` = off) | `4` |
| `carry_drift` | How far a build's true advantage moves between patches (winrate, 1 sd) | `0.006` |
| `carry_season_drift` | The same, across the start of a new season | `0.012` |
| `carry_rank_gap` | Extra noise put on the higher rank's evidence (winrate, 1 sd) | `0.01` |
| `min_patch_games` | Below this many games on a new patch, the previous patch is scored | `2000` |
| `alpha_rank` | Empirical Bayes shrinkage strength (fixed, not tuned on U) | `800` |
| `lambda_risk` | CI penalty weight (fixed, not tuned on U) | `0.55` |
| `swap_slack` | Hide a swap once the data puts it this far below the other late items | `0.01` |
| `tie_confidence` | P(top core is better) needed before a core stops counting as tied | `0.90` |
| `finish_confidence` | The same for items 4–5 and item 6: the last run's choice stays until another is better with this probability | `0.80` |
| `n_min_*` | Hard sample floors by stage (scale on fresh patches) | varies |
| `min_pick_share_*` | Drop rare paths below this share | varies |
| `fade_blacklist_streak` | Consecutive faded days before blacklisting a core | `3` |
| `fade_blacklist_days` | Duration of a core blacklist | `7` |
| `gem_alpha_scale` | Gem shrinkage relative to U path | `0.25` |
| `gem_lambda_scale` | Gem CI penalty relative to U path | `0.65` |
| `gem_n_min_core` | Sample floor for a gem core, in your rank and in the replication sample | `120` |
| `gem_min_confidence` | P(beats baseline) a gem needs in each of the two samples | `0.95` |
| `gem_prior_tier` | Independent replication sample for gems | `platinum_plus` |
| `gem_max_pick_share` | Only cores below this share of your rank's games | `0.12` |
| `gem_rarity_bonus` | Rarity log-bonus weight | `0.005` |
| `gem_count` | Maximum extra item sets to write | `2` |

```json
{
  "build_title": "Markov Kai'Sa",
  "champion": "kaisa",
  "tier": "silver",
  "region": "euw",
  "pool_region": "all",
  "pool_tier_span": 1,
  "alpha_rank": 800,
  "lambda_risk": 0.55
}
```

<p align="center"><sub>■    ■ ■ ■ ■</sub></p>

## The formula

<div align="center">
<img src="docs/assets/formula-u.png" alt="U equals shrunk winrate minus baseline, minus lambda times CI95" width="720">
</div>

Raw winrate is the wrong objective. It rewards rare paths and paths that only finish when you are already winning.

Winrate also rises with build depth on its own, because lost games end before late items are finished (Kai'Sa, Silver, patch 16.22: 48.2% with one item, 51.3% with three, 52.8% with four). So every path is compared with $b_t$, the pooled winrate of **all paths at the same depth** $t$, never with the champion's overall winrate. For a late item, $b_t$ is the pooled winrate of the sibling items after the same prefix.

$$
\hat p = \frac{W}{n}
\qquad
\tilde p = \frac{W + \alpha\, b_t}{n + \alpha}
\qquad
\Delta = \tilde p - b_t
$$

$$
\mathrm{CI}_{95} = 1.96 \sqrt{\frac{\tilde p\,(1-\tilde p)}{n+\alpha}}
\qquad
U = \Delta - \lambda\cdot\mathrm{CI}_{95}
$$

| Symbol | Meaning |
| :---: | :--- |
| $W,\,n$ | Actually-Built wins and games |
| $b_t$ | Pooled winrate of every path at the same depth (or of the sibling items) |
| $\alpha$ | Shrinkage |
| $\lambda$ | Risk penalty |
| $U$ | What we maximize: advantage over the alternatives, net of risk |

A path with $n < n_{\min}$ has no $U$. It is rejected. A slot that had to be filled by a "most common" fallback is scored as $n = 0$, that is $U = -\lambda\cdot\mathrm{CI}_{95}$ at $n = \alpha$, so missing data can never outrank a measured option.

$\alpha$ and $\lambda$ are fixed in `config.json`. $U$ always grows as either one shrinks, so "pick the pair with the best $U$" only ever selects the weakest penalty. The $\alpha/\lambda$ grid is reported as a sensitivity check: how many cells agree on the top core.

### Which sample

| Question | Sample | Why |
| :--- | :--- | :--- |
| What do I score? | Your rank **and its neighbours**, **all regions** | Region does not change which builds win (Silver EUW vs Silver KR core advantages differ by noise only), adjacent ranks agree, and one rank in one region is too thin: a 1pp gap needs about 40k games per build |
| Does my rank disagree? | Your rank alone, all regions | Shown as a consistency check next to the pick |
| Does my server disagree? | Your rank, your region | Shown as a second consistency check |
| Prior | The last 4 patches of the same pool, and a higher rank | Only advantages over their own baselines are transferred; a higher rank that overlaps the pool is not used |
| Gem replication | The lowest `*_plus` filter above the pool | Shares no games with the scored sample |

**Why neighbours.** Rank does change some answers (Silver and Platinum+ partly disagree), so the pool stops at the adjacent ranks. Between adjacent ranks the spread of a core's advantage is 0 to 0.5 winrate points, far below the sampling noise of one rank. Measured on Kai'Sa over patches 16.17 to 16.22, predicting next-patch **Silver-alone** advantages from Bronze+Silver+Gold instead of Silver cut the squared error by 30% for cores, 22% for fourth items and 12% for fifth items. Plain sums are used; re-centring each rank or precision-weighting changed that by under 1%. `pool_tier_span: 2` (adds Platinum for Silver) measured 35% / 29% / 22%, at the price of leaning on ranks that play differently.

### Ties and the default core

The core is chosen on core-level evidence only. Late-item scores come from smaller, longer-game samples and no longer vote on the core.

$$
P(\text{top} > c) = \Phi\!\left(\frac{\Delta_{\text{top}} - \Delta_c}{\sqrt{\sigma_{\text{top}}^2 + \sigma_c^2}}\right)
\qquad
\sigma^2 = \frac{\tilde p\,(1-\tilde p)}{n+\alpha}
$$

A core is **tied** with the top one while $P < $ `tie_confidence`. The summary lists the tier, and a previous default that is still tied is kept, so the build does not flip between runs on noise. It switches only when the previous default is clearly behind. A previous default that drifted just below the pick-share floor stays comparable, so popularity alone cannot force a switch.

### Gem Hunter scoring

Gem Hunter scans hundreds of rare cores, so the best-looking one is usually luck. A core only counts as a gem when it beats the depth-3 baseline in **your own rank band** and again in an **independent higher-rank sample** (Platinum+ / all for Silver), each with $P \ge$ `gem_min_confidence`. A core that only wins in higher ranks is not a gem for your rank. Survivors keep the same $U$ plus a rarity bonus; between zero and two sets are written, never padded.

$$
G = U_{\mathrm{gem}} + \nu \log(s_{\max} / s)
$$

$s$ is the share of your rank band that builds the same three items in any order. Cores already chosen by the U path are excluded. Slot 1 prefers a different third item on the same first item. Slot 2 prefers a different first item. Both slots rank by $G$ from live data. Each surviving core gets its own League item set named by its raw winrate **in your rank band** (`Gem Hunter 53%`).

### Actually-Built aggregation

**Actually-Built**, not Exact: losers who FF never finish Exact rows, so Exact WR is biased down.

$$
n_t(i_1,\ldots,i_t)
=
\sum_{k \ge t}
n^{\mathrm{exact}}_k(i_1,\ldots,i_t,\,\cdot)
$$

### Joint finish search

Stagewise choice selects one item at a time:

$$
\pi^\star = \arg\max_{i_t} \; U(i_t \mid i_1,\ldots,i_{t-1})
$$

The core is fixed first (see *Ties and the default core*). Joint finish then picks boots and items 4–6 **for that core** with a single objective, each term being an advantage over the sibling options of its slot:

$$
U_{\mathrm{joint}} = \tfrac12 U_{45} + \tfrac14 U_{\mathrm{boots}} + \tfrac14 U_{6}
$$

Late slots have few games, so the best score often leads by less than its noise. The last run's items 4–5 (as an ordered pair) and then its item 6 are therefore kept while $P(\text{best is better}) < $ `finish_confidence`, provided the core is the same. A choice that drops under the sample floor stays comparable down to 20 games.

Measured on the 8 most-played cores of Kai'Sa and Tristana, choosing on one patch and scoring on the next (patches 16.18 to 16.24):

| | Finish changed between patches | Items 4–5 vs always taking the top score |
|---|---|---|
| Kai'Sa | 58% → 18% | +2.45 points |
| Tristana | 62% → 12% | +0.59 points |

The threshold was chosen on these same patches, and the winrate differences are small-sample numbers. Read them as "holding does not cost winrate", not as a gain. With only 10% of a patch's games, holding a Tristana item 6 did about 0.7 points worse.

### Carried evidence

A new patch rarely changes which builds win, so starting from zero every two weeks wastes most of what is known. Each path's true advantage $a$ is tracked with a one-dimensional Kalman filter instead:

$$
a_0 \sim N\!\left(0,\ \tfrac{b(1-b)}{\alpha}\right)
\qquad
\hat a_k \sim N\!\left(a_k,\ \tfrac{b(1-b)}{n_k}\right)
\qquad
a_{k+1} = \sqrt{\rho}\,a_k + \varepsilon
$$

Earlier patches are measurements $\hat a_k$, the advantage drifts by `carry_drift` between them, and the higher rank adds one more measurement with `carry_rank_gap` of extra noise. The filter's mean and variance become the shrinkage target and the effective $\alpha$ of the formula above. With no history this is exactly the plain formula. If this patch contradicts the past by more than 3.5 standard deviations (an item was reworked), the past is dropped for that path.

**Does it help?** Measured in winrate points on games the model had not seen: a patch was split at random, a share of the rank band was used for scoring, and the pick was judged on the rest of Silver (patches 16.19 to 16.24).

| Share of the patch seen | Path forecast error, before → after | Advantage of the picked core, before → after | Gain (± 1 s.e., 6 patches) |
| :--- | :---: | :---: | :---: |
| Kai'Sa 5% | 1.48 → 0.16 | +1.85 → +2.33 | +0.48 ± 0.25 |
| Kai'Sa 20% | 0.83 → 0.11 | +2.22 → +2.61 | +0.39 ± 0.21 |
| Kai'Sa 60% | 0.27 → 0.05 | +2.28 → +2.59 | +0.30 ± 0.16 |
| Tristana 5% | 3.42 → 0.28 | +2.43 → +2.58 | +0.15 ± 0.10 |
| Tristana 20% | 1.70 → 0.24 | +2.57 → +2.62 | +0.05 ± 0.05 |
| Tristana 60% | 0.47 → 0.07 | +2.57 → +2.57 | 0.00 |

Error is squared winrate points over all 3 to 5 item paths, with sampling noise subtracted. The forecast gain is large and holds for both champions. The gain in the picked core points the same way but is within about two standard errors, so read it as likely, not proven. The noise levels came from a coarse grid on these same patches; neighbouring values score nearly the same. On a complete patch the core was already right: in `--backtest 4` carried evidence changed no Kai'Sa or Tristana pick.

**New season.** Riot's own patch list says which patch came before X.1, so evidence and the early-patch fallback continue across the season boundary. That step drifts by the larger `carry_season_drift`, and builds with items the shop no longer sells are dropped when the previous patch is scored. Simulated with the first games of 16.24 played as a season opener, the average advantage of the picked core after 2,000 games rose from +0.64 to +2.20 for Kai'Sa and from +1.84 to +2.75 for Tristana. This is a best case: a real season opener changes items, no such rollover is available to test on, and `carry_season_drift` is therefore a judgement, not a fit.

| Your rank | Prior rank |
| :--- | :--- |
| Iron – Gold | Emerald / all |
| Platinum – Emerald | Diamond / all |
| Diamond – Diamond+ | Master / all |
| Master+ / all | All / all |

<p align="center"><sub>■ ■ ■ ■ ■</sub></p>

## Decision protocol

The 8-step pipeline runs every time you launch:

```text
Step 1  ─  Resolve live patch (score the previous one while the new one is nearly empty)
Step 2  ─  Fetch Actually-Built item sets (rank + neighbours, your region, higher rank, last 4 patches)
Step 3  ─  Compute per-depth baselines b_t; scale sample floors if early patch
Step 4  ─  Fixed α, λ; grid reported as a sensitivity check
Step 5  ─  Core by U on depth-3 and carried evidence, tie tier, keep a tied previous default
Step 6  ─  Joint(boots, 4, 5, 6) for that core; items that exclude each other never meet
Step 7  ─  Gem Hunter: underpicked cores that replicate in rank and in higher ranks
Step 8  ─  Daily validation: rescore yesterday's core on today's data
```

### Validation verdicts

| Verdict | Meaning |
| :--- | :--- |
| `stable` | $\lvert \Delta U \rvert < 0.005$ |
| `improved` | $\Delta U \ge +0.01$ |
| `faded` | $\Delta U \le -0.01$ |
| `mild` | In between |

Three consecutive `faded` verdicts trigger a **core blacklist** (default 7 days). Snapshots scored under an older definition of $U$ are not compared.

### Backtest

Daily validation reuses the same patch's growing sample, so it cannot tell skill from luck. `--backtest N` freezes the pick on each of the last `N` patches, made on the pooled sample, and scores it on the **next** patch in **your rank alone** against the most-played core. It reports the pooled out-of-sample edge in winrate points with its interval. If that interval sits on zero, the model is not beating "build what everyone builds". It also reports the edge over scoring each patch alone, and how far off the forecasts were with and without carried evidence.

<p align="center"><sub>■ ■  ■ ■</sub></p>

## In-game item set guide

| Block | Use |
| :--- | :--- |
| Starting | Blade + potion |
| Buy order | Default 7-slot path |
| Late swaps | Replace items 4–6 only. "Instead of X" means the swap cannot be bought next to X |
| Vs live weak matchups | Late swaps for hardest current counters |
| Vs tanks / burst / AP | Late swaps that players of this core really finish, best first |
| Wards | Control + sweeper |
| **Markov \<Champion\>** | The U-max path. Default. |
| **Gem Hunter 53%** | Up to two underpicked cores that replicated, titled by the core's winrate in your rank. Same start/runes, own buy order. |

Do not swap the 3-item core for a situational brick. Pick late items from the
matchup block that fits the enemy team you see in that game. Pick a Gem Hunter
set only when you want the underpicked path, not the conservative U path.

<p align="center"><sub>■ ■  ■ ■</sub></p>

## Project structure

```text
markov-kaisa/
├── RUN.bat                 launcher: champion picker, rank from config.json
├── markov_kaisa.py         clean CLI entrypoint (backward-compatible)
├── config.json             paths, floors, hyper defaults
├── README.md
├── docs/assets/            block graphics for README
├── markov/                 modular Python package
│   ├── config.py           auto-detects League root & loads config
│   ├── data/               DDragon & Lolalytics APIs + caching
│   ├── engine/             Bayesian math, rank pooling, carried evidence, item conflicts, evidence tiers, backtest, evolutions, Gem Hunter
│   ├── client/             ItemSet JSON builder & client index installer
│   └── cli/                interactive menus & colored summary printer
├── tests/                  automated test suite (unit tests)
├── history/
│   ├── daily.jsonl         validation snapshots (gitignored)
│   └── blacklist.json      faded core blacklist (gitignored)
└── output/
    ├── decision.json       full decision payload with evolutions & gold
    ├── validation.json     daily check results (gitignored)
    ├── RIOT_ItemSet_*.json item set files with component blocks (gitignored)
    ├── samples/            finished patches, downloaded once
    ├── cache_items.json    DDragon item name cache
    ├── cache_champions.json DDragon champion cache
    ├── selected_champion.txt launcher state
    └── selected_rank.txt   written by --pick-tier
```

<p align="center"><sub>■  ■ ■ ■  ■</sub></p>

## Technology stack

```text
┌────────────┐  ┌────────────┐  ┌────────────┐  ┌────────────┐
│  PYTHON 3  │  │ LOLALYTICS │  │  DDRAGON   │  │ LEAGUE CFG │
│  stdlib    │  │  API + HTML │  │  items +   │  │ ItemSets   │
│  only      │  │  counters  │  │  champions │  │  .json     │
└────────────┘  └────────────┘  └────────────┘  └────────────┘
```

No extra pip packages for the generator. Stdlib only (`http.client`, `json`, `math`, `argparse`, `uuid`, `re`, `winreg`, `unittest`).

<p align="center"><sub>■ ■ ■    ■</sub></p>

## Roadmap

```text
[■] stagewise U
[■] joint late search
[■] any-rank picker
[■] daily holdout
[■] live counter late-item branches
[■] gem hunter (two extra item sets)
[■] multi-champion support (24 marksmen)
[■] champion picker menu
[■] early-patch sample floor scaling
[■] core blacklist on consecutive fades
[■] modular package architecture (markov/)
[■] kai'sa evolution tracker & level breakpoints
[■] early component curves & first-back spikes
[■] adaptive situational branches (AD vs AP profile)
[■] auto-detection of league of legends install path
[■] automated unit test suite (tests/)
[■] per-depth baselines (no survivorship bonus for deeper builds)
[■] pooled-region sample with a local consistency check
[■] tie tiers and a sticky default core
[■] gem replication in the player's own rank
[■] patch-to-patch backtest
[■] pool neighbouring ranks, with a rank-alone consistency check
[■] evidence carried over from earlier patches
[■] counter swaps ranked by data, no conflicting items
[ ] tie tiers for late items (4–6 still switch between near-equal options)
[ ] matchup-specific winrates for late items (purpose groups are still a fixed list)
[ ] support synergy branches
[ ] true 7-slot likelihood if Lolalytics adds itemSet6
```

This remains an **under-model estimator**, not a causal proof of the best build. The same three items in a different order can differ by about 2 winrate points, as much as the edge being maximised, and part of that is players who were already ahead. Do not read an advantage as winrate you will gain. Baselines, replication and the backtest remove noise and survivorship; they do not remove selection, since the players who choose a build differ from those who do not.

<p align="center"><sub>■  ■  ■</sub></p>

## Contributing

Open an issue or a PR on [`PersianXM/markov-kaisa`](https://github.com/PersianXM/markov-kaisa). Keep changes small: one protocol brick per PR.

<p align="center"><sub>■ ■ ■ ■  ■ ■</sub></p>

## License

No license file is published in this repository yet. Treat the code as source-available until one is added.

---

<div align="center">

**$\arg\max U$** &nbsp;■&nbsp; not &nbsp;■&nbsp; **$\arg\max \hat p$**

<sub>■ Markov Kai'Sa ■ any rank ■ live data ■ multi champion ■</sub>

</div>
