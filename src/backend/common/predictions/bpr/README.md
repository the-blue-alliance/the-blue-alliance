# BPR (Bayesian Power Rating)

**BPR (Bayesian Power Rating)** is an online match prediction model for The Blue Alliance. Given the six teams on the field before a match starts, BPR predicts:

- **Who will win** (with a calibrated win probability, plus the chance of a tie),
- **How many points each alliance will score** (an expected score, spread/variance, and a Gaussian mixture of the score distribution), and
- **How many Ranking Points (RPs) each alliance will earn** (win/tie RP plus each game-specific bonus RP).

BPR is **strictly online** and **standalone**: it learns match by match as a season unfolds using only historical and live TBA match data, with no external rating services and no access to future match results.

## Design Philosophy

BPR is structured around the FRC game rules and a compact set of fixed priors:

- **Rulebook-first structure:** Game-specific structure comes directly from the published FRC Game Manual (scoring structure, foul transfers, and RP rules), while game-dependent quantities (scoring scale, defense strength, score spread, and RP correlations) are learned online from match results.
- **Minimal tuning knobs:** The Layer-1 core rating engine and primary calibration interfaces are governed by **30 frozen physical priors** in `BPRPrior` (such as year-to-year persistence, between-event drift, pit-turnaround recovery, and win-to-bonus correlation), alongside fixed module-level regularization defaults in the Layer-2 calibration heads and the Layer-3 role model.
- **Tuned, then frozen:** Those priors were tuned on the `2016–2024` training seasons (8 distinct FRC games, excluding 2021), and each model version was frozen prior to out-of-sample evaluation on `2025 REEFSCAPE` and `2026 REBUILT` (see Section 2), with no per-season retuning.

---

## 1. How BPR Works

### The Core FRC Prediction Problem

In FIRST Robotics Competition (FRC), you never see a single robot's score in isolation; you see a **3-robot alliance score** against a 3-robot opponent.

Traditional OPR (Offensive Power Rating) solves a system of linear equations at a single event to split alliance scores into one number per team. That works well after ~30 qualification matches at one event, but runs into real-world FRC problems:

- **Before a team plays its first match**, OPR has no idea whether it is a returning world finalist or a first-year rookie.
- **Early in an event**, solving exact equations on a few matches produces unstable, high-variance estimates.
- **Robots change over a season**: a team's Week 1 robot is often very different from its Week 5 or Championship robot.
- **Robots break down**: a single brownout or broken chain shouldn't erase ten matches of strong play, *unless* the robot looks like it may still be broken in the very next match.
- **Games change every year**: 2019 *Destination: Deep Space* averaged ~55 points per alliance, while 2026 *REBUILT* averaged over 200.

BPR addresses all of these using **Bayesian statistics**: instead of storing a single point estimate for every team, it tracks a **belief** (an estimated skill *plus* an uncertainty bar) and updates that belief continuously as matches are played.

### Step 1: Separating Shared vs. Individual Robot Skill (`s` and `u`)

Look at any modern FRC score breakdown (2016–present). Alliance points naturally fall into two buckets:

1. **Individual robot actions (`u`):** Points FMS records *by driver station* (Robot 1, Robot 2, Robot 3), such as leaving the starting line in Autonomous or climbing the Tower/Stage/Barge in Endgame. Here we know directly which robot scored which points.
2. **Shared alliance scoring (`s`):** Points only reported as an alliance total (such as Fuel in 2026, Coral in 2025, or Notes in 2024), where the three robots contribute together.

BPR gives every team a **2-part skill rating `(s, u)`** instead of a single number. Because `u` is observed directly per robot, BPR learns a team's climb/auto-mobility strength much faster than OPR can, while simultaneously solving for `s` across the alliance and using the correlation between `s` and `u` (strong climbers are often strong scorers too) to improve both estimates.

**Normalizing across games (`SeasonScale`):** To make the same math work for a 55-point game and a 250-point game, BPR maintains a running estimate of the current season's average score and alliance-score standard deviation ($\sigma$). All team skills are measured in **standardized alliance-score units** (multiples of $\sigma$ relative to an average robot). On Match 1 of a new season (optionally warmed up by Week-0 preseason scrimmages), BPR automatically snaps its scale to the new game's scoring level.

