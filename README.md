# Project Vulpix 2.0 — Championship Pokémon TCG Simulator, Deck Builder & AI Coach Suite

A complete, zero-dependency Python Pokémon TCG Standard Format simulator, Multi-Determinization ISMCTS AI engine, 2nd-Order Anti-Meta Tournament Optimizer, Interactive AI Coach, and 5-tab Web Analytics Dashboard built around the **2026 World Championship** metagame.

---

## 🌟 Core Capabilities

### 1. Authentic Standard Format Rules Engine (`Game Engine.py` + `cards.json`)
- **130 Unique Validated Cards** covering Scarlet & Violet through Mega Evolution / Journey Together / Destined Rivals / Pitch Black.
- **Official Rulebook Compliance**: 7-card opening hand & separate 6-card Prizes, Mulligan tracking, P1 Turn-1 restrictions, strict Stage-2 `Rare Candy` evolution validation, Weakness ($\times 2$), Resistance ($-30$), Special Conditions + Pokémon Checkup, `Area Zero Underdepths` 8-bench expansion & bench-shrink rule, and 1-per-deck ACE SPEC legality.
- **Complete 2026 Worlds Mechanics**:
  - *Lillie's Clefairy ex* (`Fairy Zone` Dragon $\rightarrow$ Psychic $\times 2$ Weakness + `Full Moon Rondo` bench scaling) & *Lillie's Pearl* ($-1$ Prize).
  - *Crustle* (`Mysterious Rock Inn` Pokémon ex immunity + `Superb Scissors` shred).
  - *N's Zoroark ex* (`Trade` + `Night Joker` copying *N's Darmanitan* / *N's Reshiram*).
  - *Alakazam* (`Psychic Draw` + `Powerful Hand` $20\times$ hand size damage counters) & *Dudunsparce* (`Run Away Draw`).
  - *Slowking* (`Seek Inspiration` + `Academy at Night` stacking *Kyurem* `Trifrost`, *Conkeldurr* `Gutsy Swing`, *Regigigas* `Jewel Break`).
  - *Mega Excadrill ex* (340 HP, 3-Prize Mega ex, `Maximum Drilling` 330 dmg) & *Metang* (`Metal Maker`).
  - *Dragapult ex*, *Charizard ex*, *Gardevoir ex*, *Terapagos ex*, *Raging Bolt ex*, *Miraidon ex*, *Gholdengo ex*, *Ceruledge ex*, *Milotic ex* (`Sparkling Scales`), *Cornerstone Mask Ogerpon ex* (`Cornerstone Stance`), *Dipplin* (`Festival Lead` double-attack), *Dusknoir* (`Cursed Blast`), *Froslass* (`Freezing Shroud`), *Latias ex* (`Skyliner`), *Bloodmoon Ursaluna ex* (`Seasoned Skill`), *Sparkling Crystal*, *Luminous Energy*, *Mist Energy*, *Reversal Energy*.

### 2. Multi-Tiered AI & Interactive Coach (`ai_opponents.py`, `ai_coach.py`)
- **Tier 1 — Casual (`TurnBasedGreedyAI`)**: Damage-aware tactical sequencer with wall-retreat logic and smart energy/tool targeting.
- **Tier 2 — Competitor (`CompetitorAI`)**: Multi-Determinization Information-Set MCTS (ISMCTS) with temporal discounting.
- **Tier 3 — Championship Master (`ChampionshipMasterAI`)**: Deep Multi-Determinization ISMCTS (6 belief determinizations, 240+ iterations).
- **AI Coach (`AICoach`)**: Genuine ISMCTS lookahead move ranking, real-time blunder/inaccuracy grading, and Live Pokémon TCG Live board-state analysis.

### 3. Deck Builder, 2nd-Order Anti-Meta Optimizer & Strategy Planner (`deck_builder.py`, `meta_gauntlet.py`, `strategy_planner.py`)
- **Scratch Synthesizer**: Multi-type energy allocation, Stage-2 partner chains, and competitive Trainer ratios.
- **Targeted Counter-Deck Generator**: Hard-counters any of the 14 meta archetypes OR dynamically analyzes any pasted Limitless / PTCGL decklist.
- **Rogue Deck Innovator**: 13 non-repeating rogue archetypes with full companion synergies.
- **2nd-Order Anti-Meta EV Optimizer**: Presets for **2026 Worlds Day 1 & Day 2** plus optional **2nd-Order Counter-Meta Shift** modeling (beat the dominant deck *and* the decks people bring to counter it).
- **Equal-AI Meta Gauntlet**: Unbiased win-rate testing across all 14 tournament archetypes with true mulligan telemetry.
- **Data-Driven Strategy Planner**: Exact 3-3 / 2-2-2 / Single-Prize roadmaps, Weakness $\times 2$ & Fairy Zone alerts, and wall counters.

### 4. 5-Tab Visual Analytics & Coaching Web Suite (`run_app.py`, `server.py`, `web/`)
1. **Meta Gauntlet** — Paste PTCGL/Limitless lists, pick AI Tier, view interactive Chart.js bar/radar/prize velocity charts.
2. **Deck Builder** — Autocomplete scratch builder, targeted counter-deck (meta or custom pasted list), and 13 rogue archetypes with 1-click *Test in Gauntlet*.
3. **Anti-Meta EV** — Worlds Day 1 / Day 2 presets, 2nd-Order Counter-Meta Shift toggle, and horizontal candidate EV comparison.
4. **Strategy Guide** — Matchup-specific prize roadmaps, weakness badges, wall alerts, and Dos & Don'ts.
5. **AI Coach & Practice Arena** — Play live turn-by-turn matches against Casual/Competitor/Master AI with instant blunder grading, OR analyze any Live PTCGL board state.

---

## 🚀 Quickstart

### Launch the Web Analytics & AI Coach Dashboard (Recommended)
```bash
python run_app.py
```
Opens automatically at `http://localhost:8080`.

### Run the Complete Automated Test Suite (67 Tests)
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
├── Game Engine.py       # Core TCG Rules Engine, 14 Archetypes, Greedy AI, Multi-Det ISMCTS & Matrix Runner
├── cards.json           # 130 deduplicated, verified Standard & 2026 Worlds cards
├── deck_builder.py      # DeckValidator, Scratch Builder, PTCGL Parser, Counter/Rogue Engines & 2nd-Order Optimizer
├── meta_gauntlet.py     # Equal-AI Meta Gauntlet testing engine with true mulligan telemetry
├── ai_opponents.py      # Casual, Competitor, and Championship Master AI personas
├── ai_coach.py          # ISMCTS AI Coach, Blunder Detector & Live PTCGL Board Adapter
├── strategy_planner.py  # Data-driven Matchup Guide, Weakness Math & Prize-Map Planner
├── server.py            # Zero-dependency ThreadingHTTPServer JSON REST API + Live Match Session Manager
├── run_app.py           # One-click Web Dashboard launcher
├── gui_app.py           # Native Tkinter Desktop GUI
├── web/                 # 5-tab Tailwind + Chart.js + Lucide Web Dashboard (index.html, app.js, styles.css)
└── test_*.py            # 67 automated unit, mechanics, builder, and REST API tests
```

---

## 📜 License
MIT License.
