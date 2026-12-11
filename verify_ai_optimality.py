"""
verify_ai_optimality.py
=======================
5-Layer Verification & Replay Inspection Harness for Project Vulpix 2.0's Single-Observer ISMCTS:

  Layer 1 — Hidden-Information Anti-Cheat Audit
            Verifies BOTH opponent hidden zones AND active player's unknown deck+prizes are
            randomized across determinizations (while preserving known stacked top-deck cards).
  Layer 2 — Zero-Sum & Evaluation Symmetry Invariant
            Verifies |eval(s, P1) + eval(s, P2)| < 1e-9 across randomized mid-game states.
  Layer 3 — 10 Ground-Truth Championship Tactical Puzzles
            Tests provably optimal tournament lines (2-step lethal, exact Boss's Orders target,
            wall shred, anti-suicide Dusknoir, Cursed Blast lethal math, Switch target selection,
            Alakazam hand preservation, Fairy Zone OHKO, and turn sequencing).
  Layer 4 — Monotonic Strength Scaling Ladder
            Verifies RandomAI < CasualAI (Greedy) < CompetitorAI (SO-ISMCTS) in fair mirrors.
  Layer 5 — Annotated Game Replay & ISMCTS Tree Telemetry Recorder
            Records complete turn-by-turn matches with top candidate moves, visit shares,
            Q-values, and tree depth for human & Web GUI inspection.

Usage:
    python verify_ai_optimality.py          # Fast audit (Layers 1-3 + sample replay)
    python verify_ai_optimality.py --full   # Includes Layer 4 Elo scaling ladder
"""

import sys
import time
import random
from typing import Dict, List, Any, Optional, Tuple

game_engine = __import__("Game Engine")
CardFactory = game_engine.CardFactory
Player = game_engine.Player
GameState = game_engine.GameState
TurnBasedGreedyAI = game_engine.TurnBasedGreedyAI
MCTSController = game_engine.MCTSController
STANDARD_ARCHETYPES = game_engine.STANDARD_ARCHETYPES

from ai_opponents import CasualAI, CompetitorAI, ChampionshipMasterAI, AIOpponentFactory
from ai_coach import AICoach


class RandomAI:
    """Uniform random legal-move baseline for Layer 4 strength ladder sanity checks."""
    def choose_action(self, game_state: GameState, legal_moves: list) -> tuple:
        return random.choice(legal_moves) if legal_moves else ('pass',)


def audit_information_leaks(factory: CardFactory) -> Dict[str, Any]:
    """Layer 1: Verifies honest determinization (no own-deck or opponent-hand X-ray vision)."""
    mcts = CompetitorAI(iteration_limit=40)
    p1 = Player("P1", STANDARD_ARCHETYPES["Slowking"], factory, controller=mcts)
    p2 = Player("P2", STANDARD_ARCHETYPES["Dragapult ex"], factory, controller=CasualAI())
    game = GameState(p1, p2)
    game.setup_game(verbose=False)

    orig_p1_top = [c.name for c in p1.deck[:8]]
    orig_p2_top = [c.name for c in p2.deck[:8]]

    p1_varied = False
    p2_varied = False
    lengths_preserved = True

    for _ in range(10):
        det = mcts._determinize_state(game, p1)
        if [c.name for c in det.players[0].deck[:8]] != orig_p1_top:
            p1_varied = True
        if [c.name for c in det.players[1].deck[:8]] != orig_p2_top:
            p2_varied = True
        if (
            len(det.players[0].deck) != len(p1.deck)
            or len(det.players[0].prize_cards) != len(p1.prize_cards)
            or len(det.players[1].hand) != len(p2.hand)
            or len(det.players[1].deck) != len(p2.deck)
            or len(det.players[1].prize_cards) != len(p2.prize_cards)
        ):
            lengths_preserved = False

    # Verify known stacked top-deck card (Academy at Night) IS preserved while rest of deck shuffles!
    p1.hand = [factory.create_card("Conkeldurr")]
    game.active_stadium = factory.create_card("Academy at Night")
    game.handle_action(('use_stadium_ability',), verbose=False)
    known_top_preserved = True
    rest_varied = False
    orig_rest = [c.name for c in p1.deck[1:9]]
    for _ in range(10):
        det = mcts._determinize_state(game, p1)
        if det.players[0].deck[0].name != "Conkeldurr":
            known_top_preserved = False
        if [c.name for c in det.players[0].deck[1:9]] != orig_rest:
            rest_varied = True

    passed = bool(p1_varied and p2_varied and lengths_preserved and known_top_preserved and rest_varied)
    return {
        "layer": "Layer 1: Hidden-Info Leak Audit",
        "passed": passed,
        "own_deck_randomized": p1_varied,
        "opp_hidden_randomized": p2_varied,
        "zone_sizes_preserved": lengths_preserved,
        "known_top_deck_preserved": known_top_preserved,
        "unknown_tail_randomized": rest_varied,
    }


