"""
sync_standard_cards.py
======================
Fetches all official December 2026 Standard-format legal Pokémon TCG cards
(Regulation Marks H, I, J + Basic Energies) from the TCGdex GraphQL API,
merges them with Project Vulpix's hand-tuned engine overrides and backwards-
compatible legacy test cards, auto-extracts mechanical tags from official
card text, and writes:
  - cards.json            (deduplicated full Standard catalog + legacy entries)
  - standard_prints.json  (SET+NUMBER lookup map & Standard format metadata)

Usage:
    python sync_standard_cards.py
"""

import json
import os
import re
import html
import urllib.request
from datetime import datetime, timezone
from typing import Dict, List, Any, Optional


TCGDEX_GRAPHQL_URL = "https://api.tcgdex.net/v2/graphql"
STANDARD_MARKS = ("H", "I", "J")

# Official PTCGL / Limitless 3-letter set codes for all H/I/J Standard sets
SET_CODE_MAP = {
    "sv05": "TEF",
    "sv06": "TWM",
    "sv06.5": "SFA",
    "sv07": "SCR",
    "sv08": "SSP",
    "sv08.5": "PRE",
    "sv09": "JTG",
    "sv10": "DRI",
    "sv10.5b": "BLK",
    "sv10.5w": "WHT",
    "svp": "SVP",
    "me01": "MEG",
    "me02": "PFL",
    "me02.5": "ASC",
    "me03": "POR",
    "me04": "CHR",
    "me05": "PTB",
    "me06": "DLR",
    "mep": "MEP",
    "30th": "30T",
}

# Preferred TCGdex print IDs when multiple distinct Standard cards share a name
PREFERRED_TCGDEX_IDS = {
    "Bouffalant": "sv07-119",           # Curly Wall (-60 dmg to Basic Colorless)
    "Psyduck": "mep-007",               # Damp (blocks Dusknoir/Dusclops Cursed Blast)
    "Budew": "sv08.5-004",              # Itchy Pollen (Item lock)
    "Crustle": "sv10-012",              # Mysterious Rock Inn (ex wall)
    "Slowking": "sv07-058",             # Seek Inspiration
    "Dipplin": "sv06-018",              # Festival Lead
    "Thwackey": "sv06-015",             # Boom Boom Groove
    "Grookey": "sv06-014",              # Basic for Thwackey
    "Hydrapple ex": "sv08.5-011",       # Ripening Charge + Syrup Storm
    "Blaziken ex": "sv09-024",          # Seething Spirit + Smolder-sault
    "Combusken": "sv09-023",
    "Torchic": "sv09-022",
    "Mega Kangaskhan ex": "mep-025",    # Run Errand + Rapid-Fire Combo
    "Mega Lopunny ex": "me02-084",      # Gale Thrust + Spiky Hopper
    "Buneary": "me02-083",
    "Mega Rayquaza ex": "me06-084",     # Ruler's Roar + Storm Emerald
    "Mega Excadrill ex": "me05-065",    # Maximum Drilling
    "Meowth ex": "me03-062",            # Last-Ditch Catch
    "N's Zekrom": "mep-031",            # Rampaging Thunder
    "Azurill": "me06-080",              # Bouncy-Bounce Charge
    "Noctowl": "sv07-115",              # Jewel Seeker
    "Hoothoot": "sv07-114",
    "Dusknoir": "sv06.5-020",           # Cursed Blast
    "Dusclops": "sv06.5-019",           # Cursed Blast
    "Duskull": "sv06.5-018",
    "Froslass": "sv06-053",             # Freezing Shroud
    "Munkidori": "sv06.5-095",          # Adrena-Brain
    "Fezandipiti ex": "sv06.5-038",     # Flip the Script
    "Latias ex": "sv08-076",            # Skyliner
    "Lillie's Clefairy ex": "sv09-056", # Fairy Zone + Full Moon Rondo
    "Teal Mask Ogerpon ex": "sv06-025", # Teal Dance
    "Cornerstone Mask Ogerpon ex": "sv06-112",
    "Fan Rotom": "sv07-118",            # Fan Call
    "Dudunsparce": "sv05-129",          # Run Away Draw
    "Dunsparce": "sv05-128",
    "Alakazam": "me01-056",             # Psychic Draw + Powerful Hand
}

