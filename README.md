# Project Vulpix 2.0 — Championship Pokémon TCG Simulator, Deck Builder & AI Coach Suite

A complete, zero-dependency Python Pokémon TCG Standard Format simulator, Multi-Determinization ISMCTS AI engine, 2nd-Order Anti-Meta Tournament Optimizer, Interactive AI Coach, and 5-tab Web Analytics Dashboard updated for the **December 2026 Standard Format (Regulation Marks H, I, J — Temporal Forces through Delta Reign)** and verified **LAIC São Paulo, Stuttgart, and Las Vegas Regional** metagames.

---

## 🌟 Core Capabilities

### 1. Complete December 2026 Standard Catalog (`sync_standard_cards.py` + `cards.json` + `standard_prints.json`)
- **1,467 Unique Official Standard-Legal Cards (H/I/J + Basic Energies)** synced directly from TCGdex (`1,202` Pokémon, `240` Trainers, `25` Energies, all `29` official ACE SPECs — **3,382 prints across all 20 Standard sets** from *Temporal Forces* `TEF` through *Delta Reign* `DLR`).
- **One-Command Sync**: Re-run `python sync_standard_cards.py` anytime a new set drops to pull new cards & prints while preserving hand-tuned engine overrides.
- **Exact `SET NUMBER` PTCGL / Limitless Import**: Indexes **5,252** set-code + collector-number keys (`DLR 84`, `PFL 84`, `DRI 12`, `POR 81`, etc.) plus accent-insensitive resolution (`Poke Pad` → `Poké Pad`) and live **Standard H/I/J Rotation Legality Badges** highlighting any rotated Regulation Mark G cards.

### 2. Authentic December 2026 Standard Rules Engine (`Game Engine.py`)
- **Official Rulebook Compliance**: 7-card opening hand & separate 6-card Prizes, Mulligan tracking, P1 Turn-1 restrictions (with `Carmine` Turn-1 exception), strict Stage-2 `Rare Candy` evolution validation, Weakness ($\times 2$), Resistance ($-30$), Special Conditions + Pokémon Checkup, `Area Zero Underdepths` 8-bench expansion & bench-shrink rule, and 1-per-deck ACE SPEC enforcement (including Energy ACE SPECs).
- **Verified December 2026 Meta Mechanics**:
  - *Mega Rayquaza ex* (`Ruler's Roar` top-4 Basic Energy attach on bench play + `Storm Emerald` $50\times$ Fire & Lightning Energy in play) & *Azurill* (`Bouncy-Bounce Charge`).
  - *Mega Lopunny ex* (`Gale Thrust` $60 + 170 = 230$ on switch-in + `Spiky Hopper` $160$ shred through *Crustle*).
  - *Hydrapple ex* (`Ripening Charge` Grass attach + 30 heal + `Syrup Storm` $30 + 30\times$ Grass Energy in play).
  - *N's Zoroark ex* (`Trade` + `Night Joker` copying *N's Darmanitan*, *N's Zekrom* `Rampaging Thunder`, *N's Reshiram*) & *N's PP Up*.
  - *Lillie's Clefairy ex* (`Fairy Zone` Dragon $\rightarrow$ Psychic $\times 2$ Weakness + `Full Moon Rondo`), *Mega Kangaskhan ex* (`Run Errand` + `Rapid-Fire Combo`), *Meowth ex* (`Last-Ditch Catch`), *Lillie's Pearl* ($-1$ Prize).
  - *Dragapult ex* (`Phantom Dive`) & *Blaziken ex* (`Seething Spirit`), *Dusknoir* (`Cursed Blast`), *Budew* (`Itchy Pollen` Item Lock), *Psyduck* (`Damp` blocking `Cursed Blast`).
  - *Dipplin* (`Festival Lead` double-attack) + *Thwackey* (`Boom Boom Groove` free card search under *Festival Grounds*).
  - *Crustle* (`Mysterious Rock Inn` ex-wall), *Alakazam* (`Powerful Hand`) + *Dudunsparce* (`Run Away Draw`), *Slowking* (`Seek Inspiration` + *Academy at Night*), *Mega Excadrill ex* (3-Prize, `Maximum Drilling` 330 dmg) + *Metang* (`Metal Maker`).
  - **2026 H/I/J Staples & ACE SPECs**: *Battle Cage* (blocks bench damage counters), *Team Rocket's Watchtower* (shuts off Colorless Abilities), *Neutralization Zone*, *Air Balloon* ($-2$ retreat), *Counter Gain*, *Poké Pad*, *Mega Signal*, *Dawn*, *Hilda*, *Judge*, *Carmine*, *Kieran*, *Pokégear 3.0*, *Brilliant Blender*, *Sacred Ash*, *Energy Switch*, *Prism Energy*, *Neo Upper Energy*, *Legacy Energy* ($-1$ Prize), *Enriching Energy*, *Ignition Energy*, *Mist Energy* — plus a generic text-driven Standard Trainer fallback so all 240 Standard Trainers execute meaningfully in simulation.