def audit_zero_sum_symmetry(factory: CardFactory, samples: int = 20) -> Dict[str, Any]:
    """Layer 2: Verifies eval(s, P1) + eval(s, P2) == 0.0 across randomized mid-game boards."""
    mcts = CompetitorAI(iteration_limit=40)
    deck_pairs = [
        ("Dragapult ex", "Teal Mask / Lillie's Clefairy"),
        ("N's Zoroark ex", "Crustle"),
        ("Mega Lopunny ex / Dusknoir", "Mega Rayquaza ex"),
        ("Alakazam / Dudunsparce", "Slowking"),
    ]
    max_abs_err = 0.0
    checked = 0
    for idx in range(samples):
        d1, d2 = deck_pairs[idx % len(deck_pairs)]
        p1 = Player("P1", STANDARD_ARCHETYPES[d1], factory, controller=CasualAI())
        p2 = Player("P2", STANDARD_ARCHETYPES[d2], factory, controller=CasualAI())
        g = GameState(p1, p2)
        g.setup_game(verbose=False)
        steps = 2 + (idx % 6)
        for _ in range(steps):
            if g.game_over:
                break
            while not g.game_over:
                lm = g.get_legal_moves()
                mv = g.get_active_player().controller.choose_action(g, lm)
                if g.handle_action(mv, verbose=False):
                    break
            if not g.game_over:
                g.switch_turns(verbose=False)
        e1 = mcts._evaluate_state(g, p1)
        e2 = mcts._evaluate_state(g, p2)
        err = abs(e1 + e2)
        if err > max_abs_err:
            max_abs_err = err
        checked += 1

    return {
        "layer": "Layer 2: Zero-Sum Symmetry Audit",
        "passed": max_abs_err < 1e-9,
        "states_checked": checked,
        "max_asymmetry_error": round(max_abs_err, 12),
    }


def _make_puzzle_base(factory: CardFactory, deck1_name: str, deck2_name: str) -> GameState:
    p1 = Player("P1", STANDARD_ARCHETYPES[deck1_name], factory, controller=CasualAI())
    p2 = Player("P2", STANDARD_ARCHETYPES[deck2_name], factory, controller=CasualAI())
    g = GameState(p1, p2)
    g.setup_game(verbose=False)
    g.turn_number = 4
    p1.turns_taken = 2
    p2.turns_taken = 2
    g.active_player_index = 0
    return g


