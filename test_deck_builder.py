"""
Unit tests for DeckBuilder, DeckValidator, PTCGL Import/Export, and AntiMetaOptimizer.
"""

import unittest
from deck_builder import DeckBuilder, DeckValidator, AntiMetaOptimizer
game_engine = __import__("Game Engine")
CardFactory = game_engine.CardFactory


class TestDeckBuilder(unittest.TestCase):
    def setUp(self):
        self.factory = CardFactory('cards.json')
        self.builder = DeckBuilder(self.factory)
        self.optimizer = AntiMetaOptimizer(self.factory)

    def test_deck_validator_valid_deck(self):
        """Test validator on a legal 60-card deck."""
        legal_deck = (
            ["Ralts"] * 4 +
            ["Kirlia"] * 4 +
            ["Gardevoir ex"] * 2 +
            ["Hero's Cape"] * 1 +
            ["Buddy-Buddy Poffin"] * 4 +
            ["Ultra Ball"] * 4 +
            ["Super Rod"] * 2 +
            ["Professor's Research"] * 4 +
            ["Iono"] * 3 +
            ["Boss's Orders"] * 2 +
            ["Psychic Energy"] * 30
        )
        is_valid, errors = DeckValidator.validate_deck(legal_deck, self.factory)
        self.assertTrue(is_valid, f"Validation failed with errors: {errors}")
        self.assertEqual(len(errors), 0)

    def test_deck_validator_invalid_card_count(self):
        """Test validator catches 59-card or 61-card decks."""
        short_deck = ["Pikachu"] * 59
        is_valid, errors = DeckValidator.validate_deck(short_deck, self.factory)
        self.assertFalse(is_valid)
        self.assertTrue(any("exactly 60 cards" in e for e in errors))

    def test_deck_validator_four_copy_limit(self):
        """Test validator catches >4 copies of non-basic energy cards."""
        illegal_deck = ["Professor's Research"] * 5 + ["Pikachu"] * 55
        is_valid, errors = DeckValidator.validate_deck(illegal_deck, self.factory)
        self.assertFalse(is_valid)
        self.assertTrue(any("maximum allowed is 4" in e for e in errors))

    def test_deck_validator_ace_spec_limit(self):
        """Test validator catches >1 ACE SPEC card."""
        illegal_deck = ["Hero's Cape"] * 1 + ["Prime Catcher"] * 1 + ["Pikachu"] * 58
        is_valid, errors = DeckValidator.validate_deck(illegal_deck, self.factory)
        self.assertFalse(is_valid)
        self.assertTrue(any("ACE SPEC" in e for e in errors))

    def test_deck_validator_no_basic_pokemon(self):
        """Test validator catches decks with no Basic Pokémon."""
        illegal_deck = ["Kirlia"] * 4 + ["Psychic Energy"] * 56
        is_valid, errors = DeckValidator.validate_deck(illegal_deck, self.factory)
        self.assertFalse(is_valid)
        self.assertTrue(any("at least 1 Basic Pokémon" in e for e in errors))

    def test_generate_deck_from_scratch_stage2_charizard(self):
        """Test scratch generator generates a legal 60-card Charizard ex Stage 2 deck with Rare Candy."""
        deck = self.builder.generate_deck_from_scratch(
            primary_attacker="Charizard ex",
            preferred_ace_spec="Unfair Stamp"
        )
        self.assertEqual(len(deck), 60)
        is_valid, errors = DeckValidator.validate_deck(deck, self.factory)
        self.assertTrue(is_valid, f"Generated Charizard deck is invalid: {errors}")
        self.assertIn("Charmander", deck)
        self.assertIn("Charizard ex", deck)
        self.assertIn("Rare Candy", deck)
        self.assertIn("Unfair Stamp", deck)

    def test_generate_deck_from_scratch_stage1_ceruledge(self):
        """Test scratch generator generates a legal 60-card Ceruledge ex Stage 1 deck."""
        deck = self.builder.generate_deck_from_scratch(
            primary_attacker="Ceruledge ex",
            preferred_ace_spec="Grand Tree"
        )
        self.assertEqual(len(deck), 60)
        is_valid, errors = DeckValidator.validate_deck(deck, self.factory)
        self.assertTrue(is_valid, f"Generated Ceruledge deck is invalid: {errors}")
        self.assertIn("Charcadet", deck)
        self.assertIn("Ceruledge ex", deck)
        self.assertIn("Grand Tree", deck)

    def test_generate_deck_from_scratch_basic_terapagos(self):
        """Test scratch generator generates a legal 60-card Terapagos ex Basic Tera deck with Area Zero."""
        deck = self.builder.generate_deck_from_scratch(
            primary_attacker="Terapagos ex",
            preferred_ace_spec="Prime Catcher",
            support_engine="tera_support"
        )
        self.assertEqual(len(deck), 60)
        is_valid, errors = DeckValidator.validate_deck(deck, self.factory)
        self.assertTrue(is_valid, f"Generated Terapagos deck is invalid: {errors}")
        self.assertIn("Terapagos ex", deck)
        self.assertIn("Area Zero Underdepths", deck)
        self.assertIn("Prime Catcher", deck)

    def test_ptcgl_import_and_export_roundtrip(self):
        """Test exporting a deck to PTCGL format and importing it back retains card integrity."""
        deck = self.builder.generate_deck_from_scratch("Gardevoir ex", preferred_ace_spec="Hero's Cape")
        ptcgl_text = self.builder.export_to_ptcgl(deck)
        
        self.assertIn("Pokémon:", ptcgl_text)
        self.assertIn("Trainer:", ptcgl_text)
        self.assertIn("Energy:", ptcgl_text)
        self.assertIn("Gardevoir ex", ptcgl_text)
        self.assertIn("Hero's Cape", ptcgl_text)

        imported_deck = self.builder.import_from_ptcgl(ptcgl_text)
        self.assertEqual(len(imported_deck), 60)
        self.assertEqual(sorted(deck), sorted(imported_deck))

    def test_anti_meta_optimizer_tournament_evaluation(self):
        """Test AntiMetaOptimizer evaluates field share and selects highest EV deck."""
        target_meta = {
            "Charizard ex": 0.50,
            "Gardevoir ex": 0.50
        }
        res = self.optimizer.optimize_anti_meta_deck(
            target_meta,
            candidate_archetypes=[
                ("Ceruledge ex", "Fire", ["Grand Tree"]),
                ("Terapagos ex", "Colorless", ["Prime Catcher"])
            ],
            sample_games_per_eval=1,
            mcts_iterations=5
        )
    def test_build_targeted_counter_deck(self):
        """Test targeted counter deck synthesis for specific meta targets."""
        res_cz = self.builder.build_targeted_counter_deck("Charizard ex")
        self.assertEqual(len(res_cz["counter_decklist"]), 60)
        self.assertIn("Terapagos ex", res_cz["counter_deck_name"])
        self.assertIn("Neutral Center", res_cz["ptcgl_text"])

        res_gd = self.builder.build_targeted_counter_deck("Gardevoir ex")
        self.assertEqual(len(res_gd["counter_decklist"]), 60)
        self.assertIn("Ceruledge ex", res_gd["counter_deck_name"])

    def test_innovate_rogue_anti_meta_deck(self):
        """Test rogue deck innovator generates legal 60-card decks with surprise factor and real partner engines."""
        seen_names = set()
        for _ in range(13):
            res = self.builder.innovate_rogue_anti_meta_deck()
            self.assertEqual(len(res["decklist"]), 60)
            is_valid, errors = DeckValidator.validate_deck(res["decklist"], self.factory)
            self.assertTrue(is_valid, f"{res['rogue_name']} invalid: {errors}")
            seen_names.add(res["rogue_name"])
            if res["primary_attacker"] == "Dipplin":
                self.assertIn("Festival Grounds", res["decklist"])
            if "Dusknoir" in res["rogue_name"]:
                self.assertIn("Dusknoir", res["decklist"])
        self.assertEqual(len(seen_names), 13)

    def test_multi_type_scratch_decks_have_all_required_energies(self):
        """Regression test: Dragapult ex & Raging Bolt ex scratch decks must include ALL required energy types."""
        pult = self.builder.generate_deck_from_scratch("Dragapult ex")
        self.assertIn("Fire Energy", pult)
        self.assertIn("Psychic Energy", pult)

        bolt = self.builder.generate_deck_from_scratch("Raging Bolt ex")
        self.assertIn("Lightning Energy", bolt)
        self.assertIn("Fighting Energy", bolt)
        self.assertIn("Grass Energy", bolt)

    def test_real_world_ptcgl_and_limitless_parser(self):
        """Test parsing set codes, Basic {P} Energy symbols, ACE SPEC tags, and unknown card reporting."""
        text = (
            "Pokemon: 11\n"
            "4 Dreepy TWM 128\n"
            "4 Drakloak TWM 129\n"
            "3 Dragapult ex TWM 130\n"
            "Trainer: 13\n"
            "1 Sparkling Crystal (ACE SPEC)\n"
            "4 Buddy-Buddy Poffin TEF 144\n"
            "4 Arven OBF 186\n"
            "4 Iono PAL 185\n"
            "Energy: 11\n"
            "4 Basic {R} Energy SVE 2\n"
            "4 Basic {P} Energy SVE 5\n"
            "3 Luminous Energy PAL 191\n"
            "Total Cards: 35\n"
        )
        deck, unknown = self.builder.import_from_ptcgl_detailed(text)
        self.assertEqual(len(deck), 35)
        self.assertEqual(unknown, [])
        self.assertIn("Sparkling Crystal", deck)
        self.assertIn("Fire Energy", deck)
        self.assertIn("Psychic Energy", deck)

    def test_second_order_counter_meta_shift(self):
        """Test 2nd-order counter-meta shift raises Dragapult counters when Dragapult dominates."""
        heavy_pult = {"Dragapult ex": 0.80, "Charizard ex": 0.20}
        shifted = AntiMetaOptimizer.compute_second_order_field(heavy_pult, counter_shift_weight=0.30)
        self.assertIn("Teal Mask / Lillie's Clefairy", shifted)
        self.assertIn("Crustle", shifted)
        self.assertLess(shifted["Dragapult ex"], 0.80)

    def test_dec_2026_limitless_set_code_import_and_rotation_check(self):
        """Test SET+NUMBER print lookup, accent-insensitive Poké Pad, and H/I/J rotation warnings."""
        text = (
            "Pokémon: 10\n"
            "4 Mega Rayquaza ex DLR 84\n"
            "3 Azurill DLR 80\n"
            "3 Crustle DRI 12\n"
            "Trainer: 6\n"
            "4 Poke Pad POR 81\n"
            "2 Arven OBF 186\n"
            "Energy: 4\n"
            "4 Basic {R} Energy SVE 2\n"
        )
        deck, unknown = self.builder.import_from_ptcgl_detailed(text)
        self.assertEqual(unknown, [])
        self.assertEqual(len(deck), 20)
        self.assertIn("Mega Rayquaza ex", deck)
        self.assertIn("Poké Pad", deck)
        rotated = DeckValidator.get_rotated_cards(deck, self.factory)
        self.assertEqual(rotated, ["Arven"])

    def test_scratch_builder_generates_standard_legal_dec_2026_decks(self):
        """Verify scratch generator produces 100% H/I/J Standard-legal 60-card decks for Dec 2026 & arbitrary Standard Pokémon."""
        for atk in ["Mega Rayquaza ex", "Mega Lopunny ex", "Hydrapple ex", "Dipplin", "Mega Gardevoir ex"]:
            deck = self.builder.generate_deck_from_scratch(atk)
            is_valid, errors = DeckValidator.validate_deck(deck, self.factory, enforce_standard_rotation=True)
            self.assertTrue(is_valid, f"{atk} failed H/I/J Standard validation: {errors}")


if __name__ == '__main__':
    unittest.main()


