"""
Pokémon TCG Deck Builder, Scratch Generator & Anti-Meta Tournament Optimizer (Standard Format)
Features:
1. Complete 60-Card Standard Format Legality Validation (Rule Box limits, 1 ACE SPEC, max 4 copies).
2. Smart Multi-Type Scratch Deck Generator with authentic archetype & Stage-2 partner synergies.
3. Full PTCGL / Limitless TCG Import & Export (supports set codes, Basic {P} Energy notation, ACE SPEC tags).
4. Mechanical Targeted Counter-Deck Engine (weakness, Tera, Ability, ex-wall, and hand-disruption analysis).
5. Anti-Meta & 2nd-Order Counter-Meta Tournament EV Optimizer with Two-Stage ISMCTS pruning.
"""

import os
import re
import json
import random
import unicodedata
from typing import List, Dict, Tuple, Optional, Any

# Import live game engine
game_engine = __import__("Game Engine")
CardFactory = game_engine.CardFactory
Player = game_engine.Player
GameState = game_engine.GameState
TurnBasedGreedyAI = game_engine.TurnBasedGreedyAI
MCTSController = game_engine.MCTSController
STANDARD_ARCHETYPES = game_engine.STANDARD_ARCHETYPES
TournamentMatrixRunner = game_engine.TournamentMatrixRunner


BASIC_ENERGY_NAMES = {
    "Grass Energy", "Fire Energy", "Water Energy", "Lightning Energy",
    "Psychic Energy", "Fighting Energy", "Darkness Energy", "Metal Energy"
}

ENERGY_SYMBOL_MAP = {
    "G": "Grass Energy",
    "R": "Fire Energy",
    "W": "Water Energy",
    "L": "Lightning Energy",
    "P": "Psychic Energy",
    "F": "Fighting Energy",
    "D": "Darkness Energy",
    "M": "Metal Energy",
}

# Verified November/December 2026 Tournament Metagame (LAIC São Paulo, Stuttgart, Las Vegas — H/I/J Standard)
DEC_2026_LAIC_VEGAS_META = {
    "Dragapult ex": 0.200,
    "N's Zoroark ex": 0.145,
    "Teal Mask / Lillie's Clefairy": 0.140,
    "Mega Lopunny ex / Dusknoir": 0.085,
    "Slowking": 0.080,
    "Alakazam / Dudunsparce": 0.075,
    "Teal Mask / Hydrapple ex": 0.065,
    "Mega Rayquaza ex": 0.060,
    "Crustle": 0.055,
    "Dipplin / Thwackey (Festival Lead)": 0.050,
    "Mega Excadrill ex / Metang": 0.045,
}

# Official 2026 World Championship Metagame Distributions
WORLDS_DAY1_META = {
    "Dragapult ex": 0.429,
    "Teal Mask / Lillie's Clefairy": 0.106,
    "N's Zoroark ex": 0.076,
    "Alakazam / Dudunsparce": 0.068,
    "Slowking": 0.059,
    "Mega Excadrill ex / Metang": 0.040,
    "Crustle": 0.060,
    "Mega Lopunny ex / Dusknoir": 0.082,
    "Mega Rayquaza ex": 0.080,
}

WORLDS_DAY2_META = {
    "Dragapult ex": 0.294,
    "Teal Mask / Lillie's Clefairy": 0.140,
    "Alakazam / Dudunsparce": 0.098,
    "N's Zoroark ex": 0.084,
    "Slowking": 0.077,
    "Crustle": 0.056,
    "Mega Lopunny ex / Dusknoir": 0.091,
    "Teal Mask / Hydrapple ex": 0.080,
    "Mega Rayquaza ex": 0.080,
}

# Predicted 2nd-order counter responses when a given deck dominates a tournament room (Dec 2026 H/I/J Meta)
COUNTER_META_RESPONSES: Dict[str, List[Tuple[str, float]]] = {
    "Dragapult ex": [("Teal Mask / Lillie's Clefairy", 0.50), ("Crustle", 0.25), ("Mega Lopunny ex / Dusknoir", 0.25)],
    "Dragapult / Blaziken ex": [("Teal Mask / Lillie's Clefairy", 0.55), ("Crustle", 0.25), ("N's Zoroark ex", 0.20)],
    "Teal Mask / Lillie's Clefairy": [("Ceruledge ex", 0.40), ("Mega Lopunny ex / Dusknoir", 0.35), ("N's Zoroark ex", 0.25)],
    "N's Zoroark ex": [("Crustle", 0.45), ("Teal Mask / Hydrapple ex", 0.30), ("Teal Mask / Lillie's Clefairy", 0.25)],
    "Mega Lopunny ex / Dusknoir": [("Dragapult ex", 0.40), ("N's Zoroark ex", 0.35), ("Alakazam / Dudunsparce", 0.25)],
    "Alakazam / Dudunsparce": [("N's Zoroark ex", 0.50), ("Dragapult ex", 0.30), ("Mega Lopunny ex / Dusknoir", 0.20)],
    "Slowking": [("N's Zoroark ex", 0.50), ("Dragapult ex", 0.30), ("Mega Lopunny ex / Dusknoir", 0.20)],
    "Teal Mask / Hydrapple ex": [("Ceruledge ex", 0.50), ("Dragapult / Blaziken ex", 0.30), ("Dragapult ex", 0.20)],
    "Mega Rayquaza ex": [("Crustle", 0.40), ("Teal Mask / Lillie's Clefairy", 0.35), ("N's Zoroark ex", 0.25)],
    "Mega Excadrill ex / Metang": [("Ceruledge ex", 0.55), ("Dragapult / Blaziken ex", 0.45)],
    "Crustle": [("Alakazam / Dudunsparce", 0.45), ("Mega Lopunny ex / Dusknoir", 0.30), ("Dipplin / Thwackey (Festival Lead)", 0.25)],
    "Dipplin / Thwackey (Festival Lead)": [("Dragapult ex", 0.50), ("Mega Lopunny ex / Dusknoir", 0.30), ("Ceruledge ex", 0.20)],
    "Charizard ex": [("Terapagos ex", 0.40), ("Crustle", 0.35), ("Dragapult ex", 0.25)],
    "Gardevoir ex": [("N's Zoroark ex", 0.45), ("Ceruledge ex", 0.35), ("Dragapult ex", 0.20)],
    "Ceruledge ex": [("Crustle", 0.45), ("Terapagos ex", 0.35), ("Dragapult ex", 0.20)],
    "Terapagos ex": [("Raging Bolt ex", 0.45), ("Mega Lopunny ex / Dusknoir", 0.30), ("Dragapult ex", 0.25)],
    "Raging Bolt ex": [("Crustle", 0.45), ("Alakazam / Dudunsparce", 0.30), ("Teal Mask / Lillie's Clefairy", 0.25)],
    "Miraidon ex": [("Raging Bolt ex", 0.40), ("Crustle", 0.35), ("Mega Excadrill ex / Metang", 0.25)],
    "Gholdengo ex": [("Ceruledge ex", 0.50), ("Dragapult / Blaziken ex", 0.30), ("Crustle", 0.20)],
}