### Step 2: Bayesian Beliefs & Learning Over Time

Imagine a bell curve representing BPR's current belief about a team's skill:

- The **center (mean)** is BPR's point estimate of the team's rating.
- The **width (standard deviation / uncertainty)** reflects how confident BPR is in that estimate.

BPR connects these team priors, match observations, and between-event time gaps as factors in a unified **factor graph**, updating all six teams on the field simultaneously as matches are played:

#### 1. Career Prior

Before a team's first match of the year, a veteran program does not start from scratch. BPR splits historical skill into two components: a **slow-moving program component** (capturing multi-year team culture, mentors, and resources; persists ~96% year to year) and a **fast-moving robot/cohort component** (capturing a single year's robot design; persists ~50% year to year). A first-year rookie team with no history starts with a slightly conservative prior mean and a wide uncertainty bar so its first few matches move its rating quickly.

#### 2. Post-Match Bayesian Update

Suppose an alliance scores 30 points higher than predicted. How should BPR split that residual across the three robots?

- A veteran team at its 2nd event this season has a **narrow** uncertainty bar, so its rating moves only slightly.
- A veteran team at its 1st event this season has a **medium** uncertainty bar (anchored by career history), so it shifts moderately.
- A rookie team at its 1st event has a **wide** uncertainty bar, so it absorbs most of the surprise, while match randomness absorbs a share so BPR does not overfit a single match.
- **Outlier protection (Student-t weighting):** If a match has an extreme outlier score (e.g., an anomalous referee adjustment or multiple disconnected robots), BPR automatically down-weights extreme residuals so a single anomalous match cannot corrupt a team's rating.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/factor_graph_match_update_dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/factor_graph_match_update_light.svg">
  <img alt="Single-match Bayesian update showing how a +30 point alliance surprise splits by variance across a 2nd-event veteran, a 1st-event veteran, a 1st-event rookie, and match noise" src="docs/factor_graph_match_update_light.svg" width="100%">
</picture>

#### 3. Between-Event Drift

Between Week 1 and Week 5, teams iterate on their robots, tune autonomous routines, and practice driving. The longer the gap ($\Delta t$ days) since a team's last event, the more BPR widens that team's uncertainty bar (and adds a small upward hardware-iteration drift) so newer performances outweigh older ones. When a team moves straight from a Championship Division onto Einstein minutes later ($\Delta t \approx 0$), its division rating carries over nearly unchanged.

