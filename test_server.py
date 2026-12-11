"""
Automated Test Suite for Vulpix API Server (test_server.py)
Tests all JSON REST endpoints:
- GET /api/archetypes
- POST /api/parse_deck
- POST /api/build_scratch_deck
- POST /api/run_gauntlet
- POST /api/optimize_anti_meta
- POST /api/generate_gameplan
- POST /api/coach_eval
"""

import unittest
import threading
import time
import json
import http.client
from http.server import ThreadingHTTPServer

from server import VulpixAPIHandler, PORT

TEST_PORT = 8089


class TestVulpixServerAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(('127.0.0.1', TEST_PORT), VulpixAPIHandler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        time.sleep(0.2)

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def _post(self, endpoint: str, payload: dict) -> dict:
        conn = http.client.HTTPConnection("127.0.0.1", TEST_PORT, timeout=30)
        try:
            body = json.dumps(payload).encode('utf-8')
            conn.request("POST", endpoint, body=body, headers={'Content-Type': 'application/json'})
            resp = conn.getresponse()
            raw = resp.read().decode('utf-8')
            self.assertEqual(resp.status, 200, f"POST {endpoint} returned {resp.status}: {raw}")
            return json.loads(raw)
        finally:
            conn.close()

    def _get(self, endpoint: str) -> dict:
        conn = http.client.HTTPConnection("127.0.0.1", TEST_PORT, timeout=30)
        try:
            conn.request("GET", endpoint)
            resp = conn.getresponse()
            raw = resp.read().decode('utf-8')
            self.assertEqual(resp.status, 200, f"GET {endpoint} returned {resp.status}: {raw}")
            return json.loads(raw)
        finally:
            conn.close()

    def test_get_archetypes(self):
        res = self._get('/api/archetypes')
        self.assertEqual(res["status"], "success")
        self.assertIn("archetypes", res)
        self.assertGreaterEqual(res["standard_2026_count"], 15)
        self.assertIn("Charizard ex", res["archetypes"])
        self.assertIn("Ceruledge ex", res["archetypes"])
        self.assertIn("Mega Rayquaza ex", res["archetypes"])
        self.assertIn("Mega Lopunny ex / Dusknoir", res["archetypes"])
        self.assertIn("Dipplin / Thwackey (Festival Lead)", res["archetypes"])
        self.assertTrue(res["archetypes"]["Mega Rayquaza ex"]["is_standard_2026"])
        self.assertFalse(res["archetypes"]["Charizard ex"]["is_standard_2026"])

    def test_post_build_scratch_deck(self):
        res = self._post('/api/build_scratch_deck', {
            "attacker": "Ceruledge ex",
            "ace_spec": "Grand Tree"
        })
        self.assertTrue(res["success"])
        self.assertEqual(len(res["decklist"]), 60)
        self.assertIn("Grand Tree", res["ptcgl_text"])
        self.assertIn("composition", res)

    def test_get_cards_catalog(self):
        res = self._get('/api/cards')
        self.assertEqual(res["status"], "success")
        self.assertGreaterEqual(res["standard_legal_count"], 1450)
        self.assertGreaterEqual(res["total_prints"], 3300)
        self.assertGreaterEqual(res["sets_count"], 18)
        self.assertIn("Lillie's Clefairy ex", res["pokemon"])
        self.assertIn("Crustle", res["pokemon"])
        self.assertIn("Mega Rayquaza ex", res["pokemon"])
        self.assertIn("Sparkling Crystal", res["ace_specs"])
        self.assertIn("Legacy Energy", res["ace_specs"])

        # Query filter test
        q_res = self._get('/api/cards?q=rayquaza')
        self.assertIn("Mega Rayquaza ex", q_res["pokemon"])

    def test_post_parse_deck(self):
        sample_ptcgl = (
            "Pokémon: 14\n"
            "4 Ceruledge ex\n"
            "4 Charcadet\n"
            "1 Fezandipiti ex\n"
            "1 Squawkabilly ex\n"
            "4 Kirlia\n\n"
            "Trainer: 32\n"
            "1 Grand Tree (ACE SPEC)\n"
            "4 Buddy-Buddy Poffin\n"
            "4 Ultra Ball\n"
            "2 Nest Ball\n"
            "2 Super Rod\n"
            "4 Earthen Vessel\n"
            "4 Professor's Research\n"
            "3 Iono\n"
            "2 Boss's Orders\n"
            "1 Counter Catcher\n"
            "5 Fire Energy\n\n"
            "Energy: 14\n"
            "14 Fire Energy"
        )
        res = self._post('/api/parse_deck', {"deck_text": sample_ptcgl})
        self.assertTrue(res["success"])
        self.assertTrue(res["is_valid"], f"Errors: {res.get('errors')}")
        self.assertEqual(res["total_cards"], 60)
        self.assertEqual(res["unknown_cards"], [])
        self.assertIn("Grand Tree", res["decklist"])
        self.assertIn("Squawkabilly ex", res["decklist"])

    def test_post_generate_gameplan(self):
        res = self._post('/api/generate_gameplan', {
            "my_deck_name": "Teal Mask / Lillie's Clefairy",
            "opp_archetype": "Dragapult ex"
        })
        self.assertTrue(res["success"])
        self.assertIn("gameplan", res)
        self.assertIn("prize_map_plan", res["gameplan"])
        self.assertIn("threat_warnings", res["gameplan"])

    def test_post_target_counter_deck(self):
        res = self._post('/api/target_counter_deck', {
            "target_name": "Charizard ex"
        })
        self.assertTrue(res["success"])
        self.assertIn("Terapagos ex", res["counter_deck_name"])
        self.assertEqual(len(res["decklist"]), 60)
        self.assertIn("strategy_rationale", res)

        # Verify Dragapult ex counter is now factually accurate (Lillie's Clefairy ex Fairy Zone!)
        res_dp = self._post('/api/target_counter_deck', {
            "target_name": "Dragapult ex"
        })
        self.assertTrue(res_dp["success"])
        self.assertIn("Lillie's Clefairy ex", res_dp["counter_deck_name"])

    def test_post_generate_rogue_deck(self):
        res = self._post('/api/generate_rogue_deck', {})
        self.assertTrue(res["success"])
        self.assertIn("rogue_name", res)
        self.assertEqual(len(res["decklist"]), 60)
        self.assertIn("why_it_wins", res)

    def test_post_coach_eval_and_interactive_match_flow(self):
        # 1. Live Board State Advisor
        coach_res = self._post('/api/coach_eval', {
            "p1_active_name": "Lillie's Clefairy ex",
            "p1_active_hp": 190,
            "p1_active_energy": ["Psychic Energy", "Grass Energy"],
            "p1_bench_names": ["Teal Mask Ogerpon ex", "Latias ex"],
            "p1_hand_names": ["Nest Ball", "Psychic Energy"],
            "p1_prizes_remaining": 4,
            "p2_active_name": "Dragapult ex",
            "p2_active_hp": 320,
            "p2_bench_names": ["Drakloak", "Drakloak"],
            "p2_prizes_remaining": 6
        })
        self.assertTrue(coach_res["success"])
        self.assertIn("win_probability", coach_res)
        self.assertGreater(len(coach_res["recommended_moves"]), 0)

        # 2. Interactive Play-vs-AI Practice Arena endpoints
        start_res = self._post('/api/match/start', {
            "my_archetype": "Teal Mask / Lillie's Clefairy",
            "opp_archetype": "Dragapult ex",
            "ai_tier": "Casual"
        })
        self.assertTrue(start_res["success"])
        sid = start_res["session_id"]
        self.assertGreater(len(start_res["legal_moves"]), 0)

        # Ask Coach during live match
        hint_res = self._post('/api/match/coach', {"session_id": sid})
        self.assertTrue(hint_res["success"])
        self.assertGreater(len(hint_res["recommended_moves"]), 0)

        # Execute a legal move (pass or first move)
        act_res = self._post('/api/match/action', {"session_id": sid, "move_index": 0, "grade_move": True})
        self.assertTrue(act_res["success"])

    def test_post_run_ai_audit_and_replay_match(self):
        audit_res = self._post('/api/run_ai_audit', {"puzzle_iterations": 80, "include_ladder": False})
        self.assertTrue(audit_res["success"])
        self.assertTrue(audit_res["audit"]["layer1_leak_audit"]["passed"])
        self.assertTrue(audit_res["audit"]["layer2_zero_sum"]["passed"])
        self.assertGreaterEqual(audit_res["audit"]["layer3_puzzles"]["score_passed"], 9)

        replay_res = self._post('/api/replay_match', {
            "deck1_name": "Mega Lopunny ex / Dusknoir",
            "deck2_name": "Dragapult ex",
            "tier1": "Competitor",
            "tier2": "Casual",
            "mcts_iterations": 25,
            "max_turns": 12
        })
        self.assertTrue(replay_res["success"])
        self.assertGreater(len(replay_res["replay"]["steps"]), 0)
        self.assertGreater(replay_res["replay"]["mcts_decisions"], 0)


if __name__ == '__main__':
    unittest.main()