# Hand-tuned Dec 2026 meta card overrides (merged on top of TCGdex data to guarantee exact engine hooks)
DEC_2026_META_OVERRIDES: Dict[str, Dict[str, Any]] = {
    "Mega Kangaskhan ex": {
        "card_type": "Pokemon",
        "stage": "Basic",
        "evolves_from": None,
        "element": "Colorless",
        "weakness": "Fighting",
        "resistance": None,
        "hp": 300,
        "prize_yield": 3,
        "is_rule_box": True,
        "ability": {
            "name": "Run Errand",
            "type": "activated",
            "description": "Once during your turn, if this Pokémon is in the Active Spot, you may draw 2 cards."
        },
        "attacks": [
            {
                "name": "Rapid-Fire Combo",
                "cost": ["Colorless", "Colorless", "Colorless"],
                "damage": 200,
                "coin_flip_streak_bonus": 50
            }
        ],
        "retreat_cost": 3
    },
    "Mega Lopunny ex": {
        "card_type": "Pokemon",
        "stage": "Stage 1",
        "evolves_from": "Buneary",
        "element": "Colorless",
        "weakness": "Fighting",
        "resistance": None,
        "hp": 330,
        "prize_yield": 3,
        "is_rule_box": True,
        "attacks": [
            {
                "name": "Gale Thrust",
                "cost": ["Colorless"],
                "damage": 60,
                "moved_to_active_bonus": 170
            },
            {
                "name": "Spiky Hopper",
                "cost": ["Colorless", "Colorless"],
                "damage": 160,
                "shred": True
            }
        ],
        "retreat_cost": 1
    },
    "Mega Rayquaza ex": {
        "card_type": "Pokemon",
        "stage": "Basic",
        "evolves_from": None,
        "element": "Colorless",
        "weakness": "Lightning",
        "resistance": "Fighting",
        "hp": 280,
        "prize_yield": 3,
        "is_rule_box": True,
        "ability": {
            "name": "Ruler's Roar",
            "type": "on_bench",
            "description": "When you play this Pokémon from your hand onto your Bench, look at the top 4 cards of your deck and attach a Basic Energy card found there to this Pokémon."
        },
        "attacks": [
            {
                "name": "Storm Emerald",
                "cost": ["Fire", "Lightning", "Colorless"],
                "damage": 0,
                "scaling_type": "fire_lightning_in_play",
                "scaling_multiplier": 50
            }
        ],
        "retreat_cost": 2
    },
    "Meowth ex": {
        "card_type": "Pokemon",
        "stage": "Basic",
        "evolves_from": None,
        "element": "Colorless",
        "weakness": "Fighting",
        "resistance": None,
        "hp": 170,
        "prize_yield": 2,
        "is_rule_box": True,
        "ability": {
            "name": "Last-Ditch Catch",
            "type": "on_bench",
            "description": "When you play this Pokémon from your hand onto your Bench, search your deck for a Supporter card and put it into your hand."
        },
        "attacks": [
            {
                "name": "Tuck Tail",
                "cost": ["Colorless", "Colorless", "Colorless"],
                "damage": 60,
                "bounce_self": True
            }
        ],
        "retreat_cost": 1
    },
    "Hydrapple ex": {
        "card_type": "Pokemon",
        "stage": "Stage 2",
        "evolves_from": "Dipplin",
        "element": "Grass",
        "weakness": "Fire",
        "resistance": None,
        "hp": 330,
        "prize_yield": 2,
        "is_rule_box": True,
        "ability": {
            "name": "Ripening Charge",
            "type": "activated",
            "description": "Once during your turn, you may attach a Basic Grass Energy from your hand to 1 of your Pokémon and heal 30 damage from it."
        },
        "attacks": [
            {
                "name": "Syrup Storm",
                "cost": ["Colorless", "Colorless"],
                "damage": 30,
                "scaling_type": "grass_energy_in_play",
                "scaling_multiplier": 30
            }
        ],
        "retreat_cost": 3
    },
    "Thwackey": {
        "card_type": "Pokemon",
        "stage": "Stage 1",
        "evolves_from": "Grookey",
        "element": "Grass",
        "weakness": "Fire",
        "resistance": None,
        "hp": 100,
        "prize_yield": 1,
        "is_rule_box": False,
        "ability": {
            "name": "Boom Boom Groove",
            "type": "activated",
            "description": "Once during your turn, if your Active Pokémon has the Festival Lead Ability, search your deck for a card and put it into your hand."
        },
        "attacks": [
            {
                "name": "Beat",
                "cost": ["Grass", "Grass"],
                "damage": 50
            }
        ],
        "retreat_cost": 2
    },
    "Blaziken ex": {
        "card_type": "Pokemon",
        "stage": "Stage 2",
        "evolves_from": "Combusken",
        "element": "Fire",
        "weakness": "Water",
        "resistance": None,
        "hp": 320,
        "prize_yield": 2,
        "is_rule_box": True,
        "ability": {
            "name": "Seething Spirit",
            "type": "activated",
            "description": "Once during your turn, you may attach a Basic Energy card from your discard pile to 1 of your Pokémon."
        },
        "attacks": [
            {
                "name": "Smolder-sault",
                "cost": ["Fire", "Colorless"],
                "damage": 200,
                "cannot_attack_next_turn": True
            }
        ],
        "retreat_cost": 2
    },
    "N's Zekrom": {
        "card_type": "Pokemon",
        "stage": "Basic",
        "evolves_from": None,
        "element": "Dragon",
        "weakness": None,
        "resistance": None,
        "hp": 130,
        "prize_yield": 1,
        "is_rule_box": False,
        "tag": "N",
        "attacks": [
            {
                "name": "Shred",
                "cost": ["Colorless", "Colorless", "Colorless"],
                "damage": 70,
                "shred": True
            },
            {
                "name": "Rampaging Thunder",
                "cost": ["Fire", "Lightning", "Lightning", "Colorless"],
                "damage": 250,
                "cannot_attack_next_turn": True
            }
        ],
        "retreat_cost": 2
    },
    "Budew": {
        "card_type": "Pokemon",
        "stage": "Basic",
        "evolves_from": None,
        "element": "Grass",
        "weakness": "Fire",
        "resistance": None,
        "hp": 30,
        "prize_yield": 1,
        "is_rule_box": False,
        "attacks": [
            {
                "name": "Itchy Pollen",
                "cost": [],
                "damage": 10,
                "item_lock": True
            }
        ],
        "retreat_cost": 0
    },
    "Psyduck": {
        "card_type": "Pokemon",
        "stage": "Basic",
        "evolves_from": None,
        "element": "Water",
        "weakness": "Lightning",
        "resistance": None,
        "hp": 70,
        "prize_yield": 1,
        "is_rule_box": False,
        "ability": {
            "name": "Damp",
            "type": "passive",
            "description": "Pokémon in play lose any Ability that requires the Pokémon using it to Knock Out itself (blocks Dusknoir/Dusclops Cursed Blast)."
        },
        "attacks": [
            {
                "name": "Collision",
                "cost": ["Colorless", "Colorless"],
                "damage": 20
            }
        ],
        "retreat_cost": 1
    },
    "Bouffalant": {
        "card_type": "Pokemon",
        "stage": "Basic",
        "evolves_from": None,
        "element": "Colorless",
        "weakness": "Fighting",
        "resistance": None,
        "hp": 100,
        "prize_yield": 1,
        "is_rule_box": False,
        "ability": {
            "name": "Curly Wall",
            "type": "passive",
            "description": "As long as you have at least 1 other Bouffalant in play, all of your Basic Colorless Pokémon take 60 less damage from opponent's attacks."
        },
        "attacks": [
            {
                "name": "Boundless Power",
                "cost": ["Colorless", "Colorless", "Colorless"],
                "damage": 130,
                "cannot_attack_next_turn": True
            }
        ],
        "retreat_cost": 2
    },
    "Azurill": {
        "card_type": "Pokemon",
        "stage": "Basic",
        "evolves_from": None,
        "element": "Colorless",
        "weakness": "Fighting",
        "resistance": None,
        "hp": 30,
        "prize_yield": 1,
        "is_rule_box": False,
        "attacks": [
            {
                "name": "Bouncy-Bounce Charge",
                "cost": [],
                "damage": 0,
                "effect": "accelerate_deck_energy_bench"
            }
        ],
        "retreat_cost": 0
    },
    "Air Balloon": {
        "card_type": "Trainer",
        "trainer_type": "Tool",
        "tool_retreat_reduction": 2,
        "effect_description": "The Retreat Cost of the Pokémon this card is attached to is 2 Colorless less."
    },
    "Counter Gain": {
        "card_type": "Trainer",
        "trainer_type": "Tool",
        "effect_description": "If you have more Prize cards remaining than your opponent, attacks used by the Pokémon this card is attached to cost 1 Colorless less."
    },
    "Battle Cage": {
        "card_type": "Trainer",
        "trainer_type": "Stadium",
        "effect_description": "Prevent all damage counters from being placed on Benched Pokémon (both yours and your opponent's) by effects of attacks and Abilities from the opponent's Pokémon."
    },
    "Team Rocket's Watchtower": {
        "card_type": "Trainer",
        "trainer_type": "Stadium",
        "effect_description": "Colorless Pokémon in play (both yours and your opponent's) have no Abilities."
    },
    "Neutralization Zone": {
        "card_type": "Trainer",
        "trainer_type": "Stadium",
        "is_ace_spec": True,
        "effect_description": "ACE SPEC: Prevent all damage done to Pokémon that don't have a Rule Box by attacks from the opponent's Pokémon ex."
    },
    "Poké Pad": {
        "card_type": "Trainer",
        "trainer_type": "Item",
        "effect_description": "Search your deck for a Pokémon that doesn't have a Rule Box, reveal it, and put it into your hand. Then, shuffle your deck."
    },
    "Mega Signal": {
        "card_type": "Trainer",
        "trainer_type": "Item",
        "effect_description": "Search your deck for a Mega Evolution Pokémon ex, reveal it, and put it into your hand. Then, shuffle your deck."
    },
    "N's PP Up": {
        "card_type": "Trainer",
        "trainer_type": "Item",
        "effect_description": "Attach a Basic Energy card from your discard pile to 1 of your Benched N's Pokémon."
    },
    "Brilliant Blender": {
        "card_type": "Trainer",
        "trainer_type": "Item",
        "is_ace_spec": True,
        "effect_description": "ACE SPEC: Search your deck for up to 5 cards and discard them. Then, shuffle your deck."
    },
    "Carmine": {
        "card_type": "Trainer",
        "trainer_type": "Supporter",
        "effect_description": "If you go first, you may use this card during your first turn. Discard your hand and draw 5 cards."
    },
    "Judge": {
        "card_type": "Trainer",
        "trainer_type": "Supporter",
        "effect_description": "Each player shuffles their hand into their deck and draws 4 cards."
    },
    "Hilda": {
        "card_type": "Trainer",
        "trainer_type": "Supporter",
        "effect_description": "Search your deck for an Evolution Pokémon and an Energy card, reveal them, and put them into your hand. Then, shuffle your deck."
    },
    "Dawn": {
        "card_type": "Trainer",
        "trainer_type": "Supporter",
        "effect_description": "Search your deck for a Basic Pokémon, a Stage 1 Pokémon, and a Stage 2 Pokémon, reveal them, and put them into your hand. Then, shuffle your deck."
    },
    "Brock's Scouting": {
        "card_type": "Trainer",
        "trainer_type": "Supporter",
        "effect_description": "Search your deck for up to 2 Basic Pokémon or 1 Evolution Pokémon, reveal them, and put them into your hand. Then, shuffle your deck."
    },
    "Colress's Tenacity": {
        "card_type": "Trainer",
        "trainer_type": "Supporter",
        "effect_description": "Search your deck for a Stadium card and an Energy card, reveal them, and put them into your hand. Then, shuffle your deck."
    },
    "Kieran": {
        "card_type": "Trainer",
        "trainer_type": "Supporter",
        "effect_description": "Choose 1: Switch your Active Pokémon with 1 of your Benched Pokémon; OR during this turn, your Pokémon's attacks do 30 more damage to your opponent's Active Pokémon ex."
    },
    "Pokégear 3.0": {
        "card_type": "Trainer",
        "trainer_type": "Item",
        "effect_description": "Look at the top 7 cards of your deck. You may reveal a Supporter card you find there and put it into your hand. Shuffle the other cards back into your deck."
    },
    "Sacred Ash": {
        "card_type": "Trainer",
        "trainer_type": "Item",
        "effect_description": "Shuffle up to 5 Pokémon from your discard pile into your deck."
    },
    "Energy Retrieval": {
        "card_type": "Trainer",
        "trainer_type": "Item",
        "effect_description": "Put up to 2 Basic Energy cards from your discard pile into your hand."
    },
    "Energy Switch": {
        "card_type": "Trainer",
        "trainer_type": "Item",
        "effect_description": "Move a Basic Energy from 1 of your Pokémon to another of your Pokémon."
    },
    "Prism Energy": {
        "card_type": "Energy",
        "energy_type": "Special",
        "element": "Colorless",
        "is_special": True,
        "energy_units": 1,
        "is_basic_rainbow": True,
        "effect_description": "Provides 1 Colorless Energy. If attached to a Basic Pokémon, provides every type of Energy (1 Energy at a time)."
    },
    "Legacy Energy": {
        "card_type": "Energy",
        "energy_type": "Special",
        "element": "Colorless",
        "is_special": True,
        "is_ace_spec": True,
        "energy_units": 1,
        "is_rainbow": True,
        "prize_reduction": 1,
        "effect_description": "ACE SPEC: Provides every type of Energy (1 at a time). If the Pokémon this card is attached to is Knocked Out by damage from an opponent's attack, that player takes 1 fewer Prize card."
    },
    "Neo Upper Energy": {
        "card_type": "Energy",
        "energy_type": "Special",
        "element": "Colorless",
        "is_special": True,
        "is_ace_spec": True,
        "energy_units": 1,
        "is_stage2_double_rainbow": True,
        "effect_description": "ACE SPEC: Provides 1 Colorless Energy. If attached to a Stage 2 Pokémon, provides 2 Energy of every type."
    },
    "Enriching Energy": {
        "card_type": "Energy",
        "energy_type": "Special",
        "element": "Colorless",
        "is_special": True,
        "is_ace_spec": True,
        "energy_units": 1,
        "on_attach_draw": 4,
        "effect_description": "ACE SPEC: Provides 1 Colorless Energy. When you attach this card from your hand to a Pokémon, draw 4 cards."
    },
    "Ignition Energy": {
        "card_type": "Energy",
        "energy_type": "Special",
        "element": "Colorless",
        "is_special": True,
        "energy_units": 1,
        "is_evo_triple_colorless": True,
        "effect_description": "Provides 1 Colorless Energy (or 3 Colorless Energy on an Evolution Pokémon). Discard at the end of your turn."
    },
}