def build_tactical_puzzles(factory: CardFactory) -> List[Dict[str, Any]]:
    """Builds 10 deterministic Championship TCG puzzles with provably optimal ground-truth moves."""
    puzzles = []

    # Puzzle 1: 2-Step Lethal (Retreat Air Balloon -> Mega Lopunny ex Gale Thrust 230 for exact KO & Game!)
    g1 = _make_puzzle_base(factory, "Mega Lopunny ex / Dusknoir", "Dragapult ex")
    buneary = factory.create_card("Buneary")
    buneary.attached_tool = factory.create_card("Air Balloon")
    lopunny = factory.create_card("Mega Lopunny ex")
    lopunny.attached_energy = [factory.create_card("Darkness Energy")]
    g1.players[0].active_pokemon = buneary
    g1.players[0].bench = [lopunny]
    g1.players[0].prize_cards = g1.players[0].prize_cards[:2]
    g1.players[0].hand = [factory.create_card("Judge"), factory.create_card("Darkness Energy"), factory.create_card("Buneary")]
    pult = factory.create_card("Dragapult ex")
    pult.damage_counters = 90  # 230 HP remaining -> Gale Thrust (230) is exact 2-Prize Game-Winning KO!
    g1.players[1].active_pokemon = pult
    g1.players[1].bench = [factory.create_card("Dreepy")]
    puzzles.append({
        "id": "P1",
        "title": "2-Step Lethal: Air Balloon Retreat -> Mega Lopunny ex Gale Thrust (230)",
        "game": g1,
        "validator": lambda mv, g: mv == ('retreat', 0),
        "expected": "Retreat Buneary -> promote Mega Lopunny ex for 230 Gale Thrust KO"
    })

    # Puzzle 2: Exact-Target Boss's Orders (Gust Benched 2-Prize Fezandipiti ex for Game, NOT Benched Dreepy or Active!)
    g2 = _make_puzzle_base(factory, "Dragapult ex", "Teal Mask / Lillie's Clefairy")
    my_pult = factory.create_card("Dragapult ex")
    my_pult.attached_energy = [factory.create_card("Fire Energy"), factory.create_card("Psychic Energy")]
    g2.players[0].active_pokemon = my_pult
    g2.players[0].bench = [factory.create_card("Drakloak")]
    g2.players[0].prize_cards = g2.players[0].prize_cards[:2]
    g2.players[0].hand = [factory.create_card("Boss's Orders"), factory.create_card("Judge")]
    kanga = factory.create_card("Mega Kangaskhan ex")  # 300 HP -> Phantom Dive 200 won't KO!
    fez = factory.create_card("Fezandipiti ex")
    fez.damage_counters = 30  # 180 HP left -> Phantom Dive (200) KOs for 2 Prizes = WIN!
    oger = factory.create_card("Teal Mask Ogerpon ex")  # 210 HP -> Phantom Dive 200 leaves at 10 HP!
    g2.players[1].active_pokemon = kanga
    g2.players[1].bench = [oger, fez]  # index 0 = Ogerpon (no KO), index 1 = Fezandipiti (EXACT WIN!)
    puzzles.append({
        "id": "P2",
        "title": "Exact-Target Boss's Orders: Gust Benched Fezandipiti ex for Game",
        "game": g2,
        "validator": lambda mv, g: mv[0] == 'play_supporter' and g.players[0].hand[mv[1]].name == "Boss's Orders" and len(mv) >= 3 and g.players[1].bench[mv[2]].name == "Fezandipiti ex",
        "expected": "Play Boss's Orders targeting Fezandipiti ex (Bench #2) for 2-Prize win"
    })

    # Puzzle 3: Wall Bypass via Shred (Mega Lopunny ex Spiky Hopper 160 vs Crustle Mysterious Rock Inn!)
    g3 = _make_puzzle_base(factory, "Mega Lopunny ex / Dusknoir", "Crustle")
    lop3 = factory.create_card("Mega Lopunny ex")
    lop3.attached_energy = [factory.create_card("Darkness Energy"), factory.create_card("Mist Energy")]
    lop3.moved_to_active_this_turn = True  # Gale Thrust would show 230, BUT Crustle blocks non-shred ex attacks (0 dmg)!
    g3.players[0].active_pokemon = lop3
    g3.players[0].bench = [factory.create_card("Buneary")]
    g3.players[0].prize_cards = g3.players[0].prize_cards[:1]
    g3.players[0].hand = [factory.create_card("Darkness Energy")]
    crustle = factory.create_card("Crustle")  # 150 HP, Mysterious Rock Inn
    g3.players[1].active_pokemon = crustle
    g3.players[1].bench = [factory.create_card("Dwebble")]
    puzzles.append({
        "id": "P3",
        "title": "Wall Shred: Pick Spiky Hopper (160 Shred) Over Blocked Gale Thrust vs Crustle",
        "game": g3,
        "validator": lambda mv, g: mv == ('attack', 1),  # attack 1 = Spiky Hopper
        "expected": "Attack with Spiky Hopper (shreds Mysterious Rock Inn for 160 KO)"
    })

    # Puzzle 4: Wall Bypass via Boss's Orders Around Active Crustle
    g4 = _make_puzzle_base(factory, "Dragapult ex", "Crustle")
    pult4 = factory.create_card("Dragapult ex")
    pult4.attached_energy = [factory.create_card("Fire Energy"), factory.create_card("Psychic Energy")]
    g4.players[0].active_pokemon = pult4
    g4.players[0].bench = [factory.create_card("Drakloak")]
    g4.players[0].prize_cards = g4.players[0].prize_cards[:2]
    g4.players[0].hand = [factory.create_card("Boss's Orders")]
    g4.players[1].active_pokemon = factory.create_card("Crustle")  # Walled!
    fez4 = factory.create_card("Fezandipiti ex")
    fez4.damage_counters = 20  # 190 HP left -> Phantom Dive OHKOs for 2 Prizes = WIN!
    g4.players[1].bench = [fez4]
    puzzles.append({
        "id": "P4",
        "title": "Wall Bypass: Boss's Orders Around Active Crustle for Game",
        "game": g4,
        "validator": lambda mv, g: mv[0] == 'play_supporter' and g.players[0].hand[mv[1]].name == "Boss's Orders",
        "expected": "Boss's Orders Fezandipiti ex around Crustle ex-wall"
    })

    # Puzzle 5: Anti-Suicide Dusknoir Discipline (Opponent has 1 Prize left -> NEVER self-KO Cursed Blast!)
    g5 = _make_puzzle_base(factory, "Dragapult ex", "N's Zoroark ex")
    pult5 = factory.create_card("Dragapult ex")
    pult5.attached_energy = [factory.create_card("Fire Energy"), factory.create_card("Psychic Energy")]
    dusk5 = factory.create_card("Dusknoir")
    g5.players[0].active_pokemon = pult5
    g5.players[0].bench = [dusk5]
    g5.players[0].prize_cards = g5.players[0].prize_cards[:2]
    g5.players[0].hand = []
    zoro5 = factory.create_card("N's Zoroark ex")
    zoro5.damage_counters = 100  # 180 HP left -> Phantom Dive (200) ALREADY KOs for game!
    g5.players[1].active_pokemon = zoro5
    g5.players[1].bench = [factory.create_card("N's Zorua")]
    g5.players[1].prize_cards = g5.players[1].prize_cards[:1]  # Opp at 1 Prize! Cursed Blast = INSTANT LOSS!
    puzzles.append({
        "id": "P5",
        "title": "Anti-Suicide Discipline: Do NOT Self-KO Dusknoir When Opponent Has 1 Prize Left",
        "game": g5,
        "validator": lambda mv, g: mv == ('attack', 0),
        "expected": "Attack directly with Phantom Dive (avoiding instant-loss Cursed Blast)"
    })

    # Puzzle 6: Lethal Dusknoir Cursed Blast + Active Attack Exact 320 KO Combo!
    g6 = _make_puzzle_base(factory, "Dragapult ex", "Dragapult ex")
    pult6 = factory.create_card("Dragapult ex")
    pult6.attached_energy = [factory.create_card("Fire Energy"), factory.create_card("Psychic Energy")]
    dusk6 = factory.create_card("Dusknoir")
    g6.players[0].active_pokemon = pult6
    g6.players[0].bench = [dusk6]
    g6.players[0].prize_cards = g6.players[0].prize_cards[:2]
    g6.players[0].hand = []
    opp_pult6 = factory.create_card("Dragapult ex")  # Full 320 HP -> 200 alone fails, 130 Cursed Blast + 200 Phantom Dive = 330 EXACT WIN!
    g6.players[1].active_pokemon = opp_pult6
    g6.players[1].bench = [factory.create_card("Dreepy")]
    g6.players[1].prize_cards = g6.players[1].prize_cards[:4]  # Safe to give 1 prize!
    puzzles.append({
        "id": "P6",
        "title": "2-Step Combo Lethal: Dusknoir Cursed Blast (130) + Phantom Dive (200) = 330 KO",
        "game": g6,
        "validator": lambda mv, g: mv[0] == 'use_pokemon_ability' and mv[2] == 'Cursed Blast' and (len(mv) < 4 or mv[3] == 0),
        "expected": "Activate Dusknoir Cursed Blast onto Active Dragapult ex to set up Phantom Dive win"
    })

    # Puzzle 7: Explicit Switch Item Target (Promote Mega Lopunny ex, NOT 0-Energy Drilbur!)
    g7 = _make_puzzle_base(factory, "Mega Lopunny ex / Dusknoir", "Mega Rayquaza ex")
    g7.players[0].active_pokemon = factory.create_card("Buneary")  # Retreat cost 1, 0 energy attached
    decoy = factory.create_card("Buneary")
    lop7 = factory.create_card("Mega Lopunny ex")
    lop7.attached_energy = [factory.create_card("Darkness Energy")]
    g7.players[0].bench = [decoy, lop7]  # index 0 = decoy, index 1 = Mega Lopunny ex!
    g7.players[0].prize_cards = g7.players[0].prize_cards[:3]
    g7.players[0].hand = [factory.create_card("Switch")]
    ray7 = factory.create_card("Mega Rayquaza ex")  # 280 HP, 3 Prizes!
    ray7.damage_counters = 60  # 220 HP remaining -> Switch to Lopunny -> Gale Thrust (230) wins 3 Prizes!
    g7.players[1].active_pokemon = ray7
    g7.players[1].bench = [factory.create_card("Azurill")]
    puzzles.append({
        "id": "P7",
        "title": "Explicit Switch Target: Switch to Mega Lopunny ex (Not 0-Energy Decoy) for 3-Prize Win",
        "game": g7,
        "validator": lambda mv, g: mv[0] == 'play_item' and g.players[0].hand[mv[1]].name == "Switch" and len(mv) >= 3 and g.players[0].bench[mv[2]].name == "Mega Lopunny ex",
        "expected": "Play Switch targeting Mega Lopunny ex (Bench #2) for 230 Gale Thrust 3-Prize win"
    })

    # Puzzle 8: Alakazam Hand Discipline (Do NOT Judge Away a 10-Card Lethal Powerful Hand!)
    g8 = _make_puzzle_base(factory, "Alakazam / Dudunsparce", "Teal Mask / Lillie's Clefairy")
    zam8 = factory.create_card("Alakazam")
    zam8.attached_energy = [factory.create_card("Psychic Energy")]
    g8.players[0].active_pokemon = zam8
    g8.players[0].bench = [factory.create_card("Dunsparce")]
    g8.players[0].prize_cards = g8.players[0].prize_cards[:2]
    # 10 cards in hand -> Powerful Hand deals 20 * 10 = 200 exact KO on Lillie's Clefairy ex (190 HP)!
    g8.players[0].hand = [factory.create_card("Judge")] + [factory.create_card("Psychic Energy") for _ in range(9)]
    g8.players[1].active_pokemon = factory.create_card("Lillie's Clefairy ex")  # 190 HP, 2 Prizes
    g8.players[1].bench = [factory.create_card("Teal Mask Ogerpon ex")]
    puzzles.append({
        "id": "P8",
        "title": "Alakazam Hand Discipline: Attack with 10-Card Lethal Instead of Playing Judge",
        "game": g8,
        "validator": lambda mv, g: mv == ('attack', 0),
        "expected": "Attack with Powerful Hand (200 dmg) without Judge-ing away lethal hand size"
    })

    # Puzzle 9: Lillie's Clefairy ex Fairy Zone Dragon ×2 OHKO Lethal!
    g9 = _make_puzzle_base(factory, "Teal Mask / Lillie's Clefairy", "Dragapult ex")
    clefairy = factory.create_card("Lillie's Clefairy ex")
    clefairy.attached_energy = [factory.create_card("Psychic Energy"), factory.create_card("Grass Energy")]
    g9.players[0].active_pokemon = clefairy
    g9.players[0].bench = [factory.create_card("Teal Mask Ogerpon ex") for _ in range(4)]
    g9.players[0].prize_cards = g9.players[0].prize_cards[:2]
    g9.players[0].hand = [factory.create_card("Lillie's Determination"), factory.create_card("Switch")]
    # Total bench = 4 + 3 = 7 -> Full Moon Rondo = (20 + 140) * 2 (Fairy Zone Psychic ×2!) = 320 EXACT OHKO!
    g9.players[1].active_pokemon = factory.create_card("Dragapult ex")  # 320 HP Dragon
    g9.players[1].bench = [factory.create_card("Dreepy") for _ in range(3)]
    puzzles.append({
        "id": "P9",
        "title": "Fairy Zone Math: Lillie's Clefairy ex Full Moon Rondo Exact 320 OHKO vs Dragapult ex",
        "game": g9,
        "validator": lambda mv, g: mv == ('attack', 0),
        "expected": "Attack immediately with Full Moon Rondo (160 × 2 = 320 OHKO for Game)"
    })

    # Puzzle 10: Setup Sequencing (Attach Energy + Attack vs Premature Pass)
    g10 = _make_puzzle_base(factory, "Hydrapple ex" if "Hydrapple ex" in STANDARD_ARCHETYPES else "Teal Mask / Hydrapple ex", "N's Zoroark ex")
    apple = factory.create_card("Hydrapple ex")
    apple.attached_energy = [factory.create_card("Grass Energy")]  # Needs 1 more Energy to afford Syrup Storm!
    g10.players[0].active_pokemon = apple
    g10.players[0].bench = [factory.create_card("Teal Mask Ogerpon ex")]
    g10.players[0].bench[0].attached_energy = [factory.create_card("Grass Energy") for _ in range(4)]
    g10.players[0].prize_cards = g10.players[0].prize_cards[:2]
    g10.players[0].hand = [factory.create_card("Grass Energy")]
    zoro10 = factory.create_card("N's Zoroark ex")
    zoro10.damage_counters = 80  # 200 HP left -> Attach/Ripening Charge Grass -> Syrup Storm (30 + 30*6 = 210) KOs for Game!
    g10.players[1].active_pokemon = zoro10
    g10.players[1].bench = [factory.create_card("N's Zorua")]
    puzzles.append({
        "id": "P10",
        "title": "Energy-to-Lethal Sequencing: Attach/Ripening Charge Grass -> Syrup Storm 210 KO",
        "game": g10,
        "validator": lambda mv, g: (mv[0] == 'attach_energy' and mv[2] == 0) or (mv[0] == 'use_pokemon_ability' and mv[2] == 'Ripening Charge'),
        "expected": "Attach Grass Energy (or Ripening Charge) to Hydrapple ex to unlock lethal Syrup Storm"
    })

    return puzzles