### 3. True Single-Observer ISMCTS, AI Coach & 5-Layer Optimality Suite (`ai_opponents.py`, `ai_coach.py`, `verify_ai_optimality.py`)
- **Single-Observer Information-Set MCTS (`MCTSController`)**:
  - **Honest Imperfect-Information Determinization**: Randomizes BOTH opponent hidden zones (`hand + deck + prizes`) AND active player's unknown `deck + prizes` (preserving only intentionally stacked top-deck cards via `Academy at Night` / `Ciphermaniac`).
  - **Unified Information-Set Tree**: Semantic index-independent action keys + availability-aware ISMCTS-UCB + PUCT move priors + multi-action same-turn max-mean backup (`effective_q`) + root-turn discounting.
  - **Strictly Zero-Sum Evaluation**: `eval(s, P1) + eval(s, P2) == 0.0` across all states, paired with full turn-boundary rollouts and explicit target branching for `Boss's Orders`, `Counter Catcher`, `Prime Catcher`, `Switch`, and `Cursed Blast`.
- **5-Layer Verification Harness (`verify_ai_optimality.py`)**: Audits hidden-info leaks, zero-sum symmetry, **10 Championship Tactical Puzzles**, monotonic Elo scaling (`Random < Greedy < SO-ISMCTS`), and annotated turn-by-turn replays with tree telemetry.
- **15 Active December 2026 Tournament Archetypes (100% H/I/J Legal)** from **LAIC São Paulo**, **Stuttgart Regional**, and **Las Vegas Regional**: *Dragapult ex*, *Dragapult / Blaziken ex*, *N's Zoroark ex*, *Teal Mask / Lillie's Clefairy (Basic Box)*, *Mega Lopunny ex / Dusknoir*, *Slowking*, *Alakazam / Dudunsparce*, *Teal Mask / Hydrapple ex*, *Mega Rayquaza ex*, *Mega Excadrill ex / Metang*, *Crustle*, *Dipplin / Thwackey (Festival Lead)*, *Raging Bolt ex*, *Ceruledge ex*, and *Terapagos ex* (plus 4 legacy G-mark archetypes kept tagged for historical comparison).
- **Scratch Synthesizer & 16 Rogue Archetypes**: Builds 100% H/I/J Standard-legal 60-card decks around any of the 1,202 Standard Pokémon.
- **2nd-Order Anti-Meta EV Optimizer**: Presets for **Dec 2026 LAIC/Vegas**, **Worlds Day 1**, and **Worlds Day 2** with optional **2nd-Order Counter-Meta Shift** modeling.
- **Equal-AI Meta Gauntlet & Strategy Planner**: Unbiased win-rate testing across the 15 active Dec 2026 archetypes, true mulligan telemetry, 3-3 / 2-2-2 prize maps, Weakness $\times 2$ / Fairy Zone math, and Stadium/Wall threat alerts.