# Basic Energy definitions (always Standard-legal)
BASIC_ENERGIES = [
    {"name": f"{etype} Energy", "card_type": "Energy", "energy_type": etype, "is_special": False, "regulation_mark": "Basic", "standard_legal": True}
    for etype in ("Grass", "Fire", "Water", "Lightning", "Psychic", "Fighting", "Darkness", "Metal")
]

# Legacy rotated cards kept for backward compatibility with unit tests (flagged standard_legal: false)
LEGACY_REGULATION_MARKS = {
    "Double Turbo Energy": "F",
    "Neutral Center": "H",  # Legacy Japanese/fan alias for Neutralization Zone
}


def gql_query(query: str) -> Dict[str, Any]:
    req = urllib.request.Request(
        TCGDEX_GRAPHQL_URL,
        data=json.dumps({"query": query}).encode("utf-8"),
        headers={"Content-Type": "application/json", "User-Agent": "ProjectVulpix/2.0"}
    )
    with urllib.request.urlopen(req, timeout=45) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
        if "errors" in payload:
            raise RuntimeError(f"TCGdex GraphQL errors: {payload['errors']}")
        return payload["data"]


def clean_text(raw: Optional[str]) -> str:
    """Strips HTML tags/entities and normalizes energy symbols in TCGdex card text."""
    if not raw:
        return ""
    text = raw
    # Convert <span class="energy-symbol Fire" title="Fire">Fire</span> -> {R}
    sym_map = {
        "Grass": "{G}", "Fire": "{R}", "Water": "{W}", "Lightning": "{L}",
        "Psychic": "{P}", "Fighting": "{F}", "Darkness": "{D}", "Metal": "{M}",
        "Colorless": "{C}", "Dragon": "{N}", "Fairy": "{Y}",
    }
    def _replace_span(m):
        title = m.group(1)
        return sym_map.get(title, f"{{{title}}}")
    text = re.sub(r'<span[^>]*title="([^"]+)"[^>]*>.*?</span>', _replace_span, text, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r'<br\s*/?>', ' ', text, flags=re.IGNORECASE)
    text = re.sub(r'</p>\s*<p>', ' ', text, flags=re.IGNORECASE)
    text = re.sub(r'<[^>]+>', '', text)
    text = html.unescape(text)
    text = re.sub(r'\s+', ' ', text).strip()
    return text