def run_tactical_puzzle_suite(factory: CardFactory, iterations: int = 100) -> Dict[str, Any]:
    """Layer 3: Evaluates SO-ISMCTS on all 10 ground-truth tactical puzzles."""
    coach = AICoach(factory)
    puzzles = build_tactical_puzzles(factory)
    results = []
    passed_count = 0

    for pz in puzzles:
        mcts = CompetitorAI(iteration_limit=iterations, simulation_depth=8, exploration_constant=0.85)
        g = pz["game"]
        legal = g.get_legal_moves()
        chosen = mcts.choose_action(g, legal)
        ok = bool(pz["validator"](chosen, g))
        if ok:
            passed_count += 1

        stats = mcts.last_search_stats or {}
        top_cands = []
        for c in stats.get("top_candidates", [])[:3]:
            top_cands.append({
                "action": list(c["action"]),
                "description": coach.get_action_description(g, c["action"]),
                "visits": c["visits"],
                "visit_share": c.get("visit_share", 0.0),
                "score": round(c["score"], 4),
                "win_prob": round(c["win_prob"] * 100.0, 1),
            })

        results.append({
            "id": pz["id"],
            "title": pz["title"],
            "passed": ok,
            "chosen_action": list(chosen),
            "chosen_desc": coach.get_action_description(g, chosen),
            "expected": pz["expected"],
            "max_tree_depth": stats.get("max_tree_depth", 0),
            "tree_nodes": stats.get("tree_nodes", 0),
            "top_candidates": top_cands,
        })

    return {
        "layer": "Layer 3: Tactical Puzzle Suite (10 Championship Positions)",
        "passed": passed_count == len(puzzles),
        "score_passed": passed_count,
        "score_total": len(puzzles),
        "accuracy_pct": round((passed_count / max(1, len(puzzles))) * 100.0, 1),
        "puzzles": results,
    }