**Factor graph closeup (3 matches, 2 events):** Under the hood, BPR links every team, match, and event in a **factor graph**, where **ovals/pills** represent the unknown ratings BPR is solving for, and **colored squares** represent the observed scores and structural priors connecting them. Each team gets one paired **`(Team ┄ Solo)`** rating per event (`Team` = shared `s`, `Solo` = individual `u`): its blue **Team** wire connects to every 3v3 Match Score it plays (alongside the event's amber **Field Shift**), while its teal **Solo** wire connects to its individual climb/auto readings. Career priors (**Hist** / **Rookie**) anchor a team's debut, and purple **Time Bridges** (`2w`) carry a returning team's rating across events while leaving room for robot upgrades.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/factor_graph_closeup_dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/factor_graph_closeup_light.svg">
  <img alt="Closeup of every BPR factor across 3 FRC matches and 2 events" src="docs/factor_graph_closeup_light.svg" width="100%">
</picture>

#### 4. Global Consistency Across Events

As later events connect previously separate regions (through cross-regional travel in Weeks 2–7 and ultimately at Championship), BPR periodically runs a linear solver (Preconditioned Conjugate Gradient) across the season's event graph so all event strengths stay calibrated on one shared scale.

**Mini-season factor graph (5 events across 4 competition weeks, Weeks 1–7, 20 teams):** Zooming out with the same symbols, read **across a row** to follow one team's season with zero crossing lines, or **down a column** to see all 6 robots in a match. Week 1 runs two simultaneous events (`Event A` & `Event B`) with no overlap; returning teams bridge both groups in Week 3 (`Event C`) before District Champs and Worlds.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/factor_graph_mini_season_dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/factor_graph_mini_season_light.svg">
  <img alt="Left-to-right mini-season factor graph across 5 events, 20 teams, and 25 matches" src="docs/factor_graph_mini_season_light.svg" width="100%">
</picture>

**Whole-season connectivity web (real 2026 REBUILT, 212 official events through Einstein, 3,728 teams):** Zooming out one final step so each event box shrinks to a single dot shows how the real 2026 FRC season connects. Week 1 begins as 28 isolated event pockets (largest ~6%); between Week 2 and Week 3, returning teams and travel through USA Regionals raise the largest connected web from **13.9% → 79.0%**; finally, the 8 World Divisions unite the remaining separate pockets (`FIN/FNC/PCH/FSC` and `Israel`) into **one globally connected component (100%)**, passing same-day (`0d`) ratings directly onto Einstein before rolling over to next year.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/factor_graph_season_2026_dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/factor_graph_season_2026_light.svg">
  <img alt="Whole-season connectivity web of the real 2026 FRC season across 14 districts, USA and Non-US regionals, 8 World Divisions, and Einstein" src="docs/factor_graph_season_2026_light.svg" width="100%">
</picture>

> **Backward calibration vs. online predictions:** Because the global solver links every event in one coupled factor graph, information flows both forward and backward across the season. A later match can subtly refine earlier event ratings. At the extreme, Einstein Finals has a tiny, non-zero mathematical pull all the way back to a team's Week 1 event rating (which also sharpens the final ratings carried into next year's career priors). However, **match predictions are always locked in before a match is played**: `predict_match()` sees only matches completed up to that moment and never uses future results.

<details>
<summary>Symbol-to-code reference (for developers)</summary>

| Diagram Symbol | BPR Concept | Implementation in `graph.py` / `priors.py` |
| :--- | :--- | :--- |
| Blue **Team** / Teal **Solo** pill | Per-event team skill `(s, u)` with cross-component correlation | `_EventBlock` indices `1+2k, 2+2k` (`su_corr = 0.50`) |
| Amber **Field Shift** + **Near 0** | Event scoring offset $\delta_e \sim \mathcal{N}(0, \sigma_{\text{ev}}^2)$ | `_EventBlock` index `0` (`ev_effect_var = 0.004`) |
| Split Red\|Blue **Match Score** | Joint 3v3 shared alliance score likelihood + opponent defense + Student-t outlier weighting | `_build_obs_rows`, `_obs_noise_matrix` (`student_t_nu = 5.0`) |
| Teal **Solo** square (`+15`, etc.) | Direct per-robot climb / auto-leave likelihood on `u` | Individual rows `2..m-1` in `_build_obs_rows` |
| Blue **Hist** / Orange **Rookie** | Start-of-season career prior (`96%` program + `50%` robot) or conservative rookie prior | `_add_anchor`, `rho_prog = 0.96`, `rho_robot = 0.50`, `rookie_z = -0.50` |
| Purple `2w–6w` / Amber `1w` / `0d` bridge | Continuous-time Ornstein–Uhlenbeck transition between consecutive events | `_add_markov_edge`, `_ou_step` (`q_ev = 0.18`, `tau_ev_days = 10.0`) |
| Solid within-event wire bus | Collapsed event variable (within-event per-match drift `q_match = 0.004` marginalized via Schur complement) | `_woodbury_diffuse`, `solve_global` |

</details>

### Step 3: Match Realism, Score Curves & Win Probability

Raw team ratings alone miss several important match-day dynamics. BPR's second layer models these physical effects online. Its output is the **native forecast**, which Step 5 then refines:

- **Event warmup:** Robots tend to score lower in their first 2–3 matches of an event as teams tune and stabilize their robots, then climb along an exponential warmup curve. BPR tracks separate curves for a team's first event of the season vs. later events.
- **Robot health & pit turnaround (`RobotHealth`):** If a robot that has previously scored individual points posts zero (`u = 0`), BPR raises a short-term **breakdown hazard** scaled by how reliably that robot normally scores `u > 0`. That hazard decays exponentially with pit turnaround time (half-life ~30 minutes), reflecting the chance the pit crew fixes the robot before its next match. (In climb-only games like 2026 where many healthy robots never climb, BPR automatically suppresses chronic non-climber penalties and only flags sudden drops by established climbers.) BPR also carries forward each robot's clipped previous-match score residual within the same event.
- **Fouls, DQs, defense, and playoff synergy:**
  - Teams that consistently commit more fouls than average add expected foul points to their *opponent's* score.
  - Teams with elevated qualification disqualification (DQ) rates carry a shrunk DQ adjustment into expected scores and win probability.
  - Strong opponents suppress shared scoring slightly via defense (learned separately for qualification vs. playoff play).
  - In playoffs, a fixed 3-robot alliance plays together repeatedly; BPR learns a small alliance-specific **synergy** adjustment and tracks qualification-seed and upper-bracket context.
- **Full score distributions, not just one number (`CleanCondGmm`):** FRC alliance scores are not strictly Gaussian; they can be slightly skewed or have wider spreads for high-scoring, volatile, or playoff matches. BPR estimates match-specific variance (`PhysicalDispersion`) and fits a 5-component conditional Gaussian mixture per score/playoff regime to historical score residuals (blended smoothly with the global mixture as a season warms up), turning each alliance's prediction into a smooth **discrete probability distribution over integer scores** (0, 1, 2, ..., with any continuous mass below 0 floored at 0).
- **Win probability fusion:** BPR combines the score-margin win probability with a separate **head-to-head Bradley–Terry win model** (which estimates win strength directly from win/loss/tie outcomes rather than score margins) using an online Bayesian logistic model that is mathematically guaranteed to be **strictly Red/Blue symmetric** (swapping Red and Blue always produces exact mirror-image predictions). It also looks at how far each alliance's best and weakest robots stand out, using two **soft ranks** so that near-equal robots share credit instead of swapping places on a tiny rating change. Reported `prob` follows the tie-split convention $\text{prob} = P(\text{win}) + 0.5 \cdot P(\text{tie})$ for the favored `winning_alliance` (consistent with tie outcome $y = 0.5$ in Win Brier).

### Step 4: Bonus Ranking Points & Correlated RP Outcomes

In FRC qualification matches, teams are ranked by **Ranking Points (RPs)**: win/tie RPs plus 2 or 3 game-specific **bonus RPs** (e.g., Energized, Supercharged, and Traversal in 2026; Auto, Coral, and Barge in 2025).

1. **Rule-aware bonus channels (`BonusModel`):** Rather than treating a bonus RP as an opaque yes/no coin flip, BPR models the *underlying game mechanics* from the score breakdown, such as expected Fuel/Notes/Coral counts (`ResidualSumChannel`), per-robot climb/tower capability levels (`DriftingRobotChannel`, respecting exact caps like 2026's 2-robot Auto Tower limit and 2023's 1-robot Auto Charge Station limit), and Coopertition probabilities (estimating whether *both* alliances will cooperate to lower a threshold). For future seasons whose game-specific rules are not yet encoded, `FallbackBonusModel` learns bonus probabilities online directly from team skill and event tier.
2. **Coherent win + bonus correlation (`CoherentRPJoint`):** Winning a match and earning bonus RPs are **not independent**: an alliance with a high Fuel count is more likely to win the match *and* earn both Fuel RPs. BPR learns the statistical correlation ($\rho$) between winning and each bonus RP, the correlation ($\psi$) among bonus RPs, and exact nesting rules (for example, in 2026, earning Supercharged guarantees Energized, so $P(\text{Supercharged}) \le P(\text{Energized})$).

### Step 5: Robot Roles & the Joint Score Law

Steps 1–4 rate how *much* each robot contributes. They do not ask what *kind* of points it contributes, and they forecast the winner and the two scores separately. The third layer does both. It reads the native forecast but never feeds back into it: Layers 1 and 2 learn exactly as if Layer 3 did not exist.