def normalize_stage(stage: Optional[str]) -> str:
    if not stage:
        return "Basic"
    s = stage.strip().lower()
    if s in ("basic", "restored"):
        return "Basic"
    if s in ("stage1", "stage 1"):
        return "Stage 1"
    if s in ("stage2", "stage 2"):
        return "Stage 2"
    return stage


def normalize_element(type_str: Optional[str]) -> str:
    valid = {"Grass", "Fire", "Water", "Lightning", "Psychic", "Fighting", "Darkness", "Metal", "Dragon", "Fairy", "Colorless"}
    if not type_str:
        return "Colorless"
    t = type_str.strip().title()
    return t if t in valid else "Colorless"


def parse_damage(raw_dmg: Any) -> int:
    if raw_dmg is None:
        return 0
    s = str(raw_dmg).strip()
    m = re.match(r'^(\d+)', s)
    return int(m.group(1)) if m else 0


def infer_tag(name: str, effect_blob: str) -> Optional[str]:
    for owner in ("N's ", "Lillie's ", "Team Rocket's ", "Hop's ", "Marnie's ", "Iono's ", "Cynthia's ", "Ethan's ", "Steven's ", "Misty's "):
        if name.startswith(owner):
            return owner.replace("'s ", "").strip()
    if "Ancient" in effect_blob and "Ancient Pokémon" in effect_blob:
        return "Ancient"
    if "Future" in effect_blob and "Future Pokémon" in effect_blob:
        return "Future"
    return None