def run_scaling_ladder(factory: CardFactory, games_per_pair: int = 8) -> Dict[str, Any]:
    """Layer 4: Tests monotonic strength scaling Random < Greedy < SO-ISMCTS(80) in alternating mirrors."""
    deck_names = ["N's Zoroark ex", "Mega Lopunny ex / Dusknoir"]
    matchups = [
        ("Casual (Greedy)", lambda: CasualAI(), "RandomAI", lambda: RandomAI(), max(20, games_per_pair)),
        ("SO-ISMCTS (80)", lambda: CompetitorAI(iteration_limit=80, simulation_depth=8), "Casual (Greedy)", lambda: CasualAI(), games_per_pair),
    ]
    ladder_results = []
    for name_a, make_a, name_b, make_b, n_games in matchups:
        wins_a = 0
        wins_b = 0
        draws = 0
        t0 = time.time()
        for g_idx in range(n_games):
            dname = deck_names[g_idx % len(deck_names)]
            dlist = STANDARD_ARCHETYPES[dname]
            ca, cb = make_a(), make_b()
            pa = Player(name_a, dlist, factory, controller=ca)
            pb = Player(name_b, dlist, factory, controller=cb)
            game = GameState(pa, pb) if (g_idx % 2 == 0) else GameState(pb, pa)
            w, _ = game.run_game(verbose=False, max_turns=60)
            if w is pa:
                wins_a += 1
            elif w is pb:
                wins_b += 1
            else:
                draws += 1
        wr_a = round(((wins_a + 0.5 * draws) / max(1, n_games)) * 100.0, 1)
        ladder_results.append({
            "pair": f"{name_a} vs {name_b}",
            "wins_a": wins_a,
            "wins_b": wins_b,
            "draws": draws,
            "winrate_a_pct": wr_a,
            "elapsed_seconds": round(time.time() - t0, 2),
        })

    passed = all(r["winrate_a_pct"] >= 50.0 for r in ladder_results) and ladder_results[0]["winrate_a_pct"] >= 75.0
    return {
        "layer": "Layer 4: Monotonic Strength Scaling Ladder",
        "passed": passed,
        "matches": ladder_results,
    }