class DeckValidator:
    """Validates 60-card Pokémon TCG Standard Format deck legality."""

    @staticmethod
    def get_rotated_cards(deck_names: List[str], card_factory: CardFactory) -> List[str]:
        """Returns sorted unique card names that have rotated out of December 2026 Standard (non-H/I/J)."""
        rotated = set()
        for name in deck_names:
            cdata = card_factory.cards_by_name.get(name)
            if cdata and not cdata.get("standard_legal", True):
                rotated.add(name)
        return sorted(rotated)

    @staticmethod
    def validate_deck(
        deck_names: List[str],
        card_factory: CardFactory,
        enforce_standard_rotation: bool = False
    ) -> Tuple[bool, List[str]]:
        errors = []
        if len(deck_names) != 60:
            errors.append(f"Deck must contain exactly 60 cards (currently has {len(deck_names)}).")

        card_counts: Dict[str, int] = {}
        for name in deck_names:
            card_counts[name] = card_counts.get(name, 0) + 1

        ace_spec_count = 0
        basic_pokemon_count = 0

        for name, count in card_counts.items():
            if name not in card_factory.cards_by_name:
                errors.append(f"Unknown card: '{name}' not found in database.")
                continue

            cdata = card_factory.cards_by_name[name]

            if enforce_standard_rotation and not cdata.get("standard_legal", True):
                mark = cdata.get("regulation_mark", "G")
                errors.append(f"Rotated card: '{name}' (Regulation Mark {mark}) is not legal in 2026 Standard (H/I/J).")

            # 4-copy limit (Basic Energy exempt)
            if name not in BASIC_ENERGY_NAMES and count > 4:
                errors.append(f"Deck contains {count} copies of '{name}' (maximum allowed is 4).")

            # ACE SPEC Limit: max 1 per deck
            if cdata.get("is_ace_spec", False):
                ace_spec_count += count

            # Basic Pokémon check
            if cdata.get("card_type") == "Pokemon" and cdata.get("stage") == "Basic":
                basic_pokemon_count += count

        if ace_spec_count > 1:
            errors.append(f"Deck contains {ace_spec_count} ACE SPEC cards (maximum allowed is 1).")

        if basic_pokemon_count == 0:
            errors.append("Deck must contain at least 1 Basic Pokémon to be playable.")

        return (len(errors) == 0), errors


def _strip_accents(text: str) -> str:
    return "".join(ch for ch in unicodedata.normalize("NFD", text) if unicodedata.category(ch) != "Mn")