1. **Robot roles (`RoleFilter`):** For each season from 2016 to 2026 (there was no 2021 season), `tasks.py` lists official breakdown fields that split an alliance's shared points into autonomous actions, one main task, and two alternate tasks. BPR tracks six numbers per robot (shared total, those four splits, and individually credited points) with an event-block Kalman filter that keeps the covariance between teammates and allows for sudden jumps, such as a broken or newly working mechanism. The season's units are frozen after the first 64 fully measured qualification alliances (32 matches). Before that, the role model makes no forecast.
2. **One joint score law (`ScoreGrid`, `ScoreReadout`):** BPR builds a single joint distribution over (red score, blue score) from the two native score curves, tilted so that it reproduces the native win probability. Then 47 antisymmetric matchup features (strengths against weaknesses, weakest links, recent form, and defensive pressure) shift it further, by an amount learned online. The win probability, tie probability, and both score curves are read from this one law, so they always agree with each other. Playoff matches therefore report a small nonzero `tie_prob` as well.
3. **Bonus correction (`BonusTilt`):** Each bonus RP gets a small logit correction based on how the three robots complement each other and on the joint score law. One trust weight, learned across bonuses and seasons, scales the correction toward zero when it is not helping. Nested bonuses stay ordered.

From the final score curves, TBA reports:

- `score`: the exact mean (expected value) of the discrete score PMF,
- `score_var`: the exact variance of that PMF, and
- `score_gmm`: a continuous Gaussian mixture (`weights`, `means`, `stds` in points) for charts and API consumers. Mass below 0 belongs at 0. When Layer 3 is active the PMF is no longer an exact Gaussian mixture, so the native components are refit to it with a few EM steps. Across the golden test matches, the refit CDF stays within `0.003` of the PMF's.

Layer 3 needs an official 3v3 match from a season listed in `tasks.py`. Everything else (offseason and preseason events, 2015 and earlier, and **2027 and later until its scoring fields are added to `tasks.py` (`TASKS`, `AUTO_ACTIONS`, `_MOVEMENT`, and `_alternate_tasks`)**) uses the native forecast from Steps 1–4 unchanged.

---

## 2. How BPR Was Tested

Prediction models tuned on the same matches used for evaluation can overfit historical data and degrade on an unseen FRC season. BPR was evaluated under a strict **online, zero-leakage, train / validation / test protocol**.

### Strict Online Chronological Replay (Zero Lookahead)

Every historical match is replayed strictly in chronological order using a **two-phase rule**:

1. **Phase 1 (Predict):** The model receives *only* pre-match information (the 6 team numbers, match level, scheduled/start timestamp, and event metadata). Scores, winners, and breakdowns are withheld, and `predict_match()` is verified to be strictly read-only (it cannot mutate model state).
2. **Phase 2 (Update):** Only *after* the prediction is logged does the model receive the finalized match result and update its ratings.

Within each event, matches follow exact tournament bracket order; across concurrent weekend events, matches are interleaved in chronological play order.

### Strict Train / Validation / Test Discipline

To ensure honest out-of-sample evaluation on unseen FRC games, seasons were separated into four strict partitions:

| Split | Seasons | Scored Matches | Events | Role |
| :--- | :---: | ---: | ---: | :--- |
| **Warmup** | `2002–2015` | *(unscored)* | — | Warms multi-year team program priors before modern 2016+ breakdowns begin. Never scored. |
| **Train** | `2016–2024` | `116,239` | `1,279` | Used during model design and tuning across 8 distinct FRC games (2021 had no official matches). |
| **Validation** | `2025 REEFSCAPE` | `17,846` | `203` | Held-out game (introducing 3 bonus RPs and 3-pt win RPs) used only for out-of-sample validation after freezing model changes. Reused across model versions, so it is not a fresh holdout for v7. |
| **Sealed Test** | `2026 REBUILT` | `18,372` | `213` | Confirmatory holdout. Every opening is logged. v7 was scored once, in a run registered before the data was opened, with no model changes afterward. An earlier BPR version had already been scored on it. |

### Evaluation Metrics