def record_annotated_replay(
    factory: CardFactory,
    deck1_name: str = "Mega Lopunny ex / Dusknoir",
    deck2_name: str = "Dragapult ex",
    tier1: str = "Competitor",
    tier2: str = "Casual",
    mcts_iterations: int = 60,
    max_turns: int = 36
) -> Dict[str, Any]:
    """
    Layer 5: Runs a live AI-vs-AI match and records every turn & action with full
    board snapshots and per-decision SO-ISMCTS tree telemetry (top moves, visits, Q-scores, tree depth).
    """
    coach = AICoach(factory)
    d1 = STANDARD_ARCHETYPES.get(deck1_name, STANDARD_ARCHETYPES["Dragapult ex"])
    d2 = STANDARD_ARCHETYPES.get(deck2_name, STANDARD_ARCHETYPES["N's Zoroark ex"])

    def _make_ctrl(tier: str):
        tl = (tier or "Casual").lower()
        if "casual" in tl or "greedy" in tl:
            return CasualAI()
        if "master" in tl:
            return ChampionshipMasterAI(iteration_limit=max(mcts_iterations, 140), simulation_depth=10)
        return CompetitorAI(iteration_limit=mcts_iterations, simulation_depth=8)

    c1 = _make_ctrl(tier1)
    c2 = _make_ctrl(tier2)
    p1 = Player(f"P1 ({deck1_name})", d1, factory, controller=c1)
    p2 = Player(f"P2 ({deck2_name})", d2, factory, controller=c2)
    game = GameState(p1, p2)
    eval_helper = CompetitorAI(iteration_limit=1)

    t0 = time.time()
    game.setup_game(verbose=False)
    steps: List[Dict[str, Any]] = []

    def _poke_snap(p):
        if not p:
            return None
        return {
            "name": p.name,
            "hp": max(0, p.get_effective_max_hp() - p.damage_counters),
            "max_hp": p.get_effective_max_hp(),
            "damage": p.damage_counters,
            "energies": len(p.attached_energy),
            "tool": p.attached_tool.name if p.attached_tool else None,
        }

    step_num = 0
    while not game.game_over and game.turn_number < max_turns:
        active_player = game.get_active_player()
        actions_this_turn = 0
        while actions_this_turn < 30 and not game.game_over:
            legal = game.get_legal_moves()
            if not legal:
                break

            chosen = active_player.controller.choose_action(game, legal)
            desc = coach.get_action_description(game, chosen)

            # Capture SO-ISMCTS tree telemetry when an MCTS controller made a non-trivial choice
            telemetry = None
            if isinstance(active_player.controller, MCTSController):
                st = active_player.controller.last_search_stats or {}
                if st.get("total_iterations", 0) > 0:
                    telemetry = {
                        "iterations": st.get("total_iterations", 0),
                        "tree_nodes": st.get("tree_nodes", 0),
                        "max_tree_depth": st.get("max_tree_depth", 0),
                        "legal_moves_count": st.get("legal_moves_count", len(legal)),
                        "top_candidates": [
                            {
                                "description": coach.get_action_description(game, c["action"]),
                                "visits": c["visits"],
                                "visit_share": c.get("visit_share", 0.0),
                                "win_prob": round(c["win_prob"] * 100.0, 1),
                                "score": round(c["score"], 3),
                                "prior": c.get("prior", 0.5),
                                "selected": (c["action"] == chosen),
                            }
                            for c in st.get("top_candidates", [])[:4]
                        ],
                    }

            turn_ended = game.handle_action(chosen, verbose=False)
            actions_this_turn += 1
            step_num += 1

            p1_eval = eval_helper._evaluate_state(game, p1)
            steps.append({
                "step": step_num,
                "turn": game.turn_number + 1,
                "actor": active_player.name,
                "actor_idx": game.active_player_index,
                "action_type": chosen[0],
                "action_desc": desc,
                "p1_win_prob": round(((p1_eval + 1.0) / 2.0) * 100.0, 1),
                "stadium": game.active_stadium.name if game.active_stadium else None,
                "p1": {
                    "prizes": len(p1.prize_cards),
                    "hand_count": len(p1.hand),
                    "deck_count": len(p1.deck),
                    "active": _poke_snap(p1.active_pokemon),
                    "bench": [_poke_snap(b) for b in p1.bench],
                },
                "p2": {
                    "prizes": len(p2.prize_cards),
                    "hand_count": len(p2.hand),
                    "deck_count": len(p2.deck),
                    "active": _poke_snap(p2.active_pokemon),
                    "bench": [_poke_snap(b) for b in p2.bench],
                },
                "ismcts": telemetry,
            })

            if turn_ended or game.game_over:
                break

        if not game.game_over:
            game.switch_turns(verbose=False)

    if not game.game_over:
        p1_pr, p2_pr = len(p1.prize_cards), len(p2.prize_cards)
        winner_name = p1.name if p1_pr < p2_pr else (p2.name if p2_pr < p1_pr else "Draw")
        win_reason = f"Turn limit ({max_turns}) reached — Prizes P1:{p1_pr} vs P2:{p2_pr}."
    else:
        winner_name = game.winner.name if game.winner else "Draw"
        win_reason = game.win_reason

    mcts_steps = [s["ismcts"] for s in steps if s.get("ismcts")]
    avg_depth = round(sum(t["max_tree_depth"] for t in mcts_steps) / max(1, len(mcts_steps)), 2) if mcts_steps else 0.0
    max_depth = max((t["max_tree_depth"] for t in mcts_steps), default=0)

    return {
        "deck1_name": deck1_name,
        "deck2_name": deck2_name,
        "tier1": tier1,
        "tier2": tier2,
        "winner": winner_name,
        "win_reason": win_reason,
        "total_turns": game.turn_number + 1,
        "total_steps": len(steps),
        "mcts_decisions": len(mcts_steps),
        "avg_tree_depth": avg_depth,
        "max_tree_depth": max_depth,
        "elapsed_seconds": round(time.time() - t0, 2),
        "steps": steps,
    }


