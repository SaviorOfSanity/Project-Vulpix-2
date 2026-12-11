"""
Pokémon TCG Matchup Gameplan & Strategic Prize-Map Planner (Standard Format)
Generates data-driven tournament strategy guides for ANY Deck A vs Deck B matchup:
1. Exact Prize-Map Roadmap (3-3 vs Mega ex, 2-2-2 vs ex, 6×1 vs Single-Prize, Lillie's Pearl math).
2. Type Weakness (×2) & Fairy Zone Math + OHKO / 2HKO Damage Threshold Analysis.
3. Wall, Ability, Tera, Stadium, and Hand-Disruption Threat Warnings.
4. Tailored Turn 1-2 Setup Priorities & Matchup-Specific Dos and Don'ts.
"""

from typing import List, Dict, Optional

game_engine = __import__("Game Engine")
CardFactory = game_engine.CardFactory
STANDARD_ARCHETYPES = game_engine.STANDARD_ARCHETYPES


class StrategyPlanner:
    """
    Data-Driven Strategic Matchup Guide & Prize-Mapping Engine.
    """
    def __init__(self, card_factory: Optional[CardFactory] = None):
        self.factory = card_factory or CardFactory('cards.json')

    def analyze_deck_composition(self, deck_names: List[str]) -> Dict:
        """Extracts key strategic, mechanical, and damage metrics from a 60-card decklist."""
        pokemon_cards = []
        ace_specs = []
        draw_supporters = []
        gust_cards = []
        rule_box_attackers = []
        mega_attackers = []
        single_prize_attackers = []
        abilities = set()
        stadiums = set()
        tools = set()
        elements = set()
        has_tera = False
        has_dragon = False
        low_hp_basics = []

        counts: Dict[str, int] = {}
        for name in deck_names:
            counts[name] = counts.get(name, 0) + 1

        for name in sorted(counts.keys()):
            cdata = self.factory.cards_by_name.get(name, {})
            ctype = cdata.get("card_type")

            if ctype == "Pokemon":
                pokemon_cards.append((name, counts[name], cdata))
                if cdata.get("element"):
                    elements.add(cdata["element"])
                if cdata.get("element") == "Dragon":
                    has_dragon = True
                if cdata.get("is_tera", False):
                    has_tera = True
                if cdata.get("ability"):
                    abilities.add(cdata["ability"]["name"])
                if cdata.get("stage") == "Basic" and cdata.get("hp", 999) <= 70:
                    low_hp_basics.append(name)

                if cdata.get("prize_yield", 1) >= 3:
                    mega_attackers.append((name, cdata))
                    rule_box_attackers.append((name, cdata))
                elif cdata.get("is_rule_box", False):
                    rule_box_attackers.append((name, cdata))
                elif cdata.get("attacks"):
                    single_prize_attackers.append((name, cdata))
            elif ctype == "Trainer":
                if cdata.get("is_ace_spec", False):
                    ace_specs.append(name)
                if cdata.get("trainer_type") == "Stadium":
                    stadiums.add(name)
                if cdata.get("trainer_type") == "Tool":
                    tools.add(name)
                if name in ("Professor's Research", "Iono", "Professor Sada's Vitality", "Lillie's Determination", "Crispin", "Arven", "Judge", "Dawn", "Hilda", "Carmine", "Brock's Scouting", "Colress's Tenacity"):
                    draw_supporters.append(name)
                if name in ("Boss's Orders", "Counter Catcher", "Prime Catcher"):
                    gust_cards.append(name)
            elif ctype == "Energy":
                if cdata.get("is_ace_spec", False):
                    ace_specs.append(name)

        return {
            "pokemon": pokemon_cards,
            "rule_box_ex": rule_box_attackers,
            "mega_ex": mega_attackers,
            "single_prizers": single_prize_attackers,
            "ace_specs": ace_specs,
            "draw_supporters": draw_supporters,
            "gust_cards": gust_cards,
            "abilities": abilities,
            "stadiums": stadiums,
            "tools": tools,
            "elements": elements,
            "has_tera": has_tera,
            "has_dragon": has_dragon,
            "low_hp_basics": low_hp_basics
        }

    def generate_gameplan(
        self,
        my_deck: List[str],
        my_deck_name: str,
        opp_deck: List[str],
        opp_deck_name: str
    ) -> Dict:
        """
        Synthesizes a deep, matchup-specific strategic gameplan for my_deck against opp_deck.
        """
        my_comp = self.analyze_deck_composition(my_deck)
        opp_comp = self.analyze_deck_composition(opp_deck)

        opp_ex_names = [name for name, _ in opp_comp["rule_box_ex"]]
        opp_mega_names = [name for name, _ in opp_comp["mega_ex"]]
        my_ex_names = [name for name, _ in my_comp["rule_box_ex"]]
        my_main_attackers = [name for name, _ in my_comp["rule_box_ex"] if name not in ("Fezandipiti ex", "Latias ex", "Squawkabilly ex", "Meowth ex")]
        if not my_main_attackers:
            my_main_attackers = [name for name, _ in my_comp["single_prizers"] if self.factory.cards_by_name.get(name, {}).get("hp", 0) >= 90]

        gust_str = ", ".join(my_comp["gust_cards"]) or "Boss's Orders / Prime Catcher"

        # 1. Exact Prize-Map Roadmap
        if opp_mega_names:
            prize_plan = (
                f"Execute a High-Velocity 3-3 or 1-2-3 Prize Route (Opponent runs 3-Prize {opp_mega_names[0]}!):\n"
                f"  1. Pressure or gust {opp_mega_names[0]} for an immediate 3-Prize swing.\n"
                f"  2. Follow up with {gust_str} onto either a second {opp_mega_names[0]} (3+3=6) or a 2-Prize support ex + 1-Prize KO.\n"
                f"  3. Avoid wasting attacks on 1-Prize blockers when a 3-Prize Mega target is reachable."
            )
        elif len(opp_ex_names) >= 2:
            support_targets = [n for n in opp_ex_names if n in ("Fezandipiti ex", "Squawkabilly ex", "Latias ex", "Meowth ex", "Lillie's Clefairy ex", "Pidgeot ex")]
            t1 = support_targets[0] if support_targets else opp_ex_names[0]
            t2 = opp_ex_names[0] if opp_ex_names[0] != t1 else opp_ex_names[1]
            prize_plan = (
                f"Execute a Clinical 2-2-2 Prize Route:\n"
                f"  1. Target a vulnerable 2-Prize Pokémon first ({t1}) to grab early tempo.\n"
                f"  2. Use {gust_str} to eliminate {t2} before they stabilize.\n"
                f"  3. Close out the final 2 Prizes via gust onto a benched low-HP Rule Box liability."
            )
        else:
            prize_plan = (
                f"Execute a Single-Prize Tempo / Disruption Route (Opponent runs mostly 1-Prize attackers):\n"
                f"  1. Expect a 6-KO marathon unless opponent benches a 2-Prize support ({', '.join(opp_ex_names) or 'none'}).\n"
                f"  2. Prioritize removing draw/evolution engines (Kadabra/Dudunsparce/Slowking/Crustle pre-evos) before they loop.\n"
                f"  3. Use hand disruption (Iono / Unfair Stamp) on Turns 3–5 to break their recovery chain."
            )

        if "Lillie's Pearl" in opp_comp["tools"]:
            prize_plan += "\n  • Note: Opponent runs Lillie's Pearl (-1 Prize on Lillie's Pokémon KO) — gust around it or KO non-Lillie targets for full 2-Prize turns."

        # 2. Turn 1-2 Setup Priorities
        setup_notes = []
        if my_comp["low_hp_basics"] and "Buddy-Buddy Poffin" in my_deck:
            setup_notes.append(f"Use Buddy-Buddy Poffin Turn 1 to bench {', '.join(my_comp['low_hp_basics'][:3])}.")
        else:
            basics = [n for n, _, cd in my_comp["pokemon"] if cd.get("stage") == "Basic"]
            setup_notes.append(f"Establish {', '.join(basics[:3]) or 'primary Basics'} via Nest Ball / Ultra Ball on Turn 1.")

        if "Area Zero Underdepths" in my_comp["stadiums"]:
            setup_notes.append("Stick a Tera Pokémon + Area Zero Underdepths early to unlock the 8-Pokémon bench.")
        if "Academy at Night" in my_comp["stadiums"]:
            setup_notes.append("Prioritize Academy at Night + Slowpoke Turn 1 to stack Kyurem / Conkeldurr for Turn-2 Seek Inspiration.")
        if "Metal Maker" in my_comp["abilities"]:
            setup_notes.append("Evolve 2+ Metang by Turn 2 so Metal Maker accelerates to 5 Energy for 330-dmg Maximum Drilling.")
        if "Psychic Draw" in my_comp["abilities"] or "Run Away Draw" in my_comp["abilities"]:
            setup_notes.append("Chain Dudunsparce Run Away Draw + Kadabra/Alakazam Psychic Draw to push hand size above 10 cards.")
        if "Trade" in my_comp["abilities"]:
            setup_notes.append("Bench N's Darmanitan / N's Zekrom / N's Reshiram early so N's Zoroark ex has immediate Night Joker attack options.")
        if "Ruler's Roar" in my_comp["abilities"]:
            setup_notes.append("Bench Mega Rayquaza ex from hand to trigger Ruler's Roar and pair with Crispin / Azurill to ramp Fire & Lightning Energy for Storm Emerald.")
        if "Ripening Charge" in my_comp["abilities"]:
            setup_notes.append("Stack Teal Mask Ogerpon ex Teal Dance + Hydrapple ex Ripening Charge to push Syrup Storm past 300+ damage.")
        if "Boom Boom Groove" in my_comp["abilities"]:
            setup_notes.append("Establish Dipplin Active + Festival Grounds + Thwackey on bench to search any card every turn while double-attacking.")

        bench_priorities = " ".join(setup_notes)

        # 3. Real Type Weakness, Wall & Mechanical Threat Warnings
        warnings = []
        dos = []
        donts = []

        # Weakness Analysis
        my_weak_alerts = []
        my_adv_alerts = []
        for _, _, my_cd in my_comp["pokemon"]:
            my_wk = my_cd.get("weakness")
            if my_wk and my_wk in opp_comp["elements"] and (my_cd.get("is_rule_box") or my_cd.get("stage") != "Basic"):
                my_weak_alerts.append(f"{my_cd['name']} is Weak to {my_wk} (×2)")
        for _, _, opp_cd in opp_comp["pokemon"]:
            opp_wk = opp_cd.get("weakness")
            if opp_wk and opp_wk in my_comp["elements"] and (opp_cd.get("is_rule_box") or opp_cd.get("stage") != "Basic"):
                my_adv_alerts.append(f"{opp_cd['name']} is Weak to {opp_wk} (×2)")

        # Fairy Zone Special Weakness Alert!
        if "Fairy Zone" in opp_comp["abilities"] and my_comp["has_dragon"]:
            warnings.append("CRITICAL: Opponent plays Lillie's Clefairy ex (Fairy Zone) — all of your Dragon Pokémon become Weak to Psychic (×2)! Gust & KO Lillie's Clefairy ex immediately.")
        if "Fairy Zone" in my_comp["abilities"] and opp_comp["has_dragon"]:
            dos.append("Keep Lillie's Clefairy ex in play (Fairy Zone) to force Psychic ×2 Weakness onto opponent's Dragon attackers for easy OHKOs!")

        if my_weak_alerts:
            warnings.append(f"Type Weakness Vulnerability: {', '.join(list(dict.fromkeys(my_weak_alerts))[:3])}.")
        if my_adv_alerts:
            dos.append(f"Exploit ×2 Type Weakness against {', '.join(list(dict.fromkeys(my_adv_alerts))[:3])} for effortless OHKOs.")

        # Wall & Lock Checks
        if "Mysterious Rock Inn" in opp_comp["abilities"]:
            warnings.append("WALL ALERT: Opponent runs Crustle (Mysterious Rock Inn — immune to Pokémon ex damage!). Attack with non-Rule Box Pokémon, damage-counter placement, or shred attacks.")
            donts.append("Do not leave only Pokémon ex on board vs Crustle — preserve a single-prize attacker or gust around Crustle.")
        if "Cornerstone Stance" in opp_comp["abilities"]:
            warnings.append("WALL ALERT: Opponent runs Cornerstone Mask Ogerpon ex (immune to Pokémon with Abilities). Use Ability-less attackers or shred!")
        if "Sparkling Scales" in opp_comp["abilities"] and my_comp["has_tera"]:
            warnings.append("WALL ALERT: Opponent runs Milotic ex (Sparkling Scales — immune to Tera Pokémon!). Use non-Tera attackers to break the lock.")
        if "Neutral Center" in opp_comp["stadiums"] or "Neutralization Zone" in opp_comp["stadiums"]:
            warnings.append("Opponent runs Neutralization Zone ACE SPEC: Keep a counter-Stadium ready so your Pokémon ex aren't locked out by non-Rule Box blockers.")
        if "Battle Cage" in opp_comp["stadiums"]:
            warnings.append("STADIUM ALERT: Opponent runs Battle Cage — prevents bench damage counters from Phantom Dive, Cursed Blast, and Adrena-Brain until bumped!")
        if "Team Rocket's Watchtower" in opp_comp["stadiums"]:
            warnings.append("STADIUM ALERT: Opponent runs Team Rocket's Watchtower — shuts off ALL Colorless Pokémon Abilities (Mega Kangaskhan ex, Mega Rayquaza ex, Meowth ex, Noctowl, Dudunsparce, Bouffalant)!")
        if "Damp" in opp_comp["abilities"]:
            warnings.append("ABILITY LOCK: Opponent runs Psyduck (Damp) — disables Dusknoir & Dusclops Cursed Blast while in play!")
        if "Budew" in opp_deck:
            warnings.append("ITEM LOCK ALERT: Opponent plays Budew (Itchy Pollen) — prepare to survive Turn-1 Item lock by prioritizing Supporter/Poké Pad/evolution search early.")

        # Specific Dec 2026 Meta Threats
        if "Dragapult ex" in opp_deck:
            warnings.append("Phantom Dive Threat (200 Active + 60 Bench): Evolve <=60 HP Basics promptly or drop Battle Cage / Mist Energy to protect your bench from double-KO turns.")
        if "Mega Lopunny ex" in opp_deck:
            warnings.append("Mega Lopunny ex Threat: Gale Thrust hits 230 for 1 Colorless on switch-in (360 with Dusknoir!), and Spiky Hopper (160) SHREDS through Crustle/walls—exploit Fighting ×2 Weakness for a 3-Prize OHKO!")
        if "Mega Rayquaza ex" in opp_deck:
            warnings.append("Mega Rayquaza ex Threat: Storm Emerald scales 50× every Fire & Lightning Energy in play—target benched energy holders or shut off Ruler's Roar with Team Rocket's Watchtower / Crustle.")
        if "Hydrapple ex" in opp_deck:
            warnings.append("Hydrapple ex Threat: Ripening Charge heals 30 while accelerating Grass Energy for Syrup Storm (30 + 30× Grass in play)—burst KO with Fire weakness or gust Teal Mask Ogerpon ex.")
        if "Boom Boom Groove" in opp_comp["abilities"]:
            warnings.append("Festival Lead Engine: Bump Festival Grounds Stadium immediately to disable Dipplin's double attack and limit Thwackey's Boom Boom Groove loop.")
        if "Legacy Energy" in opp_comp["ace_specs"]:
            warnings.append("Opponent runs Legacy Energy ACE SPEC (-1 Prize on KO by attack damage): Plan around a 1-prize swing or KO with damage counters.")
        if "Cursed Blast" in opp_comp["abilities"]:
            warnings.append("Dusknoir/Dusclops Cursed Blast Threat: Opponent can drop 50–130 damage counters and manipulate prize counts for Counter Catcher / Unfair Stamp.")
        if "Unfair Stamp" in opp_comp["ace_specs"]:
            warnings.append("Opponent runs Unfair Stamp ACE SPEC: After you take a KO, expect your hand to drop to 2 cards—set up Fezandipiti ex / draw abilities beforehand.")
        if "Hero's Cape" in opp_comp["ace_specs"]:
            warnings.append("Opponent runs Hero's Cape (+100 HP): Account for +100 higher KO thresholds on their key attacker.")
        if "Sparkling Crystal" in opp_comp["ace_specs"]:
            warnings.append("Opponent runs Sparkling Crystal (-1 Energy cost on Tera attacks): Opponent can attack 1 turn faster than expected!")
        if "Powerful Hand" in [a["name"] for _, _, cd in opp_comp["pokemon"] for a in cd.get("attacks", [])]:
            warnings.append("Alakazam Powerful Hand scales 20× per card in opponent's hand: Time Iono / Unfair Stamp right before their big attack turns!")
        if "Seek Inspiration" in [a["name"] for _, _, cd in opp_comp["pokemon"] for a in cd.get("attacks", [])]:
            warnings.append("Slowking Seek Inspiration Threat: Bump Academy at Night Stadium whenever possible to prevent guaranteed Kyurem Trifrost (110×3) or Conkeldurr (250) hits!")

        if opp_comp["ace_specs"] and not any("ACE SPEC" in w for w in warnings):
            warnings.append(f"Track Opponent's ACE SPEC: {', '.join(opp_comp['ace_specs'])}.")
        if not warnings:
            warnings.append("Standard prize-race matchup: Respect opponent's gust range and hand-disruption turns.")

        # 4. Tailored Dos & Don'ts
        dos.append(f"Establish your core attacker ({', '.join(my_main_attackers[:2]) or 'Primary Attacker'}) and backup energy line by Turn 2.")
        dos.append(f"Save gust ({gust_str}) for 2-Prize/3-Prize KO swings rather than burning them early for chip damage.")
        if my_comp["draw_supporters"]:
            dos.append(f"Thin Basics/Search items from deck before playing {', '.join(my_comp['draw_supporters'][:2])} to maximize draw odds.")

        donts.append("Do not bench unnecessary 2-Prize liabilities (Fezandipiti ex / Squawkabilly ex / Lumineon) unless you need their Ability that turn.")
        if "Iono" in opp_deck or "Unfair Stamp" in opp_deck:
            donts.append("Do not hoard combo pieces in hand without a board draw engine—expect late-game Iono/Unfair Stamp hand resets.")
        else:
            donts.append("Do not commit your ACE SPEC before checking whether opponent can immediately remove or play around it.")
        donts.append("Do not attach manual turn energy to a bench Pokémon when your Active is 1 attachment away from a decisive Knock Out.")

        return {
            "matchup_title": f"{my_deck_name} vs {opp_deck_name}",
            "prize_map_plan": prize_plan,
            "turn_1_2_setup": bench_priorities,
            "threat_warnings": warnings,
            "dos": dos,
            "donts": donts,
            "my_ace_spec": my_comp["ace_specs"],
            "opp_ace_spec": opp_comp["ace_specs"],
            "weakness_advantages": list(dict.fromkeys(my_adv_alerts)),
            "weakness_vulnerabilities": list(dict.fromkeys(my_weak_alerts))
        }


if __name__ == '__main__':
    factory = CardFactory('cards.json')
    planner = StrategyPlanner(factory)
    plan = planner.generate_gameplan(
        my_deck=STANDARD_ARCHETYPES["Teal Mask / Lillie's Clefairy"],
        my_deck_name="Teal Mask / Lillie's Clefairy",
        opp_deck=STANDARD_ARCHETYPES["Dragapult ex"],
        opp_deck_name="Dragapult ex"
    )
    print(plan["matchup_title"])
    print(plan["prize_map_plan"])
    for w in plan["threat_warnings"]:
        print("WARN:", w)