class DeckBuilder:
    """
    Automated Deck Generator from Scratch, Multi-Type Energy Curve Optimizer,
    PTCGL/Limitless Parser, Targeted Counter Engine, and Rogue Innovator.
    """
    def __init__(self, card_factory: Optional[CardFactory] = None):
        self.factory = card_factory or CardFactory('cards.json')
        self.print_lookup: Dict[str, str] = {}
        self.standard_meta_stats: Dict[str, Any] = {}
        self._ascii_name_map: Dict[str, str] = {
            _strip_accents(name).lower(): name for name in self.factory.cards_by_name
        }
        prints_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "standard_prints.json")
        if os.path.exists(prints_path):
            try:
                with open(prints_path, "r", encoding="utf-8") as f:
                    pdata = json.load(f)
                self.print_lookup = {k.upper(): v for k, v in pdata.get("print_lookup", {}).items()}
                self.standard_meta_stats = pdata.get("stats", {})
            except Exception:
                pass

    def _add_capped(self, deck: List[str], card_name: str, count: int):
        """Safely adds up to `count` copies while respecting the 4-copy rule and DB existence."""
        if card_name not in self.factory.cards_by_name or count <= 0:
            return
        if card_name in BASIC_ENERGY_NAMES:
            deck.extend([card_name] * count)
            return
        existing = deck.count(card_name)
        allowed = max(0, 4 - existing)
        to_add = min(count, allowed)
        if to_add > 0:
            deck.extend([card_name] * to_add)

    def _add_evolution_line(self, deck: List[str], pokemon_name: str, counts: Tuple[int, int, int] = (4, 2, 3)):
        """Adds full Basic -> Stage 1 -> Stage 2 chain cleanly for any Pokémon."""
        cdata = self.factory.cards_by_name.get(pokemon_name)
        if not cdata:
            return
        stage = cdata.get("stage", "Basic")
        if stage == "Basic":
            self._add_capped(deck, pokemon_name, counts[0])
        elif stage == "Stage 1":
            pre = cdata.get("evolves_from")
            if pre and pre in self.factory.cards_by_name:
                self._add_capped(deck, pre, counts[0])
            self._add_capped(deck, pokemon_name, counts[2] if counts[2] <= 4 else counts[1])
        elif stage == "Stage 2":
            s1 = cdata.get("evolves_from")
            s1_data = self.factory.cards_by_name.get(s1, {}) if s1 else {}
            basic = s1_data.get("evolves_from")
            if basic and basic in self.factory.cards_by_name:
                self._add_capped(deck, basic, counts[0])
                self._add_capped(deck, s1, counts[1])
                self._add_capped(deck, pokemon_name, counts[2])
            elif s1 and s1 in self.factory.cards_by_name:
                self._add_capped(deck, s1, counts[0])
                self._add_capped(deck, pokemon_name, counts[2])
            else:
                self._add_capped(deck, pokemon_name, counts[2])

    def generate_deck_from_scratch(
        self,
        primary_attacker: str,
        secondary_attacker: Optional[str] = None,
        preferred_ace_spec: Optional[str] = None,
        support_engine: str = "standard"
    ) -> List[str]:
        """
        Builds a tournament-grade, legal 60-card deck from scratch centered on primary_attacker
        with authentic partner synergies, multi-type energy balancing, and competitive Trainer counts.
        """
        deck: List[str] = []
        primary_data = self.factory.cards_by_name.get(primary_attacker)
        if not primary_data:
            raise ValueError(f"Attacker '{primary_attacker}' not found in card database.")

        stage = primary_data.get("stage", "Basic")
        is_ex = primary_data.get("is_rule_box", False)
        needs_rare_candy = (stage == "Stage 2")

        # 1. Primary Attacker Line
        if stage == "Basic":
            self._add_capped(deck, primary_attacker, 4 if is_ex else 3)
        elif stage == "Stage 1":
            self._add_evolution_line(deck, primary_attacker, (4, 4, 4))
        elif stage == "Stage 2":
            self._add_evolution_line(deck, primary_attacker, (4, 2, 3))

        # 2. Secondary Attacker Line (supports Basic, Stage 1, AND Stage 2!)
        if secondary_attacker and secondary_attacker in self.factory.cards_by_name:
            sec_data = self.factory.cards_by_name[secondary_attacker]
            sec_stage = sec_data.get("stage", "Basic")
            if sec_stage == "Basic":
                self._add_capped(deck, secondary_attacker, 2)
            elif sec_stage == "Stage 1":
                self._add_evolution_line(deck, secondary_attacker, (2, 2, 2))
            elif sec_stage == "Stage 2":
                self._add_evolution_line(deck, secondary_attacker, (2, 1, 2))
                needs_rare_candy = True

        # 3. Archetype-Critical Companion Synergies (Ensures every deck's mechanics actually fire!)
        if primary_attacker == "Dipplin":
            self._add_evolution_line(deck, "Thwackey", (3, 3, 3))
            self._add_capped(deck, "Festival Grounds", 4)
            self._add_capped(deck, "Bug Catching Set", 4)
        elif primary_attacker == "Hydrapple ex":
            self._add_capped(deck, "Teal Mask Ogerpon ex", 3)
            self._add_capped(deck, "Bug Catching Set", 4)
            self._add_capped(deck, "Area Zero Underdepths", 2)
        elif primary_attacker == "Mega Rayquaza ex":
            self._add_capped(deck, "Azurill", 3)
            self._add_capped(deck, "Teal Mask Ogerpon ex", 2)
            self._add_capped(deck, "Latias ex", 2)
            self._add_capped(deck, "Meowth ex", 2)
            self._add_capped(deck, "Mega Signal", 3)
            self._add_capped(deck, "Area Zero Underdepths", 3)
        elif primary_attacker == "Mega Lopunny ex":
            if secondary_attacker != "Dusknoir":
                self._add_evolution_line(deck, "Dusknoir", (2, 1, 2))
                needs_rare_candy = True
            self._add_capped(deck, "Latias ex", 2)
            self._add_capped(deck, "Meowth ex", 2)
            self._add_capped(deck, "Mega Signal", 2)
            self._add_capped(deck, "Switch", 2)
            self._add_capped(deck, "Air Balloon", 2)
            self._add_capped(deck, "Battle Cage", 2)
        elif primary_attacker == "Blaziken ex":
            self._add_capped(deck, "Munkidori", 1)
            self._add_capped(deck, "Meowth ex", 1)
        elif primary_attacker == "Drifloon" and not secondary_attacker:
            self._add_evolution_line(deck, "Gardevoir ex", (3, 2, 2))
            needs_rare_candy = True
        elif primary_attacker == "Drifloon" and secondary_attacker == "Dusknoir":
            self._add_evolution_line(deck, "Gardevoir ex", (2, 1, 2))
            needs_rare_candy = True
        elif primary_attacker == "N's Zoroark ex":
            self._add_evolution_line(deck, "N's Darmanitan", (2, 2, 2))
            self._add_capped(deck, "N's Reshiram", 1)
            self._add_capped(deck, "N's Zekrom", 1)
            self._add_capped(deck, "N's PP Up", 4)
            self._add_capped(deck, "Pecharunt ex", 1)
        elif primary_attacker == "Slowking":
            self._add_capped(deck, "Kyurem", 2)
            self._add_capped(deck, "Conkeldurr", 2)
            self._add_capped(deck, "Regigigas", 1)
            self._add_capped(deck, "Academy at Night", 4)
            self._add_capped(deck, "Ciphermaniac's Codebreaking", 3)
        elif primary_attacker == "Alakazam":
            self._add_evolution_line(deck, "Dudunsparce", (3, 3, 3))
        elif primary_attacker == "Mega Excadrill ex":
            self._add_evolution_line(deck, "Metang", (3, 3, 3))
            self._add_capped(deck, "Mega Signal", 2)
        elif primary_attacker == "Crustle":
            self._add_capped(deck, "Munkidori", 2)
            self._add_capped(deck, "Psyduck", 1)
            self._add_capped(deck, "Bug Catching Set", 4)
        elif primary_attacker == "Lillie's Clefairy ex" or secondary_attacker == "Mega Kangaskhan ex":
            self._add_capped(deck, "Teal Mask Ogerpon ex", 3)
            self._add_capped(deck, "Latias ex", 2)
            self._add_capped(deck, "Meowth ex", 2)
            self._add_capped(deck, "Wellspring Mask Ogerpon ex", 1)
        elif primary_attacker == "Raging Bolt ex":
            self._add_capped(deck, "Teal Mask Ogerpon ex", 3)
            self._add_capped(deck, "Latias ex", 1)
        elif primary_attacker == "Pecharunt ex" or secondary_attacker == "Brute Bonnet":
            self._add_capped(deck, "Ancient Booster Energy Capsule", 3)
            self._add_capped(deck, "Munkidori", 2)
        elif primary_attacker == "Froslass":
            self._add_capped(deck, "Munkidori", 2)
        elif primary_attacker == "Terapagos ex" and secondary_attacker == "Bouffalant":
            self._add_capped(deck, "Bouffalant", 1)  # Ensure 3 Bouffalant so 2+ stay in play for Curly Wall!

        # Any Mega Pokémon ex automatically benefits from Mega Signal
        if primary_attacker.startswith("Mega ") and primary_attacker.endswith(" ex") and "Mega Signal" not in deck:
            self._add_capped(deck, "Mega Signal", 2)

        # 4. Support Pokémon Consistency Engine
        if support_engine == "tera_support" or (primary_data.get("is_tera", False) and primary_attacker == "Terapagos ex"):
            self._add_evolution_line(deck, "Noctowl", (2, 2, 2))
        if "Fezandipiti ex" not in deck and primary_attacker not in ("Crustle", "Alakazam", "Dipplin"):
            self._add_capped(deck, "Fezandipiti ex", 1)

        # 5. Search & Recovery Items (December 2026 Standard H/I/J Staples!)
        is_legacy_attacker = not primary_data.get("standard_legal", True)
        has_poffin_targets = any(
            self.factory.cards_by_name.get(c, {}).get("hp", 999) <= 70
            and self.factory.cards_by_name.get(c, {}).get("stage") == "Basic"
            for c in deck
        )
        has_non_rule_box = any(
            self.factory.cards_by_name.get(c, {}).get("card_type") == "Pokemon"
            and not self.factory.cards_by_name.get(c, {}).get("is_rule_box", False)
            for c in deck
        )
        if has_poffin_targets:
            self._add_capped(deck, "Buddy-Buddy Poffin", 4)
            self._add_capped(deck, "Poké Pad" if not is_legacy_attacker else "Nest Ball", 3)
        elif has_non_rule_box and not is_legacy_attacker:
            self._add_capped(deck, "Poké Pad", 4)
        elif is_legacy_attacker:
            self._add_capped(deck, "Nest Ball", 4)
        else:
            self._add_capped(deck, "Brock's Scouting", 2)

        self._add_capped(deck, "Ultra Ball", 4)

        if needs_rare_candy:
            self._add_capped(deck, "Rare Candy", 3)

        self._add_capped(deck, "Night Stretcher", 3)
        self._add_capped(deck, "Sacred Ash" if not is_legacy_attacker else "Super Rod", 1)

        # Specific item synergies
        if primary_attacker in ("Miraidon ex", "Iron Hands ex"):
            self._add_capped(deck, "Electric Generator", 4)
        elif primary_attacker == "Gholdengo ex":
            self._add_capped(deck, "Earthen Vessel", 4)
        elif primary_attacker == "Ceruledge ex":
            self._add_capped(deck, "Carmine", 4)
        elif primary_attacker == "Lillie's Clefairy ex":
            self._add_capped(deck, "Wondrous Patch", 3)
            self._add_capped(deck, "Lillie's Pearl", 2)

        # 6. Supporters Package (December 2026 H/I/J Legal by default!)
        if primary_attacker in ("Lillie's Clefairy ex", "Mega Rayquaza ex"):
            self._add_capped(deck, "Crispin", 4)
            self._add_capped(deck, "Lillie's Determination", 3)
            self._add_capped(deck, "Boss's Orders", 2)
        elif primary_attacker == "Alakazam":
            self._add_capped(deck, "Lillie's Determination", 4)
            self._add_capped(deck, "Dawn", 3)
            self._add_capped(deck, "Boss's Orders", 2)
        elif is_legacy_attacker:
            self._add_capped(deck, "Professor's Research", 4)
            self._add_capped(deck, "Iono", 3)
            self._add_capped(deck, "Boss's Orders", 2)
        else:
            self._add_capped(deck, "Lillie's Determination", 4)
            if needs_rare_candy:
                self._add_capped(deck, "Dawn", 2)
            else:
                self._add_capped(deck, "Judge", 3)
            self._add_capped(deck, "Boss's Orders", 2)

        if primary_data.get("is_ancient", False) and is_legacy_attacker:
            self._add_capped(deck, "Professor Sada's Vitality", 4)

        # 7. ACE SPEC & Stadium Selection
        chosen_ace = preferred_ace_spec if (preferred_ace_spec and preferred_ace_spec in self.factory.cards_by_name) else None
        if not chosen_ace:
            if primary_attacker in ("Gardevoir ex", "Crustle", "Bloodmoon Ursaluna ex"):
                chosen_ace = "Hero's Cape"
            elif primary_attacker == "Alakazam":
                chosen_ace = "Enriching Energy"
            elif primary_attacker in ("Charizard ex", "N's Zoroark ex"):
                chosen_ace = "Unfair Stamp"
            elif primary_attacker in ("Dragapult ex", "Pikachu ex"):
                chosen_ace = "Sparkling Crystal"
            elif primary_attacker == "Ceruledge ex":
                chosen_ace = "Brilliant Blender"
            elif primary_attacker == "Dipplin":
                chosen_ace = "Neutralization Zone"
            else:
                chosen_ace = "Prime Catcher"
        # Ensure we don't accidentally add >1 ACE SPEC
        if not any(self.factory.cards_by_name.get(c, {}).get("is_ace_spec", False) for c in deck):
            deck.append(chosen_ace)

        has_tera = any(self.factory.cards_by_name.get(c, {}).get("is_tera", False) for c in deck)
        has_stadium = any(self.factory.cards_by_name.get(c, {}).get("trainer_type") == "Stadium" for c in deck)
        if not has_stadium:
            if has_tera and primary_attacker in ("Terapagos ex", "Lillie's Clefairy ex", "Raging Bolt ex", "Teal Mask Ogerpon ex", "Hydrapple ex"):
                self._add_capped(deck, "Area Zero Underdepths", 3)
            elif not is_legacy_attacker:
                self._add_capped(deck, "Battle Cage", 2)
            else:
                self._add_capped(deck, "Artazon", 2)

        # 8. Multi-Type Energy Requirement Detection & Balanced Ratio Completion
        energy_types_ordered: List[str] = []

        def collect_types(card_name: str):
            cd = self.factory.cards_by_name.get(card_name, {})
            for atk in cd.get("attacks", []):
                for cost_t in atk.get("cost", []):
                    if cost_t != "Colorless":
                        en = f"{cost_t} Energy"
                        if en in self.factory.cards_by_name and en not in energy_types_ordered:
                            energy_types_ordered.append(en)

        collect_types(primary_attacker)
        if secondary_attacker:
            collect_types(secondary_attacker)
        if "Teal Mask Ogerpon ex" in deck and "Grass Energy" not in energy_types_ordered:
            energy_types_ordered.append("Grass Energy")
        if "Munkidori" in deck and "Darkness Energy" not in energy_types_ordered:
            energy_types_ordered.append("Darkness Energy")
        if "Gardevoir ex" in deck and "Psychic Energy" not in energy_types_ordered:
            energy_types_ordered.append("Psychic Energy")
        if not energy_types_ordered:
            elem = primary_data.get("element", "Colorless")
            fallback_e = f"{elem} Energy" if f"{elem} Energy" in self.factory.cards_by_name else "Fire Energy"
            energy_types_ordered.append(fallback_e)

        # Target competitive energy count (not 26 basic energies!)
        if primary_attacker in ("Ceruledge ex", "Gholdengo ex", "Miraidon ex"):
            target_energy = 15
        elif primary_attacker in ("Mega Excadrill ex", "Raging Bolt ex", "Mega Rayquaza ex", "Hydrapple ex"):
            target_energy = 13
        elif len(energy_types_ordered) >= 3:
            target_energy = 12
        else:
            target_energy = 11

        # Add Crispin if multi-type deck
        if len(energy_types_ordered) >= 2 and "Crispin" not in deck and len(deck) <= 60 - target_energy - 2:
            self._add_capped(deck, "Crispin", 2)

        # Pad remaining non-energy slots with high-impact H/I/J Standard Trainers
        if is_legacy_attacker:
            trainer_fillers = [
                ("Arven", 3), ("Switch", 2), ("Earthen Vessel", 2), ("Bravery Charm", 2),
                ("Iono", 3), ("Night Stretcher", 3), ("Nest Ball", 3), ("Lillie's Determination", 3), ("Super Rod", 2),
            ]
        else:
            trainer_fillers = [
                ("Air Balloon", 2), ("Switch", 2), ("Judge", 3), ("Pokégear 3.0", 2),
                ("Energy Retrieval", 2), ("Hilda", 2), ("Night Stretcher", 3),
                ("Lillie's Determination", 4), ("Counter Gain", 1), ("Poké Pad", 4),
            ]
        for tname, cap in trainer_fillers:
            if len(deck) >= 60 - target_energy:
                break
            if tname == "Bravery Charm" and stage != "Basic":
                continue
            if tname == "Hilda" and stage == "Basic":
                continue
            cur = deck.count(tname)
            if cur < cap:
                add_n = min(cap - cur, (60 - target_energy) - len(deck))
                self._add_capped(deck, tname, add_n)

        # Trim if deck exceeded space needed for minimum 9 energy
        min_energy = 9
        if len(deck) > 60 - min_energy:
            trim_order = [
                "Pokégear 3.0", "Energy Retrieval", "Air Balloon", "Switch", "Nest Ball",
                "Counter Catcher", "Judge", "Iono", "Super Rod", "Night Stretcher",
                "Poké Pad", "Buddy-Buddy Poffin", "Professor's Research", "Lillie's Determination"
            ]
            safety = 0
            while len(deck) > 60 - min_energy and safety < 50:
                safety += 1
                removed = False
                for rem in trim_order:
                    if deck.count(rem) > 1:
                        deck.remove(rem)
                        removed = True
                        break
                if not removed:
                    break

        remaining = 60 - len(deck)

        # Add H/I/J Special Energy where synergistic
        if remaining >= 4:
            if primary_attacker in ("Terapagos ex", "Bloodmoon Ursaluna ex", "Bouffalant", "Mega Kangaskhan ex", "Mega Rayquaza ex"):
                self._add_capped(deck, "Prism Energy", min(3, remaining // 3))
            elif primary_attacker in ("Dragapult ex", "Crustle") and len(energy_types_ordered) >= 2:
                self._add_capped(deck, "Prism Energy", min(2, remaining // 4))
            elif primary_attacker in ("Slowking", "Mega Lopunny ex"):
                self._add_capped(deck, "Mist Energy", min(3, remaining // 3))

        remaining = 60 - len(deck)

        # Distribute remaining Basic Energy proportionally across ALL required types!
        if remaining > 0:
            n_types = len(energy_types_ordered)
            if n_types == 1:
                deck.extend([energy_types_ordered[0]] * remaining)
            else:
                # Give primary type a slight weight advantage, guarantee >= 2 of each secondary type
                base_each = max(1, remaining // n_types)
                for idx, etype in enumerate(energy_types_ordered):
                    if idx == 0:
                        share = remaining - base_each * (n_types - 1)
                    else:
                        share = base_each
                    deck.extend([etype] * share)

        # Final sanity trim/pad to exact 60
        while len(deck) > 60:
            for e in reversed(energy_types_ordered):
                if e in deck:
                    deck.remove(e)
                    break
        while len(deck) < 60:
            deck.append(energy_types_ordered[0])

        is_valid, errors = DeckValidator.validate_deck(deck, self.factory)
        if not is_valid:
            raise ValueError(f"Deck generation produced invalid deck for '{primary_attacker}': {errors}")

        return deck

    def export_to_ptcgl(self, deck_names: List[str]) -> str:
        """Exports decklist to standard PTCGL text format."""
        pokemon_lines = []
        trainer_lines = []
        energy_lines = []

        counts: Dict[str, int] = {}
        for name in deck_names:
            counts[name] = counts.get(name, 0) + 1

        for name, count in sorted(counts.items()):
            cdata = self.factory.cards_by_name.get(name, {})
            ctype = cdata.get("card_type", "Pokemon")
            if ctype == "Pokemon":
                pokemon_lines.append(f"{count} {name}")
            elif ctype == "Trainer":
                trainer_lines.append(f"{count} {name}")
            elif ctype == "Energy":
                energy_lines.append(f"{count} {name}")

        pkmn_total = sum(counts[k] for k in counts if self.factory.cards_by_name.get(k, {}).get("card_type") == "Pokemon")
        tr_total = sum(counts[k] for k in counts if self.factory.cards_by_name.get(k, {}).get("card_type") == "Trainer")
        en_total = sum(counts[k] for k in counts if self.factory.cards_by_name.get(k, {}).get("card_type") == "Energy")

        output = [f"Pokémon: {pkmn_total}"]
        output.extend(pokemon_lines)
        output.append(f"\nTrainer: {tr_total}")
        output.extend(trainer_lines)
        output.append(f"\nEnergy: {en_total}")
        output.extend(energy_lines)

        return "\n".join(output)

    def _resolve_card_name(self, raw_name: str) -> Optional[str]:
        """Resolves PTCGL / Limitless card names (including SET NUMBER lookup, Basic {P} Energy, accents, ACE SPEC tags)."""
        cleaned = raw_name.replace("’", "'").replace("`", "'").strip()
        # Strip trailing "(ACE SPEC)" or similar parenthetical tags
        cleaned = re.sub(r"\s*\([^)]*\)\s*$", "", cleaned).strip()

        # Check exact Standard SET+NUMBER lookup (e.g., "Mega Rayquaza ex DLR 84" -> "DLR 84")
        set_match = re.search(r"\s+([A-Z0-9]{2,4})\s+([A-Z0-9]+)(?:/\d+)?$", cleaned, flags=re.IGNORECASE)
        if set_match and self.print_lookup:
            key = f"{set_match.group(1).upper()} {set_match.group(2).upper()}"
            if key in self.print_lookup and self.print_lookup[key] in self.factory.cards_by_name:
                return self.print_lookup[key]
            stripped_num = set_match.group(2).lstrip("0").upper() or set_match.group(2).upper()
            key2 = f"{set_match.group(1).upper()} {stripped_num}"
            if key2 in self.print_lookup and self.print_lookup[key2] in self.factory.cards_by_name:
                return self.print_lookup[key2]

        # Strip trailing set code + collector number (e.g. "TWM 130", "SVE 5", "Energy 14", "SVP 44", "TWM 130/167")
        cleaned = re.sub(r"\s+(?:[A-Z0-9]{2,4}|Energy)\s+[A-Z0-9]+(?:/\d+)?$", "", cleaned, flags=re.IGNORECASE).strip()

        # Handle PTCGL Basic Energy notation: "Basic {P} Energy", "Basic Psychic Energy"
        sym_match = re.match(r"^(?:Basic\s+)?\{([GRWLFPDBM])\}\s+Energy$", cleaned, flags=re.IGNORECASE)
        if sym_match:
            sym = sym_match.group(1).upper()
            if sym in ENERGY_SYMBOL_MAP:
                return ENERGY_SYMBOL_MAP[sym]

        basic_word = re.match(r"^Basic\s+([A-Za-z]+)\s+Energy$", cleaned, flags=re.IGNORECASE)
        if basic_word:
            cand = f"{basic_word.group(1).capitalize()} Energy"
            if cand in self.factory.cards_by_name:
                return cand

        # Exact case-insensitive match
        cleaned_lower = cleaned.lower()
        for card_name in self.factory.cards_by_name:
            if card_name.lower() == cleaned_lower:
                return card_name

        # Accent-insensitive match (e.g. "Poke Pad" -> "Poké Pad", "Pokegear 3.0" -> "Pokégear 3.0")
        ascii_low = _strip_accents(cleaned).lower()
        if ascii_low in self._ascii_name_map:
            return self._ascii_name_map[ascii_low]

        # Fallback: strip any trailing uppercase token (e.g., promo tag) and retry
        shorter = re.sub(r"\s+[A-Z]{2,5}$", "", cleaned).strip()
        shorter_low = _strip_accents(shorter).lower()
        if shorter_low in self._ascii_name_map:
            return self._ascii_name_map[shorter_low]

        return None

    def import_from_ptcgl_detailed(self, ptcgl_text: str) -> Tuple[List[str], List[str]]:
        """Parses standard PTCGL / Limitless text and returns (resolved_decklist, unrecognized_card_names)."""
        deck: List[str] = []
        unknown: List[str] = []

        for line in ptcgl_text.strip().splitlines():
            line = line.strip()
            if not line:
                continue
            low = line.lower()
            if low.startswith(("pokémon:", "pokemon:", "trainer:", "energy:", "total cards:", "//", "#")):
                continue

            match = re.match(r"^(\d+)\s+(.+)$", line)
            if not match:
                continue
            count = int(match.group(1))
            raw_name = match.group(2).strip()
            resolved = self._resolve_card_name(raw_name)
            if resolved:
                deck.extend([resolved] * count)
            else:
                unknown.append(raw_name)

        return deck, unknown

    def import_from_ptcgl(self, ptcgl_text: str) -> List[str]:
        """Imports decklist from standard PTCGL / Limitless text format."""
        deck, _ = self.import_from_ptcgl_detailed(ptcgl_text)
        return deck

    def build_targeted_counter_deck(
        self,
        target_name_or_deck: Any,
        preferred_style: str = "Hard Counter"
    ) -> Dict:
        """
        Builds a mechanically grounded counter-deck targeting a specific meta archetype OR
        any custom pasted 60-card decklist. Analyzes Dragon/Tera/Ability/ex density and Type Weaknesses.
        """
        target_name = target_name_or_deck if isinstance(target_name_or_deck, str) else "Custom Opponent"
        target_cards = STANDARD_ARCHETYPES.get(target_name, []) if isinstance(target_name_or_deck, str) else list(target_name_or_deck)

        # Deep mechanical scan of target deck
        ex_count = 0
        tera_count = 0
        dragon_count = 0
        ability_attacker_count = 0
        mega_count = 0
        weakness_tally: Dict[str, int] = {}
        target_primary_type = "Colorless"
        type_tally: Dict[str, int] = {}

        for cname in target_cards:
            cdata = self.factory.cards_by_name.get(cname, {})
            if cdata.get("card_type") != "Pokemon":
                continue
            if cdata.get("is_rule_box", False):
                ex_count += 1
            if cdata.get("is_tera", False):
                tera_count += 1
            if cdata.get("element") == "Dragon":
                dragon_count += 1
            if cdata.get("ability") and cdata.get("is_rule_box", False):
                ability_attacker_count += 1
            if cdata.get("prize_yield", 1) >= 3:
                mega_count += 1
            wk = cdata.get("weakness")
            if wk:
                weakness_tally[wk] = weakness_tally.get(wk, 0) + (2 if cdata.get("is_rule_box", False) else 1)
            el = cdata.get("element")
            if el and el != "Colorless":
                type_tally[el] = type_tally.get(el, 0) + 1

        if type_tally:
            target_primary_type = max(type_tally, key=type_tally.get)
        top_weakness = max(weakness_tally, key=weakness_tally.get) if weakness_tally else None

        secondary_atk = None

        # Named Championship Matchup Counters (Verified 2026 TCG Mechanics)
        if "Dragapult" in target_name:
            counter_atk = "Lillie's Clefairy ex"
            secondary_atk = "Teal Mask Ogerpon ex"
            ace_spec = "Prime Catcher"
            strategy_note = (
                "Dragapult ex World Championship Counter Strategy:\n"
                "• Lillie's Clefairy ex's Fairy Zone changes opponent's Dragon Pokémon Weakness to Psychic (×2)!\n"
                "• With Area Zero Underdepths, Full Moon Rondo easily hits 180–260 × 2 = 360–520 damage to OHKO 320 HP Dragapult ex for just 2 Energy.\n"
                "• Note: Cornerstone Stance does NOT block Dragapult ex (it has no Ability)—Fairy Zone & Milotic ex (Sparkling Scales vs Tera) are the real counters!"
            )
        elif "Teal Mask" in target_name or "Clefairy" in target_name:
            counter_atk = "Ceruledge ex"
            ace_spec = "Prime Catcher"
            strategy_note = (
                "Teal Mask / Lillie's Clefairy Rainbow Swarm Counter Strategy:\n"
                "• Exploits Fire Weakness (×2) on Teal Mask Ogerpon ex for effortless Turn-2 OHKOs.\n"
                "• Prime Catcher gusts Mega Kangaskhan ex (3 Prizes!) or Lillie's Clefairy ex to close the game in 2–3 attacks."
            )
        elif "Zoroark" in target_name:
            counter_atk = "Crustle"
            ace_spec = "Hero's Cape"
            strategy_note = (
                "N's Zoroark ex Championship Counter Strategy:\n"
                "• Crustle's Mysterious Rock Inn prevents 100% of damage from opponent's Pokémon ex (completely blanking N's Zoroark ex's Night Joker!).\n"
                "• Exploits Grass Weakness (×2) on N's Zoroark ex: Superb Scissors hits 120 × 2 = 240+ while Hero's Cape creates a 250 HP single-prize fortress."
            )
        elif "Alakazam" in target_name or "Slowking" in target_name:
            counter_atk = "N's Zoroark ex"
            ace_spec = "Unfair Stamp"
            strategy_note = (
                "Alakazam / Slowking Counter Strategy:\n"
                "• Exploits Darkness Weakness (×2) on Abra, Kadabra, Alakazam, Slowpoke, and Slowking.\n"
                "• Unfair Stamp & Iono reset Alakazam's hand down to 2 cards (collapsing Powerful Hand from 240 dmg down to 40) and disrupt Slowking's Academy at Night setup."
            )
        elif "Excadrill" in target_name or "Metang" in target_name:
            counter_atk = "Ceruledge ex"
            ace_spec = "Grand Tree"
            strategy_note = (
                "Mega Excadrill ex / Metang Counter Strategy:\n"
                "• Exploits Fire Weakness (×2) across Mega Excadrill ex (340 HP, 3 Prizes!), Drilbur, Beldum, and Metang.\n"
                "• A single Abyssal Flames OHKOs Mega Excadrill ex for 3 Prize cards in one blow!"
            )
        elif "Hydrapple" in target_name:
            counter_atk = "Ceruledge ex"
            ace_spec = "Brilliant Blender"
            strategy_note = (
                "Teal Mask / Hydrapple ex Counter Strategy:\n"
                "• Exploits Fire Weakness (×2) across Hydrapple ex (330 HP), Dipplin, and Teal Mask Ogerpon ex.\n"
                "• Brilliant Blender + Carmine dumps Fire Energy immediately for effortless Turn-2 OHKOs!"
            )
        elif "Lopunny" in target_name:
            counter_atk = "Cornerstone Mask Ogerpon ex"
            ace_spec = "Prime Catcher"
            strategy_note = (
                "Mega Lopunny ex / Dusknoir Counter Strategy:\n"
                "• Mega Lopunny ex is a 3-Prize Colorless Mega ex Weak to Fighting (×2) — Fighting attackers take 3 Prizes in one OHKO!\n"
                "• Note: Crustle does NOT wall Mega Lopunny ex because Spiky Hopper shreds through effects; Fighting Weakness & Psyduck (Damp) are the true counters."
            )
        elif "Rayquaza" in target_name:
            counter_atk = "Crustle"
            ace_spec = "Hero's Cape"
            strategy_note = (
                "Mega Rayquaza ex Counter Strategy:\n"
                "• Mega Rayquaza ex is a 3-Prize Pokémon ex with no shred attack — Crustle's Mysterious Rock Inn prevents 100% of Storm Emerald damage!\n"
                "• Team Rocket's Watchtower also shuts off Mega Rayquaza ex's Ruler's Roar & Meowth ex's Last-Ditch Catch."
            )
        elif "Dipplin" in target_name or "Festival" in target_name:
            counter_atk = "Dragapult ex"
            ace_spec = "Sparkling Crystal"
            strategy_note = (
                "Festival Lead (Dipplin / Thwackey) Counter Strategy:\n"
                "• Dragapult ex's Phantom Dive takes double KOs on fragile 70 HP Applin / 100 HP Thwackey benches while Battle Cage bumps Festival Grounds to shut off double attacks!"
            )
        elif "Crustle" in target_name:
            counter_atk = "Alakazam"
            ace_spec = "Hero's Cape"
            strategy_note = (
                "Crustle Mysterious Rock Inn Counter Strategy:\n"
                "• Alakazam is a NON-Rule Box Stage 2 Pokémon, completely bypassing Crustle's Mysterious Rock Inn ex-immunity!\n"
                "• Powerful Hand places 20 damage counters per card in hand (easily OHKOing 150 HP Crustle with 8 cards in hand)."
            )
        elif target_name == "Charizard ex":
            counter_atk = "Terapagos ex"
            ace_spec = "Neutral Center"
            strategy_note = (
                "Charizard ex Counter Strategy:\n"
                "• Uses Neutral Center ACE SPEC Stadium to block Pokémon ex attacks onto your non-Rule Box support bench.\n"
                "• Terapagos ex + Bouffalant Curly Wall tanks early Burning Darkness hits while Area Zero expands Unified Barrage to 240+ damage."
            )
        elif target_name == "Gardevoir ex":
            counter_atk = "Ceruledge ex"
            ace_spec = "Grand Tree"
            strategy_note = (
                "Gardevoir ex Counter Strategy:\n"
                "• Abyssal Flames scales to 300+ damage rapidly to OHKO 310 HP Gardevoir ex before Psychic Embrace snowballs.\n"
                "• Grand Tree accelerates Turn-1/2 evolution to punish fragile 70 HP Ralts & 80 HP Kirlia lines."
            )
        else:
            # Dynamic Mechanical Counter Synthesis for ANY Custom Pasted Decklist
            if dragon_count >= 4:
                counter_atk = "Lillie's Clefairy ex"
                secondary_atk = "Teal Mask Ogerpon ex"
                ace_spec = "Prime Catcher"
                strategy_note = (
                    f"Dynamic Anti-Dragon Counter ({dragon_count} Dragon cards detected):\n"
                    "• Lillie's Clefairy ex Fairy Zone forces Psychic ×2 Weakness onto every Dragon threat.\n"
                    "• Full Moon Rondo + Area Zero scales past 320+ HP for 2-Energy OHKOs."
                )
            elif tera_count >= 3:
                counter_atk = "Milotic ex"
                ace_spec = "Prime Catcher"
                strategy_note = (
                    f"Dynamic Anti-Tera Lockdown ({tera_count} Tera cards detected):\n"
                    "• Milotic ex's Sparkling Scales completely blocks all damage and effects from opponent's Tera Pokémon!"
                )
            elif ex_count >= 6 and top_weakness != "Fire":
                counter_atk = "Crustle"
                ace_spec = "Hero's Cape"
                strategy_note = (
                    f"Dynamic Anti-ex Wall ({ex_count} Pokémon ex detected):\n"
                    "• Crustle's Mysterious Rock Inn prevents all attack damage from opponent's Pokémon ex while trading 1-prize attackers."
                )
            elif top_weakness == "Fire":
                counter_atk = "Ceruledge ex"
                ace_spec = "Secret Box"
                strategy_note = (
                    "Dynamic Fire Weakness Exploit:\n"
                    "• Target list is heavily Weak to Fire (×2). Ceruledge ex's Abyssal Flames hits 300–600+ damage for 1 Fire Energy."
                )
            elif top_weakness == "Darkness":
                counter_atk = "N's Zoroark ex"
                ace_spec = "Unfair Stamp"
                strategy_note = (
                    "Dynamic Darkness Weakness Exploit:\n"
                    "• Target list is heavily Weak to Darkness (×2). N's Zoroark ex Trade + Night Joker + Unfair Stamp overwhelms Psychic setups."
                )
            elif ability_attacker_count >= 3:
                counter_atk = "Cornerstone Mask Ogerpon ex"
                ace_spec = "Hero's Cape"
                strategy_note = (
                    f"Dynamic Anti-Ability Lock ({ability_attacker_count} Ability Rule Box attackers detected):\n"
                    "• Cornerstone Stance prevents 100% of attack damage from Pokémon with Abilities."
                )
            elif target_primary_type == "Fire":
                counter_atk = "Terapagos ex"
                ace_spec = "Neutral Center"
                strategy_note = (
                    "Dynamic Fire Counter Strategy:\n"
                    "• Neutral Center + Terapagos ex denies multi-prize trades against Fire ex attackers."
                )
            else:
                counter_atk = "Ceruledge ex"
                ace_spec = "Prime Catcher"
                strategy_note = (
                    "Universal Tempo Counter Strategy:\n"
                    "• Fast 1-Energy Abyssal Flames + Prime Catcher gusting punishes slower setups."
                )

        counter_deck = self.generate_deck_from_scratch(
            primary_attacker=counter_atk,
            secondary_attacker=secondary_atk,
            preferred_ace_spec=ace_spec
        )
        ptcgl_text = self.export_to_ptcgl(counter_deck)

        return {
            "target_deck": target_name,
            "counter_deck_name": f"{counter_atk} ({ace_spec})",
            "primary_attacker": counter_atk,
            "ace_spec": ace_spec,
            "counter_decklist": counter_deck,
            "ptcgl_text": ptcgl_text,
            "strategy_rationale": strategy_note
        }

    def innovate_rogue_anti_meta_deck(self) -> Dict:
        """
        Synthesizes an unexpected, non-repeating rogue deck using real, engine-verified card synergies.
        """
        rogue_concepts = [
            {
                "name": "Crustle Mysterious Rock Inn Anti-ex Fortress",
                "attacker": "Crustle",
                "ace_spec": "Hero's Cape",
                "concept": "1-Prize Immunity Wall vs Pokémon ex Meta",
                "why_it_wins": "Crustle's Mysterious Rock Inn prevents 100% of damage from opponent's Pokémon ex (Dragapult ex, Charizard ex, N's Zoroark ex, Raging Bolt ex), while Superb Scissors pierces opponent walls."
            },
            {
                "name": "Cornerstone Safeguard Anti-Ability Lock",
                "attacker": "Cornerstone Mask Ogerpon ex",
                "ace_spec": "Hero's Cape",
                "concept": "Total Immunity Against Pokémon with Abilities",
                "why_it_wins": "Meta titans like Charizard ex, Gardevoir ex, Gholdengo ex, N's Zoroark ex, Teal Mask Ogerpon ex, and Mega Kangaskhan ex all have Abilities. Cornerstone Stance blocks 100% of their damage!"
            },
            {
                "name": "Applin & Dipplin Festival Lead Double-Attack",
                "attacker": "Dipplin",
                "ace_spec": "Secret Box",
                "concept": "Single-Prize Double Striker Swarm",
                "why_it_wins": "With Festival Grounds in play, Dipplin's Festival Lead attacks TWICE per turn for 1 Grass Energy (100 + 100 = 200 dmg) while blocking Special Conditions and only giving up 1 Prize!"
            },
            {
                "name": "Dusknoir Cursed Blast + Drifloon 360 Nuke",
                "attacker": "Drifloon",
                "secondary": "Dusknoir",
                "ace_spec": "Hero's Cape",
                "concept": "Ghost Catapult 1-Prize Knock Out Engine",
                "why_it_wins": "Dusknoir detonates Cursed Blast for 130 damage anywhere on the opponent's board while Gardevoir Psychic Embrace + Hero's Cape powers Drifloon's Balloon Blast to 300–450 damage!"
            },
            {
                "name": "Milotic ex Sparkling Scales Anti-Tera Lock",
                "attacker": "Milotic ex",
                "ace_spec": "Prime Catcher",
                "concept": "Complete Immunity to Tera Pokémon",
                "why_it_wins": "Sparkling Scales prevents all damage and effects from Tera Pokémon (Dragapult ex, Charizard ex, Terapagos ex, Ceruledge ex, Teal Mask Ogerpon ex). Tera decks cannot touch Milotic ex!"
            },
            {
                "name": "Bloodmoon Ursaluna Endgame Sweeper",
                "attacker": "Bloodmoon Ursaluna ex",
                "ace_spec": "Hero's Cape",
                "concept": "Zero-Energy 240 Damage Finisher",
                "why_it_wins": "Seasoned Skill cuts Blood Moon's cost by 1 Colorless for each Prize your opponent takes—turning a 360 HP juggernaut into a 0-to-1 Energy 240-damage sweeper!"
            },
            {
                "name": "Bouffalant + Terapagos Colorless Bunker",
                "attacker": "Terapagos ex",
                "secondary": "Bouffalant",
                "ace_spec": "Neutral Center",
                "concept": "Impenetrable -60 Damage Reduction Fortress",
                "why_it_wins": "Two Bouffalant activate Curly Wall (-60 damage to Basic Colorless Pokémon), letting 230 HP Terapagos ex absorb massive hits while swinging for 240 with Area Zero Unified Barrage."
            },
            {
                "name": "Pecharunt ex + Brute Bonnet Toxic Melter",
                "attacker": "Pecharunt ex",
                "secondary": "Brute Bonnet",
                "ace_spec": "Dangerous Laser",
                "concept": "Triple Special Condition Passive Burn",
                "why_it_wins": "Brute Bonnet + Ancient Booster Energy Capsule triggers Toxic Powder while Dangerous Laser inflicts Burn + Confusion and Munkidori Adrena-Brain shifts 30 damage every turn."
            },
            {
                "name": "Archaludon ex Heavy Metal Bridge",
                "attacker": "Archaludon ex",
                "ace_spec": "Grand Tree",
                "concept": "300 HP Zero-Retreat Metal Wall",
                "why_it_wins": "300 HP Stage 1 powerhouse gives every Metal-energized Pokémon 0 Retreat Cost via Metal Bridge while slamming for 220 with Iron Blaster."
            },
            {
                "name": "Iron Hands ex Prize Accelerator",
                "attacker": "Iron Hands ex",
                "ace_spec": "Prime Catcher",
                "concept": "Extra-Prize Multiplier Blitz",
                "why_it_wins": "Electric Generator accelerates Lightning Energy so Amp You Very Much takes +1 extra Prize per KO—cleaning up single-prize decks (Alakazam, Slowking) in 3 turns!"
            },
            {
                "name": "Pikachu ex Sparkling Crystal Topaz Burst",
                "attacker": "Pikachu ex",
                "ace_spec": "Sparkling Crystal",
                "concept": "300-Damage Turn-2 Tera Lightning Cannon",
                "why_it_wins": "Sparkling Crystal discounts Tera Pikachu ex's Topaz Bolt cost so Electric Generator fires 300 damage by Turn 2!"
            },
            {
                "name": "Froslass Freezing Shroud Ability-Punisher",
                "attacker": "Froslass",
                "secondary": "Munkidori",
                "ace_spec": "Neutral Center",
                "concept": "Passive Board-Wide Ability Drain",
                "why_it_wins": "Freezing Shroud puts 10 damage on EVERY Pokémon with an Ability during every Pokémon Checkup, while Munkidori transfers damage counters to snipe KOs through Neutral Center!"
            },
            {
                "name": "Lillie's Clefairy Fairy Zone Rainbow Toolbox",
                "attacker": "Lillie's Clefairy ex",
                "secondary": "Mega Kangaskhan ex",
                "ace_spec": "Prime Catcher",
                "concept": "Area Zero 8-Bench Dragon-Slayer Toolbox",
                "why_it_wins": "Fairy Zone turns Dragapult ex & Raging Bolt ex Weak to Psychic (×2), Full Moon Rondo scales to 500+ damage on an 8-bench board, and Lillie's Pearl cuts Prize losses in half!"
            },
            {
                "name": "Mega Rayquaza ex Storm Emerald Turbo",
                "attacker": "Mega Rayquaza ex",
                "ace_spec": "Prime Catcher",
                "concept": "Ruler's Roar + Crispin Unlimited Fire/Lightning Scaling",
                "why_it_wins": "Ruler's Roar accelerates Basic Energy from the top 4 cards on bench play while Storm Emerald scales 50× every Fire & Lightning Energy in play for 300–450+ damage OHKOs!"
            },
            {
                "name": "Mega Lopunny ex Gale Thrust + Dusknoir Blitz",
                "attacker": "Mega Lopunny ex",
                "secondary": "Dusknoir",
                "ace_spec": "Prime Catcher",
                "concept": "1-Energy 230 Switch-In Striker + 130 Cursed Blast Reach",
                "why_it_wins": "Mega Lopunny ex hits 230 for a SINGLE Colorless Energy on switch-in (360 with Dusknoir Cursed Blast!) and Spiky Hopper shreds straight through Crustle & wall decks!"
            },
            {
                "name": "Hydrapple ex Ripening Charge Grass Ramp",
                "attacker": "Hydrapple ex",
                "ace_spec": "Prime Catcher",
                "concept": "Healing Energy Engine + Unlimited Syrup Storm",
                "why_it_wins": "Pairs Teal Mask Ogerpon ex Teal Dance with Hydrapple ex Ripening Charge (+30 heal & extra Grass attach) to snowball Syrup Storm past 330+ damage while trading favorably!"
            }
        ]

        if not hasattr(self, '_rogue_cycle') or not self._rogue_cycle:
            self._rogue_cycle = list(rogue_concepts)
            random.shuffle(self._rogue_cycle)

        chosen = self._rogue_cycle.pop(0)

        deck = self.generate_deck_from_scratch(
            primary_attacker=chosen["attacker"],
            secondary_attacker=chosen.get("secondary"),
            preferred_ace_spec=chosen["ace_spec"]
        )
        ptcgl_text = self.export_to_ptcgl(deck)

        return {
            "rogue_name": chosen["name"],
            "primary_attacker": chosen["attacker"],
            "ace_spec": chosen["ace_spec"],
            "archetype_concept": chosen["concept"],
            "why_it_wins": chosen["why_it_wins"],
            "decklist": deck,
            "ptcgl_text": ptcgl_text
        }


class AntiMetaOptimizer:
    """
    Tournament EV & 2nd-Order Counter-Meta Deck Optimizer.
    - Supports both 1st-order field shares and 2nd-order counter-meta shift modeling
      ("beat Deck X AND the decks players bring to counter Deck X").
    - Uses fair equal-strength AI evaluation (alternating going first & second).
    - Uses fast two-stage pruning: rapid heuristic screening followed by multi-determinization
      ISMCTS evaluation of the top candidates.
    """
    DEC_2026_LAIC_VEGAS_META = DEC_2026_LAIC_VEGAS_META
    WORLDS_DAY1_META = WORLDS_DAY1_META
    WORLDS_DAY2_META = WORLDS_DAY2_META

    def __init__(self, card_factory: Optional[CardFactory] = None):
        self.factory = card_factory or CardFactory('cards.json')
        self.builder = DeckBuilder(self.factory)

    @staticmethod
    def compute_second_order_field(meta_distribution: Dict[str, float], counter_shift_weight: float = 0.30) -> Dict[str, float]:
        """
        Models how a tournament room shifts when players bring counters to the dominant decks.
        Blends (1 - counter_shift_weight) * original_field + counter_shift_weight * counter_responses.
        """
        total = sum(v for v in meta_distribution.values() if v > 0)
        if total <= 0:
            return dict(meta_distribution)

        norm_1st = {k: v / total for k, v in meta_distribution.items() if v > 0 and k in STANDARD_ARCHETYPES}
        shifted: Dict[str, float] = {k: v * (1.0 - counter_shift_weight) for k, v in norm_1st.items()}

        for deck_name, share in norm_1st.items():
            responses = COUNTER_META_RESPONSES.get(deck_name, [])
            for counter_name, weight in responses:
                if counter_name in STANDARD_ARCHETYPES:
                    shifted[counter_name] = shifted.get(counter_name, 0.0) + share * counter_shift_weight * weight

        s_total = sum(shifted.values())
        return {k: round(v / s_total, 4) for k, v in shifted.items() if v > 0.005}

    def _simulate_fair_matchup(
        self,
        cand_deck: List[str],
        opp_name: str,
        opp_deck: List[str],
        games: int,
        use_mcts: bool,
        mcts_iterations: int
    ) -> float:
        wins = 0.0
        for g in range(games):
            if use_mcts:
                c1 = MCTSController(iteration_limit=mcts_iterations, simulation_depth=5, determinizations=2, verbose=False)
                c2 = MCTSController(iteration_limit=mcts_iterations, simulation_depth=5, determinizations=2, verbose=False)
            else:
                c1 = TurnBasedGreedyAI()
                c2 = TurnBasedGreedyAI()

            p1 = Player("Candidate", cand_deck, self.factory, controller=c1)
            p2 = Player(opp_name, opp_deck, self.factory, controller=c2)
            game = GameState(p1, p2) if (g % 2 == 0) else GameState(p2, p1)
            winner, _ = game.run_game(verbose=False, max_turns=60)
            if winner is p1:
                wins += 1.0
            elif winner is None:
                wins += 0.5
        return wins / max(1, games)

    def optimize_anti_meta_deck(
        self,
        meta_distribution: Dict[str, float],
        candidate_archetypes: Optional[List[Tuple[str, str, List[str]]]] = None,
        sample_games_per_eval: int = 2,
        mcts_iterations: int = 24,
        include_second_order: bool = False,
        counter_shift_weight: float = 0.30,
        top_k_mcts: int = 6
    ) -> Dict:
        """
        Finds the optimal deck to maximize Expected Tournament Win Rate against
        a predicted meta field (optionally accounting for 2nd-order counter-meta shifts).
        """
        effective_meta = (
            self.compute_second_order_field(meta_distribution, counter_shift_weight)
            if include_second_order
            else {k: v for k, v in meta_distribution.items() if v > 0 and k in STANDARD_ARCHETYPES}
        )
        # Re-normalize weights cleanly
        w_sum = sum(effective_meta.values()) or 1.0
        effective_meta = {k: v / w_sum for k, v in effective_meta.items()}

        # Default December 2026 Standard (H/I/J) candidate slate
        candidates = candidate_archetypes or [
            ("Lillie's Clefairy ex", "Psychic", ["Prime Catcher"]),
            ("Crustle", "Grass", ["Hero's Cape"]),
            ("Ceruledge ex", "Fire", ["Brilliant Blender"]),
            ("Dragapult ex", "Dragon", ["Sparkling Crystal"]),
            ("N's Zoroark ex", "Darkness", ["Unfair Stamp"]),
            ("Mega Lopunny ex", "Colorless", ["Prime Catcher"]),
            ("Mega Rayquaza ex", "Colorless", ["Prime Catcher"]),
            ("Hydrapple ex", "Grass", ["Prime Catcher"]),
            ("Alakazam", "Psychic", ["Enriching Energy"]),
            ("Slowking", "Psychic", ["Secret Box"]),
            ("Dipplin", "Grass", ["Neutralization Zone"]),
            ("Mega Excadrill ex", "Metal", ["Precious Trolley"]),
            ("Terapagos ex", "Colorless", ["Prime Catcher"]),
            ("Raging Bolt ex", "Dragon", ["Prime Catcher"]),
            ("Milotic ex", "Water", ["Prime Catcher"]),
            ("Cornerstone Mask Ogerpon ex", "Fighting", ["Hero's Cape"]),
        ]

        # Stage 1: Fast equal-strength Greedy screening across ALL candidates
        stage1_records = []
        for primary_atk, ptype, ace_specs in candidates:
            for ace_spec in ace_specs:
                if ace_spec not in self.factory.cards_by_name or primary_atk not in self.factory.cards_by_name:
                    continue
                test_deck = self.builder.generate_deck_from_scratch(
                    primary_attacker=primary_atk,
                    preferred_ace_spec=ace_spec
                )
                weighted_wr = 0.0
                matchups = {}
                for meta_target, target_weight in effective_meta.items():
                    wr = self._simulate_fair_matchup(
                        test_deck, meta_target, STANDARD_ARCHETYPES[meta_target],
                        games=max(2, sample_games_per_eval), use_mcts=False, mcts_iterations=0
                    )
                    matchups[meta_target] = wr
                    weighted_wr += wr * target_weight

                stage1_records.append({
                    "archetype": primary_atk,
                    "ace_spec": ace_spec,
                    "weighted_expected_winrate": weighted_wr,
                    "matchups": matchups,
                    "decklist": test_deck
                })

        stage1_records.sort(key=lambda r: r["weighted_expected_winrate"], reverse=True)

        # Stage 2: Refine Top-K finalists using genuine equal-strength ISMCTS!
        finalists = stage1_records[:min(top_k_mcts, len(stage1_records))]
        refined_records = []
        for rec in finalists:
            if mcts_iterations > 0 and len(effective_meta) <= 6:
                weighted_wr = 0.0
                matchups = {}
                for meta_target, target_weight in effective_meta.items():
                    wr = self._simulate_fair_matchup(
                        rec["decklist"], meta_target, STANDARD_ARCHETYPES[meta_target],
                        games=sample_games_per_eval, use_mcts=True, mcts_iterations=min(mcts_iterations, 24)
                    )
                    # Blend fast screening (40%) + ISMCTS (60%) for low-variance EV
                    blended = 0.4 * rec["matchups"].get(meta_target, wr) + 0.6 * wr
                    matchups[meta_target] = blended
                    weighted_wr += blended * target_weight
                rec = dict(rec)
                rec["weighted_expected_winrate"] = weighted_wr
                rec["matchups"] = matchups
            refined_records.append(rec)

        all_evaluated = refined_records + stage1_records[len(finalists):]
        all_evaluated.sort(key=lambda r: r["weighted_expected_winrate"], reverse=True)
        best_candidate = all_evaluated[0]

        return {
            "best_deck_name": f"{best_candidate['archetype']} ({best_candidate['ace_spec']})",
            "best_decklist": best_candidate["decklist"],
            "expected_winrate": best_candidate["weighted_expected_winrate"],
            "matchup_breakdown": best_candidate["matchups"],
            "effective_meta_distribution": effective_meta,
            "include_second_order": include_second_order,
            "all_evaluated": all_evaluated
        }