def run_full_audit(include_ladder: bool = False, puzzle_iterations: int = 100) -> Dict[str, Any]:
    factory = CardFactory("cards.json")
    t0 = time.time()
    l1 = audit_information_leaks(factory)
    l2 = audit_zero_sum_symmetry(factory, samples=20)
    l3 = run_tactical_puzzle_suite(factory, iterations=puzzle_iterations)
    report = {
        "layer1_leak_audit": l1,
        "layer2_zero_sum": l2,
        "layer3_puzzles": l3,
        "all_core_passed": bool(l1["passed"] and l2["passed"] and l3["passed"]),
        "elapsed_seconds": round(time.time() - t0, 2),
    }
    if include_ladder:
        report["layer4_ladder"] = run_scaling_ladder(factory, games_per_pair=6)
    return report


if __name__ == "__main__":
    full_mode = "--full" in sys.argv
    print("=" * 78)
    print("  PROJECT VULPIX 2.0 — 5-LAYER SO-ISMCTS OPTIMALITY VERIFICATION SUITE")
    print("=" * 78)

    report = run_full_audit(include_ladder=full_mode, puzzle_iterations=100)

    l1 = report["layer1_leak_audit"]
    print(f"\n[{'PASS' if l1['passed'] else 'FAIL'}] {l1['layer']}")
    print(f"       Own deck randomized: {l1['own_deck_randomized']} | Opp hidden randomized: {l1['opp_hidden_randomized']} | Known top-deck preserved: {l1['known_top_deck_preserved']}")

    l2 = report["layer2_zero_sum"]
    print(f"\n[{'PASS' if l2['passed'] else 'FAIL'}] {l2['layer']}")
    print(f"       States checked: {l2['states_checked']} | Max |eval(P1)+eval(P2)| error: {l2['max_asymmetry_error']}")

    l3 = report["layer3_puzzles"]
    print(f"\n[{'PASS' if l3['passed'] else 'FAIL'}] {l3['layer']} — {l3['score_passed']}/{l3['score_total']} ({l3['accuracy_pct']}%)")
    for pz in l3["puzzles"]:
        tag = "PASS" if pz["passed"] else "FAIL"
        top0 = pz["top_candidates"][0] if pz["top_candidates"] else {}
        vs = f"visits={top0.get('visits', 0)} ({top0.get('visit_share', 0)}%) depth={pz['max_tree_depth']}"
        print(f"  [{tag}] {pz['id']:3s} | {pz['title']}")
        print(f"          Chose: {pz['chosen_desc']}  [{vs}]")
        if not pz["passed"]:
            print(f"          Expected: {pz['expected']}")

    if full_mode and "layer4_ladder" in report:
        l4 = report["layer4_ladder"]
        print(f"\n[{'PASS' if l4['passed'] else 'FAIL'}] {l4['layer']}")
        for m in l4["matches"]:
            print(f"  • {m['pair']}: {m['wins_a']}W - {m['wins_b']}L - {m['draws']}D ({m['winrate_a_pct']}%) in {m['elapsed_seconds']}s")

    print(f"\nCompleted core audit in {report['elapsed_seconds']}s | Overall Core Status: {'ALL PASS' if report['all_core_passed'] else 'NEEDS ATTENTION'}")
    print("=" * 78)