def convert_tcgdex_card(raw: Dict[str, Any]) -> Dict[str, Any]:
    """Converts a TCGdex GraphQL card record into Project Vulpix's cards.json format."""
    name = raw["name"].strip()
    category = raw.get("category", "Pokemon")
    reg_mark = raw.get("regulationMark")
    rarity = raw.get("rarity") or ""
    is_ace_spec = (rarity == "ACE SPEC Rare")
    effect = clean_text(raw.get("effect"))

    if category == "Pokemon":
        types = raw.get("types") or ["Colorless"]
        element = normalize_element(types[0] if types else "Colorless")
        stage = normalize_stage(raw.get("stage"))
        evolves_from = raw.get("evolveFrom") or None
        hp = int(raw.get("hp") or 60)
        retreat = int(raw.get("retreat") if raw.get("retreat") is not None else 1)

        is_ex = name.endswith(" ex") or (raw.get("suffix") == "EX")
        is_mega = name.startswith("Mega ") and is_ex
        is_rule_box = bool(is_ex or " V" in name or name.startswith("Radiant "))
        prize_yield = 3 if is_mega else (2 if is_ex else 1)

        weaknesses = raw.get("weaknesses") or []
        weakness = normalize_element(weaknesses[0].get("type")) if weaknesses and weaknesses[0].get("type") else None
        resistances = raw.get("resistances") or []
        resistance = normalize_element(resistances[0].get("type")) if resistances and resistances[0].get("type") else None

        # Abilities & Tera detection
        raw_abilities = raw.get("abilities") or []
        ability_obj = None
        is_tera = False
        effect_blob = effect
        for ab in raw_abilities:
            ab_name = (ab.get("name") or "").strip()
            ab_eff = clean_text(ab.get("effect"))
            ab_type_raw = (ab.get("type") or "Ability").strip()
            effect_blob += " " + ab_name + " " + ab_eff
            if ab_type_raw.lower() == "tera" or "as long as this pokémon is on your bench, prevent all damage done to this pokémon" in ab_eff.lower():
                is_tera = True
                continue
            if ability_obj is None and ab_name:
                ab_kind = "passive"
                low = ab_eff.lower()
                if "when you play this pokémon from your hand to evolve" in low:
                    ab_kind = "on_evolve"
                elif "when you play this pokémon from your hand onto your bench" in low:
                    ab_kind = "on_bench"
                elif "once during your turn" in low or "as often as you like during your turn" in low:
                    ab_kind = "activated"
                ability_obj = {
                    "name": ab_name,
                    "type": ab_kind,
                    "description": ab_eff
                }
        if "as long as this pokémon is on your bench, prevent all damage" in effect.lower():
            is_tera = True

        attacks = []
        for atk in (raw.get("attacks") or []):
            atk_name = (atk.get("name") or "Tackle").strip()
            atk_cost = [normalize_element(c) for c in (atk.get("cost") or []) if c and str(c).lower() != "free"]
            raw_dmg = str(atk.get("damage") or "0").strip()
            atk_dmg = parse_damage(raw_dmg)
            atk_eff = clean_text(atk.get("effect"))
            atk_low = atk_eff.lower()

            atk_entry: Dict[str, Any] = {
                "name": atk_name,
                "cost": atk_cost,
                "damage": atk_dmg,
            }
            if atk_eff:
                atk_entry["description"] = atk_eff

            # Auto-extract common mechanical flags from official attack text
            if "isn't affected by any effects on your opponent's active" in atk_low or "aren't affected by weakness or resistance, or by any effects" in atk_low:
                atk_entry["shred"] = True
            if "discard all energy from this pokémon" in atk_low:
                atk_entry["discard_all_energy"] = True
            if "during your next turn, this pokémon can't" in atk_low and ("attack" in atk_low or "use " in atk_low):
                atk_entry["cannot_attack_next_turn"] = True
            if "can't play any item cards from their hand" in atk_low:
                atk_entry["item_lock"] = True
            if "put this pokémon and all attached cards into your hand" in atk_low:
                atk_entry["bounce_self"] = True
            if "take 1 more prize card" in atk_low:
                atk_entry["extra_prizes"] = 1

            m_heal = re.search(r'heal (\d+) damage from this pokémon', atk_low)
            if m_heal:
                atk_entry["heal_amount"] = int(m_heal.group(1))
            m_self = re.search(r'this pokémon also does (\d+) damage to itself', atk_low)
            if m_self:
                atk_entry["self_damage"] = int(m_self.group(1))
            m_draw = re.search(r'draw (\d+) card', atk_low)
            if m_draw:
                atk_entry["draw_count"] = int(m_draw.group(1))
            m_bench = re.search(r'does (\d+) damage to 1 of your opponent\'s benched', atk_low)
            if m_bench:
                atk_entry["bench_damage"] = int(m_bench.group(1))
            m_coin = re.search(r'if heads, this attack does (\d+) more damage', atk_low)
            if m_coin:
                atk_entry["coin_flip_bonus"] = int(m_coin.group(1))
            m_mill = re.search(r'discard the top (\d+) cards? of your opponent\'s deck', atk_low)
            if m_mill:
                atk_entry["mill_count"] = int(m_mill.group(1))

            for cond in ("Poisoned", "Burned", "Asleep", "Paralyzed", "Confused"):
                if f"is now {cond.lower()}" in atk_low:
                    atk_entry["inflicts_condition"] = cond
                    break

            attacks.append(atk_entry)

        card_dict: Dict[str, Any] = {
            "name": name,
            "card_type": "Pokemon",
            "stage": stage,
            "evolves_from": evolves_from,
            "element": element,
            "weakness": weakness,
            "resistance": resistance,
            "hp": hp,
            "prize_yield": prize_yield,
            "is_rule_box": is_rule_box,
            "attacks": attacks,
            "retreat_cost": retreat,
            "regulation_mark": reg_mark,
            "standard_legal": True,
        }
        if ability_obj:
            card_dict["ability"] = ability_obj
        if is_tera:
            card_dict["is_tera"] = True
        tag = infer_tag(name, effect_blob)
        if tag:
            card_dict["tag"] = tag
            if tag == "Ancient":
                card_dict["is_ancient"] = True
        return card_dict

    elif category == "Trainer":
        raw_tt = (raw.get("trainerType") or "Item").strip()
        tt_map = {"Item": "Item", "Supporter": "Supporter", "Tool": "Tool", "Stadium": "Stadium", "Technical Machine": "Tool"}
        trainer_type = tt_map.get(raw_tt, "Item")

        card_dict = {
            "name": name,
            "card_type": "Trainer",
            "trainer_type": trainer_type,
            "effect_description": effect or f"Official Standard Trainer ({trainer_type}).",
            "regulation_mark": reg_mark,
            "standard_legal": True,
        }
        if is_ace_spec:
            card_dict["is_ace_spec"] = True

        eff_low = effect.lower()
        if trainer_type == "Tool":
            m_hp = re.search(r'\+(\d+)\s*hp', eff_low)
            if m_hp:
                card_dict["tool_hp_boost"] = int(m_hp.group(1))
            if "retreat cost" in eff_low and "less" in eff_low:
                c_count = effect.count("{C}")
                if c_count > 0:
                    card_dict["tool_retreat_reduction"] = c_count
            m_dmg = re.search(r'do (\d+) more damage to your opponent\'s active', eff_low)
            if m_dmg:
                card_dict["tool_damage_boost"] = int(m_dmg.group(1))
                if "pokémon ex" in eff_low:
                    card_dict["tool_target"] = "ex"
        return card_dict

    else:  # Energy
        eff_low = effect.lower()
        # Infer element provided by special energy (e.g. Growing Grass Energy -> Grass)
        elem = "Colorless"
        for sym, etype in (("{G}", "Grass"), ("{R}", "Fire"), ("{W}", "Water"), ("{L}", "Lightning"),
                           ("{P}", "Psychic"), ("{F}", "Fighting"), ("{D}", "Darkness"), ("{M}", "Metal")):
            if f"provides {sym} energy" in effect or etype.lower() in name.lower():
                elem = etype
                break
        is_special = (raw.get("energyType") != "Normal")
        card_dict = {
            "name": name,
            "card_type": "Energy",
            "energy_type": "Special" if is_special else elem,
            "element": elem,
            "is_special": is_special,
            "energy_units": 1,
            "effect_description": effect,
            "regulation_mark": reg_mark,
            "standard_legal": True,
        }
        if is_ace_spec:
            card_dict["is_ace_spec"] = True
        if "provides every type of energy" in eff_low:
            if "basic pokémon" in eff_low:
                card_dict["is_basic_rainbow"] = True
            elif "stage 2 pokémon" in eff_low:
                card_dict["is_stage2_double_rainbow"] = True
            else:
                card_dict["is_rainbow"] = True
        if "prevent all effects of attacks" in eff_low:
            card_dict["effect_protection"] = True
        return card_dict