- **Win Accuracy** *(higher is better)*: Percentage of matches where the alliance predicted with $>50\%$ win probability actually won. Easy to interpret, though it ignores probability calibration.
- **Win Brier Score** *(lower is better)*: The average squared error between predicted win probability $p$ and actual outcome $y \in \{0, 0.5, 1\}$ (`0` = loss, `0.5` = tie, `1` = win): $(p - y)^2$. Always predicting 50/50 scores `0.2500`; an oracle scores `0.0000`. Unlike accuracy, Brier is a **proper scoring rule** minimized by well-calibrated probabilities. *(Differences are sometimes noted in basis points, where `1 bp` = `0.0001`.)*
- **Win Log Loss** *(lower is better)*: $-\bigl[y \ln(p) + (1-y)\ln(1-p)\bigr]$. Similar to Brier, but penalizes **overconfident misses** more sharply (predicting 99% and losing incurs a much larger penalty than predicting 70% and losing).
- **Score MAE** *(lower is better)*: Mean Absolute Error, measuring on average how many points off the predicted score was from the actual alliance score.
- **Interval Coverage Error (`CovErr`) & `PIT TV`** *(lower is better)*: Measures whether the **score distribution curve** is well calibrated. If a model says an alliance's score has a 50%, 80%, 90%, or 95% chance of falling inside a given range, `CovErr` measures how far the actual hit rates deviate from 50/80/90/95%. `PIT TV` (*Probability Integral Transform Total Variation*) measures how uniform the percentile rank of actual scores is across the predicted distributions (`0.00` = exact uniformity).
- **RP MAE & Bonus Brier** *(lower is better)*: Average error in predicted qualification Ranking Points per alliance, and average Brier score across all bonus RP predictions.

### Evaluation Results

#### 1. Train Split: `2016–2024` (`116,239` matches / `1,279` events)

| Model | Win Acc | Win Brier | Win Log Loss | Score MAE | PIT TV | CovErr | RP MAE | Bonus Brier |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **BPR** | **`75.54%`** | **`0.15962`** | **`0.48808`** | **`23.35`** | `0.0070` | `0.0011` | **`0.712`** | **`0.10520`** |
| match13 xP | `74.96%` | `0.16468` | `0.50236` | `25.67` | — | — | `0.831` | `0.11670` |
| Statbotics EPA | `70.39%` | `0.19486` | `0.58760` | `35.58` | — | — | `0.945` | `0.12611` |
| Legacy TBA OPR | `69.07%` | `0.19826` | `0.59666` | `28.85` | — | — | `1.000` | — |

> Compared to Legacy TBA OPR across `2016–2024`, BPR cuts Win Brier by **`0.0386`** (`−386 bps`: `0.19826 → 0.15962`), improves Win Accuracy by **`+6.47` percentage points**, and cuts Score MAE by **`5.50` points**, while achieving near-nominal score interval coverage (`50.2% / 80.0% / 89.9% / 94.9%` vs. nominal `50 / 80 / 90 / 95%`).

#### 2. Validation Split: `2025 REEFSCAPE` (`17,846` matches / `203` events)

| Model | Win Acc | Win Brier | Win Log Loss | Score MAE | PIT TV | CovErr | RP MAE | Bonus Brier |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **BPR** | **`79.87%`** | **`0.13515`** | **`0.41944`** | **`17.57`** | `0.0120` | `0.0009` | **`1.001`** | **`0.13435`** |
| match13 xP | `78.91%` | `0.14303` | `0.44161` | `19.50` | — | — | `1.132` | `0.14110` |
| Statbotics EPA | `77.82%` | `0.1495` | `0.4596` | `21.84` | — | — | `1.235` | — |
| Legacy TBA OPR | `73.32%` | `0.1745` | `0.5253` | `22.85` | — | — | `1.420` | — |

> On `2025 REEFSCAPE`, BPR achieved `50.1% / 80.1% / 89.9% / 94.9%` actual score interval coverage (`CovErr = 0.0009`) and improved over Legacy TBA OPR by **`+6.55` percentage points** in Win Accuracy, **`−0.0393`** in Win Brier (`−393 bps`), **`−5.28`** in Score MAE, and **`−0.419`** in RP MAE.

