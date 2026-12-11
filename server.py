"""
Project Vulpix 2.0 - High-Performance HTTP & JSON REST API Server
Zero external dependencies (uses Python standard library http.server).
Exposes endpoints for:
- GET  /api/archetypes
- GET  /api/cards
- POST /api/parse_deck
- POST /api/build_scratch_deck
- POST /api/target_counter_deck
- POST /api/generate_rogue_deck
- POST /api/run_gauntlet
- POST /api/optimize_anti_meta
- POST /api/generate_gameplan
- POST /api/coach_eval
- POST /api/match/start
- POST /api/match/action
- POST /api/match/coach
Serves static frontend assets from ./web directory.
"""

import os
import json
import uuid
import threading
import urllib.parse
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from typing import Dict, Any, List

game_engine = __import__("Game Engine")
CardFactory = game_engine.CardFactory
Player = game_engine.Player
GameState = game_engine.GameState
PokemonCard = game_engine.PokemonCard
STANDARD_ARCHETYPES = game_engine.STANDARD_ARCHETYPES
LEGACY_ARCHETYPES = getattr(game_engine, "LEGACY_ARCHETYPES", set())

from deck_builder import DeckBuilder, DeckValidator, AntiMetaOptimizer
from meta_gauntlet import MetaGauntlet
from ai_coach import AICoach
from ai_opponents import AIOpponentFactory
from strategy_planner import StrategyPlanner
from verify_ai_optimality import run_full_audit, record_annotated_replay

PORT = 8080
WEB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")

# Shared Engine Instances
FACTORY = CardFactory('cards.json')
BUILDER = DeckBuilder(FACTORY)
GAUNTLET = MetaGauntlet(FACTORY)
COACH = AICoach(FACTORY, coach_iterations=80, coach_depth=8)
PLANNER = StrategyPlanner(FACTORY)
OPTIMIZER = AntiMetaOptimizer(FACTORY)

# Active Interactive Practice Matches {session_id: {"game": GameState, "ai_tier": str, "log": List[str]}}
MATCH_SESSIONS: Dict[str, Dict[str, Any]] = {}
SESSION_LOCK = threading.Lock()


def _serialize_pokemon(p) -> Dict[str, Any]:
    if not p:
        return None
    return {
        "name": p.name,
        "hp": max(0, p.get_effective_max_hp() - p.damage_counters),
        "max_hp": p.get_effective_max_hp(),
        "damage": p.damage_counters,
        "element": p.element.name.capitalize(),
        "stage": p.stage,
        "prize_yield": p.prize_yield,
        "is_rule_box": p.is_rule_box,
        "is_tera": p.is_tera,
        "tool": p.attached_tool.name if p.attached_tool else None,
        "energies": [e.name for e in p.attached_energy],
        "conditions": [k.value for k in p.special_conditions],
        "ability": p.ability["name"] if p.ability else None,
        "attacks": [
            {"name": a["name"], "damage": a.get("damage", 0), "cost": [c.name.capitalize() for c in a["cost"]]}
            for a in p.attacks
        ]
    }