def pick_best_print(name: str, prints: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Selects the canonical competitive Standard print among multiple reprints of the same name."""
    pref_id = PREFERRED_TCGDEX_IDS.get(name)
    if pref_id:
        for p in prints:
            if p.get("id") == pref_id:
                return p

    mark_rank = {"J": 3, "I": 2, "H": 1}

    def score(p: Dict[str, Any]):
        has_effect = 1 if (clean_text(p.get("effect")) or p.get("abilities") or p.get("attacks")) else 0
        has_ability = 1 if (p.get("abilities") and any((a.get("type") or "").lower() != "tera" for a in p["abilities"])) else 0
        has_attack_text = 1 if any(a.get("effect") for a in (p.get("attacks") or [])) else 0
        hp = int(p.get("hp") or 0)
        m_rank = mark_rank.get(p.get("regulationMark"), 0)
        return (has_effect, has_ability, has_attack_text, m_rank, hp)

    return max(prints, key=score)


def sync_all_standard_cards(workspace_dir: str = "."):
    cards_path = os.path.join(workspace_dir, "cards.json")
    prints_path = os.path.join(workspace_dir, "standard_prints.json")

    # 1. Load existing hand-tuned cards.json before overwriting
    existing_by_name: Dict[str, Dict[str, Any]] = {}
    if os.path.exists(cards_path):
        with open(cards_path, "r", encoding="utf-8") as f:
            for c in json.load(f):
                existing_by_name[c["name"]] = c
    print(f"Loaded {len(existing_by_name)} existing cards from cards.json")

    # 2. Fetch sets metadata from TCGdex
    sets_resp = gql_query("{ sets { id name releaseDate } }")["sets"] or []
    sets_by_id = {s["id"]: s for s in sets_resp}

    # 3. Fetch all Regulation Mark H, I, J cards from TCGdex
    raw_prints: List[Dict[str, Any]] = []
    for mark in STANDARD_MARKS:
        query = (
            f'{{ cards(filters: {{ regulationMark: "{mark}" }}, pagination: {{ page: 1, itemsPerPage: 5000 }}) '
            f'{{ id localId name category regulationMark rarity stage evolveFrom hp types suffix trainerType energyType effect retreat '
            f'set {{ id name }} abilities {{ name type effect }} attacks {{ name cost damage effect }} '
            f'weaknesses {{ type value }} resistances {{ type value }} }} }}'
        )
        batch = gql_query(query)["cards"] or []
        print(f"Fetched Mark {mark}: {len(batch)} prints")
        raw_prints.extend(batch)

    # 4. Group prints by name and build SET+NUMBER lookup index
    prints_by_name: Dict[str, List[Dict[str, Any]]] = {}
    print_lookup: Dict[str, str] = {}
    sets_covered: Dict[str, Dict[str, Any]] = {}

    for p in raw_prints:
        nm = (p.get("name") or "").strip()
        if not nm:
            continue
        prints_by_name.setdefault(nm, []).append(p)
        set_obj = p.get("set") or {}
        sid = set_obj.get("id", "")
        code = SET_CODE_MAP.get(sid, sid.upper())
        local_id = str(p.get("localId") or "").strip()
        if code and local_id:
            # Index both raw localId (e.g. "DRI 012") and integer-stripped ("DRI 12")
            print_lookup[f"{code} {local_id}"] = nm
            stripped = local_id.lstrip("0") or local_id
            print_lookup[f"{code} {stripped}"] = nm
        if sid and sid not in sets_covered:
            s_meta = sets_by_id.get(sid, {})
            sets_covered[sid] = {
                "tcgdex_id": sid,
                "code": code,
                "name": s_meta.get("name") or set_obj.get("name") or sid,
                "release_date": s_meta.get("releaseDate"),
            }

    # 5. Merge: Start with all H/I/J unique cards from TCGdex
    final_cards_by_name: Dict[str, Dict[str, Any]] = {}
    for nm, p_list in sorted(prints_by_name.items()):
        best = pick_best_print(nm, p_list)
        converted = convert_tcgdex_card(best)

        # Build compact prints summary list (e.g. ["TWM 130", "PRE 73"])
        print_codes = []
        seen_pc = set()
        marks = sorted({p.get("regulationMark") for p in p_list if p.get("regulationMark")})
        for p in p_list:
            sid = (p.get("set") or {}).get("id", "")
            code = SET_CODE_MAP.get(sid, sid.upper())
            lid = str(p.get("localId") or "").lstrip("0") or str(p.get("localId") or "")
            tag_str = f"{code} {lid}".strip()
            if tag_str and tag_str not in seen_pc:
                seen_pc.add(tag_str)
                print_codes.append(tag_str)

        # Priority 1: Explicit Dec 2026 meta overrides
        if nm in DEC_2026_META_OVERRIDES:
            card_entry = dict(DEC_2026_META_OVERRIDES[nm])
            card_entry["name"] = nm
            card_entry["regulation_mark"] = marks[-1] if marks else best.get("regulationMark")
            card_entry["standard_legal"] = True
            card_entry["prints"] = print_codes
            card_entry["tcgdex_id"] = best.get("id")
        # Priority 2: Existing hand-tuned engine card (preserve all engine flags!)
        elif nm in existing_by_name:
            card_entry = dict(existing_by_name[nm])
            card_entry["regulation_mark"] = marks[-1] if marks else best.get("regulationMark")
            card_entry["standard_legal"] = True
            card_entry["prints"] = print_codes
            card_entry["tcgdex_id"] = best.get("id")
            if converted.get("is_ace_spec"):
                card_entry["is_ace_spec"] = True
        # Priority 3: Freshly converted TCGdex Standard card
        else:
            card_entry = converted
            card_entry["regulation_mark"] = marks[-1] if marks else best.get("regulationMark")
            card_entry["prints"] = print_codes
            card_entry["tcgdex_id"] = best.get("id")

        final_cards_by_name[nm] = card_entry

    # 6. Add Basic Energies (always Standard-legal)
    for be in BASIC_ENERGIES:
        nm = be["name"]
        merged = dict(existing_by_name.get(nm, {}))
        merged.update(be)
        final_cards_by_name[nm] = merged

    # 7. Preserve legacy rotated cards from existing cards.json (marked standard_legal: false)
    legacy_kept = []
    for nm, old_card in existing_by_name.items():
        if nm not in final_cards_by_name:
            legacy_card = dict(old_card)
            legacy_card["standard_legal"] = False
            legacy_card["regulation_mark"] = LEGACY_REGULATION_MARKS.get(nm, "G")
            final_cards_by_name[nm] = legacy_card
            legacy_kept.append(nm)

    # 8. Order cards cleanly: existing order first (keeps diff clean), then new Standard cards alphabetically
    ordered_cards = []
    added = set()
    for nm in existing_by_name:
        if nm in final_cards_by_name and nm not in added:
            ordered_cards.append(final_cards_by_name[nm])
            added.add(nm)
    for nm in sorted(final_cards_by_name):
        if nm not in added:
            ordered_cards.append(final_cards_by_name[nm])
            added.add(nm)

    standard_count = sum(1 for c in ordered_cards if c.get("standard_legal"))
    ace_spec_count = sum(1 for c in ordered_cards if c.get("standard_legal") and c.get("is_ace_spec"))
    pokemon_std = sum(1 for c in ordered_cards if c.get("standard_legal") and c.get("card_type") == "Pokemon")
    trainer_std = sum(1 for c in ordered_cards if c.get("standard_legal") and c.get("card_type") == "Trainer")
    energy_std = sum(1 for c in ordered_cards if c.get("standard_legal") and c.get("card_type") == "Energy")

    # Write cards.json
    with open(cards_path, "w", encoding="utf-8") as f:
        json.dump(ordered_cards, f, indent=2, ensure_ascii=False)

    # Write standard_prints.json
    prints_payload = {
        "format": "2026-2027 Standard (Regulation Marks H, I, J)",
        "regulation_marks": list(STANDARD_MARKS),
        "last_synced_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "stats": {
            "total_cards_in_db": len(ordered_cards),
            "standard_legal_cards": standard_count,
            "standard_pokemon": pokemon_std,
            "standard_trainers": trainer_std,
            "standard_energies": energy_std,
            "standard_ace_specs": ace_spec_count,
            "legacy_rotated_cards": len(legacy_kept),
            "total_standard_prints": len(raw_prints),
            "sets_count": len(sets_covered),
        },
        "sets": sorted(sets_covered.values(), key=lambda s: str(s.get("release_date") or "")),
        "print_lookup": print_lookup,
    }
    with open(prints_path, "w", encoding="utf-8") as f:
        json.dump(prints_payload, f, indent=2, ensure_ascii=False)

    print("\n=== Standard Card Sync Complete ===")
    print(f"Total unique cards in cards.json : {len(ordered_cards)}")
    print(f"  Standard-legal (H/I/J + Basic) : {standard_count} ({pokemon_std} Pokémon, {trainer_std} Trainers, {energy_std} Energies, {ace_spec_count} ACE SPECs)")
    print(f"  Legacy rotated (kept for tests): {len(legacy_kept)} -> {legacy_kept}")
    print(f"  Total H/I/J prints indexed     : {len(raw_prints)} across {len(sets_covered)} sets")
    print(f"  Print lookup keys generated    : {len(print_lookup)}")


if __name__ == "__main__":
    sync_all_standard_cards(os.path.dirname(os.path.abspath(__file__)))