#### 3. Sealed Test Split: `2026 REBUILT` (`18,372` matches / `213` events)

| Model | Win Acc | Win Brier | Win Log Loss | Score MAE | PIT TV | CovErr | RP MAE | Bonus Brier |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **BPR** | **`81.63%`** | **`0.12765`** | **`0.39915`** | **`46.16`** | `0.0118` | `0.0022` | **`0.759`** | **`0.05515`** |
| match13 xP | `80.32%` | `0.13600` | `0.42261` | `51.85` | — | — | `1.000` | `0.05804` |

> On the sealed `2026 REBUILT` season (a high-scoring game with new Fuel & Tower mechanics), BPR achieved `81.63%` Win Accuracy, `0.12765` Win Brier, `0.0118` `PIT TV`, and `0.0022` `CovErr`.

### Trade-Offs & Caveats

- **Smooth score distributions vs. coarse scoring quanta (`2016–2017`):** In `2017 STEAMWORKS`, scores moved in large discrete jumps (rotors worth 40–100 points, climb worth 50 points). BPR intentionally uses a **smooth** continuous-mixture probability curve rather than modeling every game's exact point multiples. That slightly reduces exact-integer score likelihood on `2016–2017` in exchange for simpler code, cleaner percentile curves, and virtually no accuracy difference on modern `2019–2026` games.
- **Speed and memory:** Layer 3 makes BPR slower and larger. Predicting and updating all 16,957 official 2024 matches takes about 5 minutes on one core of a developer workstation (`57` matches/sec), against 3.3 minutes for v4.5. The process ends that season using about `260 MB`, against `140 MB`.
- **First-event uncertainty:** On Match 1 of a team's first event of the season, BPR relies on multi-year program history; it cannot know from match scores alone whether a team rebuilt its robot overnight or brought a new rookie design until the robot hits the field.

---

## 3. Code Layout & Usage

| Module | Role |
| :--- | :--- |
| `priors.py` | Frozen `BPRPrior` dataclass (30 core physical/state-space priors). |
| `scale.py` | `SeasonScale` (online mean/variance normalization and cross-alliance score correlation) and `RobotHealth` (breakdowns, fouls, DQs, playoff bracket context). |
| `graph.py` | `MarkovFactorGraph` (2×2 career filter, continuous-time OU event graph, Block-Jacobi CG solver) and `BradleyTerryGraph`. |
| `distribution.py` | `PhysicalDispersion`, `SymMarginCDF`, `OnlineBayesLink`, and `CleanCondGmm` smooth score PMFs. |
| `rulebook.py` | Self-contained 2016–2026 FRC rulebook tables and TBA score breakdown extractors. |
| `bonus.py` | Rule-aware bonus RP channels (`BonusModel`, `FallbackBonusModel`) and 2-factor Gaussian RP copula (`CoherentRPJoint`). |
| `tasks.py` | Per-season breakdown fields behind each robot role (`TASKS`, `AUTO_ACTIONS`), read only after a match is played. |
| `roles.py` | `RoleFilter`, the 6-part robot-role posterior and its 47 matchup features. |
| `joint.py` | `ScoreGrid` and `ScoreReadout`, the joint red/blue score law behind the final win, tie, and score forecasts. |
| `bonus_tilt.py` | `BonusTilt`, the role-aware correction to each bonus RP probability. |
| `predictor.py` | `BPRPredictor` orchestrator exposing `start_season()`, `end_season()`, read-only `predict_match(event, match)`, and causal `update(event, match)`. |

```python
from backend.common.predictions.bpr import BPRPredictor

predictor = BPRPredictor()
predictor.start_season(2026)

# Strictly read-only pre-match prediction (returns TBA MatchPrediction dict)
pred = predictor.predict_match(event, match)

# Strictly causal post-match update (mutates online state)
predictor.update(event, match)

# Finalize global solve and roll career priors forward to the next season
predictor.end_season(2026)
```

`BPRPredictor` automatically routes `EventType.PRESEASON` (Week-0) matches to `SeasonScale` warmup only and isolates `EventType.OFFSEASON` events so non-standard offseason rules never affect official season ratings.