### 4. 5-Tab Visual Analytics & Coaching Web Suite (`run_app.py`, `server.py`, `web/`)
1. **Meta Gauntlet** — Paste any PTCGL/Limitless decklist with live H/I/J rotation validation, select AI Tier, and inspect Chart.js bar/radar/prize velocity charts.
2. **Deck Builder** — Autocomplete across all 1,202 Pokémon & 29 ACE SPECs, targeted counter-deck synthesis (meta or custom pasted list), and 16 rogue archetypes with 1-click *Test in Gauntlet*.
3. **Anti-Meta EV** — **Dec 2026 LAIC/Vegas** + Worlds Day 1 / Day 2 presets, 2nd-Order Counter-Meta Shift toggle, and horizontal candidate EV comparison.
4. **Strategy Guide** — Matchup-specific prize roadmaps, weakness badges, Stadium/Ability alerts (`Battle Cage`, `Team Rocket's Watchtower`, `Psyduck Damp`, `Budew` lock), and Dos & Don'ts.
5. **AI Coach, Practice Arena & Replay/ISMCTS Audit** — Play live turn-by-turn matches against Casual/Competitor/Master AI with instant blunder grading, analyze any Live PTCGL board state, run the 1-click **Optimality Audit**, or scrub through annotated AI-vs-AI replays inspecting exact SO-ISMCTS visit shares, Q-scores, and tree depth.

---

## 🚀 Quickstart

### Launch the Web Analytics & AI Coach Dashboard (Recommended)
```bash
python run_app.py
```
Opens automatically at `http://localhost:8080`.

### Verify AI Play Optimality (5-Layer Audit & Tactical Puzzles)
```bash
python verify_ai_optimality.py --full
```

### Sync Latest Official Standard Cards (TCGdex API)
```bash
python sync_standard_cards.py
```

### Run the Complete Automated Test Suite (73 Tests)
```bash
python -m unittest test_game_engine.py test_deck_builder.py test_suite_vulpix.py test_server.py -v
```

### Launch the Native Desktop Tkinter GUI
```bash
python gui_app.py
```

---

## 📁 Repository Structure

```
.
├── sync_standard_cards.py # Live TCGdex GraphQL sync for all Standard-legal (H/I/J) cards & prints
├── cards.json             # 1,467 unique Dec 2026 Standard cards (H/I/J + Basic Energy) + 25 legacy test cards
├── standard_prints.json   # 5,252 SET+NUMBER lookup keys across all 20 H/I/J Standard sets
├── Game Engine.py         # Core TCG Rules Engine, 15 Dec 2026 Meta Archetypes, Greedy AI & Multi-Det ISMCTS
├── deck_builder.py        # DeckValidator (with rotation check), Scratch Builder, PTCGL Parser & 2nd-Order Optimizer
├── meta_gauntlet.py       # Equal-AI Meta Gauntlet testing engine with true mulligan telemetry
├── ai_opponents.py        # Casual, Competitor, and Championship Master AI personas
├── ai_coach.py            # SO-ISMCTS AI Coach, Blunder Detector & Live PTCGL Board Adapter
├── verify_ai_optimality.py# 5-Layer AI Audit (Leak Check, Zero-Sum, 10 Tactical Puzzles, Ladder, Replay)
├── strategy_planner.py    # Data-driven Matchup Guide, Weakness Math & Prize-Map Planner
├── server.py              # Zero-dependency ThreadingHTTPServer JSON REST API + Replay/Audit Endpoints
├── run_app.py             # One-click Web Dashboard launcher
├── gui_app.py             # Native Tkinter Desktop GUI
├── web/                   # 5-tab Tailwind + Chart.js + Lucide Web Dashboard (index.html, app.js, styles.css)
└── test_*.py              # 73 automated unit, mechanics, Standard catalog, SO-ISMCTS, and REST API tests
```

---

## 📜 License
MIT License.