def _serialize_match_state(session_id: str, session: Dict[str, Any], extra: Dict[str, Any] = None) -> Dict[str, Any]:
    game: GameState = session["game"]
    p1 = game.players[0]  # Human
    p2 = game.players[1]  # AI Opponent

    legal_moves_formatted = []
    if not game.game_over and game.active_player_index == 0:
        for idx, mv in enumerate(game.get_legal_moves()):
            legal_moves_formatted.append({
                "index": idx,
                "action": list(mv),
                "type": mv[0],
                "label": COACH.get_action_description(game, mv)
            })

    base_eval = COACH.mcts._evaluate_state(game, p1)
    win_prob = round(((base_eval + 1.0) / 2.0) * 100.0, 1)

    payload = {
        "success": True,
        "session_id": session_id,
        "ai_tier": session["ai_tier"],
        "turn_number": game.turn_number + 1,
        "active_player": game.get_active_player().name,
        "is_human_turn": (game.active_player_index == 0 and not game.game_over),
        "stadium": game.active_stadium.name if game.active_stadium else None,
        "game_over": game.game_over,
        "winner": game.winner.name if game.winner else None,
        "win_reason": game.win_reason,
        "win_probability": win_prob,
        "human": {
            "name": p1.name,
            "prizes_remaining": len(p1.prize_cards),
            "deck_count": len(p1.deck),
            "discard_count": len(p1.discard_pile),
            "hand": [c.name for c in p1.hand],
            "active": _serialize_pokemon(p1.active_pokemon),
            "bench": [_serialize_pokemon(b) for b in p1.bench]
        },
        "opponent": {
            "name": p2.name,
            "prizes_remaining": len(p2.prize_cards),
            "deck_count": len(p2.deck),
            "hand_count": len(p2.hand),
            "discard_count": len(p2.discard_pile),
            "active": _serialize_pokemon(p2.active_pokemon),
            "bench": [_serialize_pokemon(b) for b in p2.bench]
        },
        "legal_moves": legal_moves_formatted,
        "log": session["log"][-25:]
    }
    if extra:
        payload.update(extra)
    return payload


class VulpixAPIHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=WEB_DIR, **kwargs)

    def _send_json_response(self, data: Any, status_code: int = 200):
        response_bytes = json.dumps(data).encode('utf-8')
        self.send_response(status_code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(response_bytes)))
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')
        self.end_headers()
        self.wfile.write(response_bytes)

    def do_OPTIONS(self):
        self.send_response(200)
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')
        self.end_headers()

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        clean_path = parsed.path

        if clean_path == '/api/archetypes':
            summary = {}
            for name, dlist in STANDARD_ARCHETYPES.items():
                is_std_2026 = name not in LEGACY_ARCHETYPES
                summary[name] = {
                    "card_count": len(dlist),
                    "is_standard_2026": is_std_2026,
                    "format_label": "Dec 2026 Standard (H/I/J)" if is_std_2026 else "Legacy (Pre-Rotation G)",
                    "ptcgl_text": BUILDER.export_to_ptcgl(dlist)
                }
            self._send_json_response({
                "status": "success",
                "standard_2026_count": sum(1 for v in summary.values() if v["is_standard_2026"]),
                "archetypes": summary
            })
            return

        if clean_path == '/api/cards':
            qs = urllib.parse.parse_qs(parsed.query)
            q_filter = (qs.get('q', [''])[0] or '').strip().lower()
            std_only = (qs.get('standard_only', ['false'])[0].lower() == 'true')

            cards_pool = FACTORY.cards_data
            if std_only:
                cards_pool = [c for c in cards_pool if c.get("standard_legal", False)]
            if q_filter:
                cards_pool = [c for c in cards_pool if q_filter in c["name"].lower()]

            pokemon = sorted([c["name"] for c in cards_pool if c.get("card_type") == "Pokemon"])
            ace_specs = sorted([c["name"] for c in cards_pool if c.get("is_ace_spec", False)])
            trainers = sorted([c["name"] for c in cards_pool if c.get("card_type") == "Trainer"])
            energies = sorted([c["name"] for c in cards_pool if c.get("card_type") == "Energy"])
            stadiums = sorted([c["name"] for c in cards_pool if c.get("trainer_type") == "Stadium"])
            tools = sorted([c["name"] for c in cards_pool if c.get("trainer_type") == "Tool"])
            std_count = sum(1 for c in FACTORY.cards_data if c.get("standard_legal", False))
            meta_stats = getattr(BUILDER, "standard_meta_stats", {}) or {}

            self._send_json_response({
                "status": "success",
                "format": "December 2026 Standard (Regulation Marks H, I, J)",
                "regulation_marks": ["H", "I", "J"],
                "total_cards": len(FACTORY.cards_data),
                "standard_legal_count": std_count,
                "total_prints": meta_stats.get("total_standard_prints", std_count),
                "sets_count": meta_stats.get("sets_count", 20),
                "pokemon": pokemon,
                "ace_specs": ace_specs,
                "trainers": trainers,
                "energies": energies,
                "stadiums": stadiums,
                "tools": tools
            })
            return

        # Fallback to serving static files from ./web
        if clean_path == '/' or not os.path.exists(os.path.join(WEB_DIR, clean_path.lstrip('/'))):
            self.path = '/index.html'
        super().do_GET()

    def do_POST(self):
        content_length = int(self.headers.get('Content-Length', 0))
        body = self.rfile.read(content_length).decode('utf-8') if content_length > 0 else "{}"
        try:
            payload = json.loads(body)
        except Exception:
            payload = {}

        try:
            if self.path == '/api/parse_deck':
                self.handle_parse_deck(payload)
            elif self.path == '/api/build_scratch_deck':
                self.handle_build_scratch_deck(payload)
            elif self.path == '/api/target_counter_deck':
                self.handle_target_counter_deck(payload)
            elif self.path == '/api/generate_rogue_deck':
                self.handle_generate_rogue_deck(payload)
            elif self.path == '/api/run_gauntlet':
                self.handle_run_gauntlet(payload)
            elif self.path == '/api/optimize_anti_meta':
                self.handle_optimize_anti_meta(payload)
            elif self.path == '/api/generate_gameplan':
                self.handle_generate_gameplan(payload)
            elif self.path == '/api/coach_eval':
                self.handle_coach_eval(payload)
            elif self.path == '/api/match/start':
                self.handle_match_start(payload)
            elif self.path == '/api/match/action':
                self.handle_match_action(payload)
            elif self.path == '/api/match/coach':
                self.handle_match_coach(payload)
            elif self.path == '/api/run_ai_audit':
                self.handle_run_ai_audit(payload)
            elif self.path == '/api/replay_match':
                self.handle_replay_match(payload)
            else:
                self._send_json_response({"error": f"Unknown endpoint: {self.path}"}, 404)
        except Exception as e:
            self._send_json_response({"success": False, "error": str(e)}, 500)

    def handle_parse_deck(self, payload: Dict):
        deck_text = payload.get("deck_text", "")
        try:
            decklist, unknown_cards = BUILDER.import_from_ptcgl_detailed(deck_text)
        except Exception as e:
            self._send_json_response({"success": False, "error": f"Parse error: {str(e)}"}, 400)
            return

        is_valid, errors = DeckValidator.validate_deck(decklist, FACTORY)
        rotated_cards = DeckValidator.get_rotated_cards(decklist, FACTORY)
        if unknown_cards:
            errors.append(f"Unrecognized card(s) not in database: {', '.join(unknown_cards[:5])}")
            is_valid = False

        comp = PLANNER.analyze_deck_composition(decklist)
        pokemon_count = sum(count for _, count, _ in comp["pokemon"])
        energy_count = sum(1 for c in decklist if FACTORY.cards_by_name.get(c, {}).get("card_type") == "Energy")
        trainer_count = len(decklist) - pokemon_count - energy_count

        self._send_json_response({
            "success": True,
            "is_valid": is_valid,
            "is_standard_2026_legal": bool(is_valid and len(rotated_cards) == 0),
            "rotated_cards": rotated_cards,
            "errors": errors,
            "unknown_cards": unknown_cards,
            "total_cards": len(decklist),
            "decklist": decklist,
            "composition": {
                "pokemon": pokemon_count,
                "trainers": trainer_count,
                "energy": energy_count,
                "ace_specs": comp["ace_specs"],
                "pokemon_details": [(name, count) for name, count, _ in comp["pokemon"]],
                "draw_supporters": comp["draw_supporters"],
                "gust_cards": comp["gust_cards"]
            }
        })

    def handle_build_scratch_deck(self, payload: Dict):
        attacker = payload.get("attacker", "Ceruledge ex")
        secondary = payload.get("secondary_attacker") or None
        ace_spec = payload.get("ace_spec") or None

        deck = BUILDER.generate_deck_from_scratch(attacker, secondary_attacker=secondary, preferred_ace_spec=ace_spec)
        ptcgl_text = BUILDER.export_to_ptcgl(deck)
        comp = PLANNER.analyze_deck_composition(deck)

        pokemon_count = sum(count for _, count, _ in comp["pokemon"])
        energy_count = sum(1 for c in deck if FACTORY.cards_by_name.get(c, {}).get("card_type") == "Energy")
        trainer_count = 60 - pokemon_count - energy_count

        self._send_json_response({
            "success": True,
            "attacker": attacker,
            "ace_spec": comp["ace_specs"][0] if comp["ace_specs"] else (ace_spec or "None"),
            "ptcgl_text": ptcgl_text,
            "decklist": deck,
            "composition": {
                "pokemon": pokemon_count,
                "trainers": trainer_count,
                "energy": energy_count,
                "ace_specs": comp["ace_specs"]
            }
        })

    def handle_target_counter_deck(self, payload: Dict):
        target_name = payload.get("target_name", "Dragapult ex")
        target_text = payload.get("target_deck_text", "")

        if target_text.strip():
            target_deck, _ = BUILDER.import_from_ptcgl_detailed(target_text)
            if target_deck:
                res = BUILDER.build_targeted_counter_deck(target_deck)
                target_label = "Custom Pasted Deck"
            else:
                res = BUILDER.build_targeted_counter_deck(target_name)
                target_label = target_name
        else:
            res = BUILDER.build_targeted_counter_deck(target_name)
            target_label = target_name

        comp = PLANNER.analyze_deck_composition(res["counter_decklist"])
        pokemon_count = sum(count for _, count, _ in comp["pokemon"])
        energy_count = sum(1 for c in res["counter_decklist"] if FACTORY.cards_by_name.get(c, {}).get("card_type") == "Energy")
        trainer_count = 60 - pokemon_count - energy_count

        self._send_json_response({
            "success": True,
            "target_deck": target_label,
            "counter_deck_name": res["counter_deck_name"],
            "primary_attacker": res["primary_attacker"],
            "ace_spec": res["ace_spec"],
            "strategy_rationale": res["strategy_rationale"],
            "ptcgl_text": res["ptcgl_text"],
            "decklist": res["counter_decklist"],
            "composition": {
                "pokemon": pokemon_count,
                "trainers": trainer_count,
                "energy": energy_count,
                "ace_specs": comp["ace_specs"]
            }
        })

    def handle_generate_rogue_deck(self, payload: Dict):
        res = BUILDER.innovate_rogue_anti_meta_deck()
        comp = PLANNER.analyze_deck_composition(res["decklist"])

        pokemon_count = sum(count for _, count, _ in comp["pokemon"])
        energy_count = sum(1 for c in res["decklist"] if FACTORY.cards_by_name.get(c, {}).get("card_type") == "Energy")
        trainer_count = 60 - pokemon_count - energy_count

        self._send_json_response({
            "success": True,
            "rogue_name": res["rogue_name"],
            "primary_attacker": res["primary_attacker"],
            "ace_spec": res["ace_spec"],
            "archetype_concept": res["archetype_concept"],
            "why_it_wins": res["why_it_wins"],
            "ptcgl_text": res["ptcgl_text"],
            "decklist": res["decklist"],
            "composition": {
                "pokemon": pokemon_count,
                "trainers": trainer_count,
                "energy": energy_count,
                "ace_specs": comp["ace_specs"]
            }
        })

    def handle_run_gauntlet(self, payload: Dict):
        deck_text = payload.get("deck_text", "")
        archetype_name = payload.get("archetype_name", None)
        games_per_matchup = int(payload.get("games_per_matchup", 2))
        mcts_iterations = int(payload.get("mcts_iterations", 40))
        ai_tier = payload.get("ai_tier", "Casual")

        if deck_text.strip():
            deck = BUILDER.import_from_ptcgl(deck_text)
            deck_name = payload.get("deck_name", "Custom Deck")
        elif archetype_name and archetype_name in STANDARD_ARCHETYPES:
            deck = STANDARD_ARCHETYPES[archetype_name]
            deck_name = archetype_name
        else:
            deck = STANDARD_ARCHETYPES["Ceruledge ex"]
            deck_name = "Ceruledge ex"

        res = GAUNTLET.run_gauntlet(
            custom_deck=deck,
            custom_deck_name=deck_name,
            games_per_matchup=games_per_matchup,
            mcts_iterations=mcts_iterations,
            mcts_depth=5,
            ai_tier=ai_tier
        )

        labels = list(res["matchup_breakdown"].keys())
        win_rates = [res["matchup_breakdown"][k]["win_rate"] for k in labels]
        prize_diffs = [res["matchup_breakdown"][k]["prize_diff"] for k in labels]
        classifications = [res["matchup_breakdown"][k]["classification"] for k in labels]

        self._send_json_response({
            "success": True,
            "report": res,
            "chart_data": {
                "labels": labels,
                "win_rates": win_rates,
                "prize_diffs": prize_diffs,
                "classifications": classifications
            }
        })

    def handle_optimize_anti_meta(self, payload: Dict):
        meta_dist = payload.get("meta_distribution", AntiMetaOptimizer.WORLDS_DAY1_META)
        mcts_iterations = int(payload.get("mcts_iterations", 24))
        include_second_order = bool(payload.get("include_second_order", True))
        counter_shift_weight = float(payload.get("counter_shift_weight", 0.30))

        res = OPTIMIZER.optimize_anti_meta_deck(
            meta_distribution=meta_dist,
            sample_games_per_eval=2,
            mcts_iterations=mcts_iterations,
            include_second_order=include_second_order,
            counter_shift_weight=counter_shift_weight
        )
        ptcgl_text = BUILDER.export_to_ptcgl(res["best_decklist"])

        # Top 10 evaluated candidates for crisp chart rendering
        top_cands = res["all_evaluated"][:10]
        candidate_labels = [f"{c['archetype']} ({c['ace_spec']})" for c in top_cands]
        candidate_wrs = [round(c['weighted_expected_winrate'] * 100, 1) for c in top_cands]

        self._send_json_response({
            "success": True,
            "best_deck_name": res["best_deck_name"],
            "expected_winrate": res["expected_winrate"],
            "ptcgl_text": ptcgl_text,
            "decklist": res["best_decklist"],
            "matchup_breakdown": res["matchup_breakdown"],
            "effective_meta_distribution": res["effective_meta_distribution"],
            "include_second_order": res["include_second_order"],
            "candidates_chart": {
                "labels": candidate_labels,
                "win_rates": candidate_wrs
            }
        })

    def handle_generate_gameplan(self, payload: Dict):
        my_deck_text = payload.get("my_deck_text", "")
        my_deck_name = payload.get("my_deck_name", "My Deck")
        opp_archetype = payload.get("opp_archetype", "Dragapult ex")

        if my_deck_text.strip():
            my_deck = BUILDER.import_from_ptcgl(my_deck_text)
        elif my_deck_name in STANDARD_ARCHETYPES:
            my_deck = STANDARD_ARCHETYPES[my_deck_name]
        else:
            my_deck = STANDARD_ARCHETYPES["Teal Mask / Lillie's Clefairy"]
            my_deck_name = "Teal Mask / Lillie's Clefairy"

        opp_deck = STANDARD_ARCHETYPES.get(opp_archetype, STANDARD_ARCHETYPES["Dragapult ex"])

        plan = PLANNER.generate_gameplan(
            my_deck=my_deck,
            my_deck_name=my_deck_name,
            opp_deck=opp_deck,
            opp_deck_name=opp_archetype
        )

        self._send_json_response({
            "success": True,
            "gameplan": plan
        })

    def handle_coach_eval(self, payload: Dict):
        game = COACH.ingest_live_board_state(
            p1_active_name=payload.get("p1_active_name", "Lillie's Clefairy ex"),
            p1_active_hp=int(payload.get("p1_active_hp", 190)),
            p1_active_energy=payload.get("p1_active_energy", ["Psychic Energy", "Grass Energy"]),
            p1_bench_names=payload.get("p1_bench_names", ["Teal Mask Ogerpon ex", "Latias ex"]),
            p1_hand_names=payload.get("p1_hand_names", ["Nest Ball", "Boss's Orders", "Psychic Energy"]),
            p1_prizes_remaining=int(payload.get("p1_prizes_remaining", 4)),
            p2_active_name=payload.get("p2_active_name", "Dragapult ex"),
            p2_active_hp=int(payload.get("p2_active_hp", 320)),
            p2_bench_names=payload.get("p2_bench_names", ["Drakloak", "Fezandipiti ex"]),
            p2_prizes_remaining=int(payload.get("p2_prizes_remaining", 6)),
            stadium_name=payload.get("stadium_name") or None,
            p1_active_tool=payload.get("p1_active_tool") or None,
            p2_active_tool=payload.get("p2_active_tool") or None,
            p1_discard_names=payload.get("p1_discard_names") or [],
            p1_ko_last_turn=bool(payload.get("p1_ko_last_turn", False))
        )
        game.turn_number = int(payload.get("turn_number", 2))
        game.players[0].turns_taken = 1

        eval_res = COACH.evaluate_turn(game, top_n=5)

        self._send_json_response({
            "success": True,
            "current_eval": eval_res["current_eval"],
            "win_probability": eval_res["win_probability"],
            "recommended_moves": eval_res["recommended_moves"],
            "tactical_advice": eval_res["tactical_advice"]
        })

    # ------------------------------------------------------------------
    # INTERACTIVE HUMAN-VS-AI PRACTICE ARENA WITH LIVE COACHING
    # ------------------------------------------------------------------
    def _run_ai_turn(self, session: Dict[str, Any]):
        game: GameState = session["game"]
        ai_player = game.players[1]
        actions = 0
        while not game.game_over and game.active_player_index == 1 and actions < 35:
            legal = game.get_legal_moves()
            if not legal:
                break
            mv = ai_player.controller.choose_action(game, legal)
            desc = COACH.get_action_description(game, mv)
            session["log"].append(f"[AI - {ai_player.name}] {desc}")
            turn_ended = game.handle_action(mv, verbose=False)
            actions += 1
            if turn_ended or game.game_over:
                break
        if not game.game_over and game.active_player_index == 1:
            game.switch_turns(verbose=False)

    def handle_match_start(self, payload: Dict):
        my_archetype = payload.get("my_archetype", "Teal Mask / Lillie's Clefairy")
        my_deck_text = payload.get("my_deck_text", "")
        opp_archetype = payload.get("opp_archetype", "Dragapult ex")
        ai_tier = payload.get("ai_tier", "Competitor")

        if my_deck_text.strip():
            p1_deck = BUILDER.import_from_ptcgl(my_deck_text)
            ok, errs = DeckValidator.validate_deck(p1_deck, FACTORY)
            if not ok:
                self._send_json_response({"success": False, "error": f"Invalid custom deck: {errs[0]}"}, 400)
                return
            p1_label = payload.get("my_deck_name", "You (Custom)")
        else:
            p1_deck = STANDARD_ARCHETYPES.get(my_archetype, STANDARD_ARCHETYPES["Teal Mask / Lillie's Clefairy"])
            p1_label = f"You ({my_archetype})"

        p2_deck = STANDARD_ARCHETYPES.get(opp_archetype, STANDARD_ARCHETYPES["Dragapult ex"])
        # Keep interactive AI snappy while honoring tier differences
        if "casual" in ai_tier.lower():
            ai_ctrl = AIOpponentFactory.create_opponent("Casual")
        elif "master" in ai_tier.lower():
            ai_ctrl = AIOpponentFactory.create_opponent("Championship Master", iteration_limit=120, simulation_depth=10, determinizations=4)
        else:
            ai_ctrl = AIOpponentFactory.create_opponent("Competitor", iteration_limit=50, simulation_depth=7, determinizations=2)

        p1 = Player(p1_label, p1_deck, FACTORY, controller=None)
        p2 = Player(f"{opp_archetype} [{ai_tier}]", p2_deck, FACTORY, controller=ai_ctrl)
        game = GameState(p1, p2)
        game.setup_game(verbose=False)

        session_id = str(uuid.uuid4())[:8]
        session = {
            "game": game,
            "ai_tier": ai_tier,
            "log": [f"Match started: {p1_label} vs {p2.name} (Turn 1 — Your Turn!)"]
        }
        with SESSION_LOCK:
            # Cap stored sessions to prevent unbounded memory growth
            if len(MATCH_SESSIONS) > 25:
                oldest = next(iter(MATCH_SESSIONS))
                MATCH_SESSIONS.pop(oldest, None)
            MATCH_SESSIONS[session_id] = session

        self._send_json_response(_serialize_match_state(session_id, session))

    def handle_match_action(self, payload: Dict):
        session_id = payload.get("session_id", "")
        move_index = int(payload.get("move_index", -1))
        grade_move = bool(payload.get("grade_move", True))

        with SESSION_LOCK:
            session = MATCH_SESSIONS.get(session_id)
        if not session:
            self._send_json_response({"success": False, "error": "Match session not found. Start a new match."}, 404)
            return

        game: GameState = session["game"]
        if game.game_over or game.active_player_index != 0:
            self._send_json_response(_serialize_match_state(session_id, session))
            return

        legal = game.get_legal_moves()
        if move_index < 0 or move_index >= len(legal):
            self._send_json_response({"success": False, "error": "Invalid move index."}, 400)
            return

        chosen_move = legal[move_index]
        move_grade = None
        if grade_move and len(legal) > 1:
            quick_coach = AICoach(FACTORY, coach_iterations=40, coach_depth=6)
            move_grade = quick_coach.analyze_player_move(game, chosen_move)

        desc = COACH.get_action_description(game, chosen_move)
        session["log"].append(f"[You] {desc}")
        turn_ended = game.handle_action(chosen_move, verbose=False)

        if turn_ended and not game.game_over:
            game.switch_turns(verbose=False)
            if not game.game_over and game.active_player_index == 1:
                self._run_ai_turn(session)

        if game.game_over:
            session["log"].append(f"GAME OVER: {game.win_reason}")

        self._send_json_response(_serialize_match_state(session_id, session, {"last_move_grade": move_grade}))

    def handle_match_coach(self, payload: Dict):
        session_id = payload.get("session_id", "")
        with SESSION_LOCK:
            session = MATCH_SESSIONS.get(session_id)
        if not session:
            self._send_json_response({"success": False, "error": "Match session not found."}, 404)
            return

        game: GameState = session["game"]
        eval_res = COACH.evaluate_turn(game, top_n=3)
        self._send_json_response({
            "success": True,
            "win_probability": eval_res["win_probability"],
            "recommended_moves": eval_res["recommended_moves"],
            "tactical_advice": eval_res["tactical_advice"]
        })

    def handle_run_ai_audit(self, payload: Dict):
        puzzle_iters = max(30, min(200, int(payload.get("puzzle_iterations", 100))))
        include_ladder = bool(payload.get("include_ladder", False))
        report = run_full_audit(include_ladder=include_ladder, puzzle_iterations=puzzle_iters)
        self._send_json_response({"success": True, "audit": report})

    def handle_replay_match(self, payload: Dict):
        deck1 = payload.get("deck1_name", "Mega Lopunny ex / Dusknoir")
        deck2 = payload.get("deck2_name", "Dragapult ex")
        tier1 = payload.get("tier1", "Competitor")
        tier2 = payload.get("tier2", "Casual")
        iters = max(20, min(160, int(payload.get("mcts_iterations", 60))))
        max_turns = max(10, min(50, int(payload.get("max_turns", 30))))
        replay = record_annotated_replay(
            FACTORY,
            deck1_name=deck1,
            deck2_name=deck2,
            tier1=tier1,
            tier2=tier2,
            mcts_iterations=iters,
            max_turns=max_turns
        )
        self._send_json_response({"success": True, "replay": replay})


def run_server(port: int = PORT):
    server_address = ('', port)
    httpd = ThreadingHTTPServer(server_address, VulpixAPIHandler)
    print(f"\n{'='*75}")
    print(f"  ⚡ VULPIX AI CHAMPIONSHIP SUITE RUNNING AT: http://localhost:{port}")
    print(f"{'='*75}\n")
    httpd.serve_forever()


if __name__ == '__main__':
    run_server()
