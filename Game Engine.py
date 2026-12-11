"""
Complete Turn-Based Pokémon TCG Simulator & AI Controllers (Standard Format Engine - Phase 3)
Includes:
- Full rule engine (GameState, Player, Card hierarchy, Turn lifecycle, Knockouts, Pokémon Checkup)
- Rule Box & Multi-Prize Pokémon (ex, Tera, Ancient, Future awarding 1, 2, or 3 prize cards)
- Complete Special Conditions Engine: Poisoned (with toxic multipliers), Burned (20 dmg + coin flip), Asleep (retreat/attack lock + coin flip), Paralyzed (retreat/attack lock + 1-turn auto-clear), Confused (coin flip on attack with 30 self-damage on tails)
- Official ACE SPEC System (Strict 1 ACE SPEC card per deck limit): Prime Catcher, Unfair Stamp, Hero's Cape (+100 HP), Master Ball, Secret Box
- Premier Meta Archetypes:
  * Charizard ex / Pidgeot ex Engine (Quick Search + Infernal Reign)
  * Dragapult ex (Recon Directive + Phantom Dive bench spread)
  * Raging Bolt ex / Teal Mask Ogerpon ex (Teal Dance + Bellowing Thunder energy discard scaling)
  * Miraidon ex / Iron Hands ex (Tandem Unit + Electric Generator + Amp You Very Much extra prize)
  * Gardevoir ex / Drifloon / Scream Tail (Psychic Embrace unlimited attachment + Balloon Blast / Roaring Scream damage scaling)
  * Terapagos ex / Noctowl / Area Zero Underdepths (Tera 8-Bench expansion + Jewel Hunt + Unified Barrage)
  * Pecharunt ex / Munkidori / Fezandipiti ex (Subjugating Chains + Adrena-Brain damage transfer + Flip the Script KO draw)
- Special Energy Framework: Double Turbo Energy (-20 dmg, 2 Colorless), Jet Energy (on-attach auto-switch), Mist Energy
- Information-Set Monte Carlo Tree Search (ISMCTS with imperfect-information belief determinization) & TurnBasedGreedyAI
- Simultaneous Multi-Knockout Resolution & Win Condition Validation
- Batch tournament simulation and post-game analytics harness (run_simulation)
"""

import os
import re
import json
import math
import time
import random
from enum import Enum, auto
from typing import Dict, List, Optional, Tuple


# ============================================================================
# 1. Enums
# ============================================================================

class CardType(Enum):
    POKEMON = auto()
    TRAINER = auto()
    ENERGY = auto()


class TrainerType(Enum):
    ITEM = "Item"
    SUPPORTER = "Supporter"
    TOOL = "Tool"
    STADIUM = "Stadium"


class EnergyType(Enum):
    GRASS = 0
    FIRE = 1
    WATER = 2
    LIGHTNING = 3
    PSYCHIC = 4
    FIGHTING = 5
    DARKNESS = 6
    METAL = 7
    FAIRY = 8
    DRAGON = 9
    COLORLESS = 10


class SpecialCondition(Enum):
    ASLEEP = "Asleep"
    BURNED = "Burned"
    CONFUSED = "Confused"
    PARALYZED = "Paralyzed"
    POISONED = "Poisoned"


# ============================================================================
# 2. Card Hierarchy
# ============================================================================

class Card:
    def __init__(self, name: str, card_type: CardType, is_ace_spec: bool = False):
        self.name = name
        self.card_type = card_type
        self.is_ace_spec = is_ace_spec

    def clone(self):
        return Card(self.name, self.card_type, self.is_ace_spec)

    def __repr__(self):
        ace_str = " [ACE SPEC]" if self.is_ace_spec else ""
        return f"{self.name}{ace_str} ({self.card_type.name})"


class PokemonCard(Card):
    def __init__(
        self,
        name: str,
        hp: int,
        attacks: list,
        stage: str = "Basic",
        evolves_from: str = None,
        element: EnergyType = EnergyType.COLORLESS,
        weakness: EnergyType = None,
        resistance: EnergyType = None,
        retreat_cost: int = 0,
        prize_yield: int = 1,
        is_rule_box: bool = False,
        tag: str = None,
        ability: dict = None,
        is_tera: bool = False,
        is_ancient: bool = False
    ):
        super().__init__(name, CardType.POKEMON, is_ace_spec=False)
        self.stage = stage
        self.evolves_from = evolves_from
        self.element = element
        self.weakness = weakness
        self.resistance = resistance
        self.hp = hp
        self.max_hp = hp
        self.attacks = attacks
        self.retreat_cost = retreat_cost
        self.prize_yield = prize_yield
        self.is_rule_box = is_rule_box
        self.tag = tag
        self.ability = ability
        self.is_tera = is_tera
        self.is_ancient = is_ancient

        # Dynamic in-game state
        self.damage_counters = 0
        self.attached_energy = []
        self.attached_tool = None  # Max 1 Pokémon Tool attached
        self.special_conditions = {}  # {SpecialCondition: {"poison_damage": 10, "turn_applied": 0}}
        self.base_card = None  # Underlying card when evolved
        self.turn_played = -1  # Turn number when card was put into play (-1 for setup)
        self.ability_used_this_turn = False
        self.moved_to_active_this_turn = False  # Tracked for Mega Lopunny ex Gale Thrust (+170)
        self.cannot_attack_turn = -1  # Tracked for attacks that prevent attacking next turn (N's Zekrom, Blaziken ex)

    def get_effective_max_hp(self) -> int:
        """Returns max HP accounting for attached Pokémon Tool boosts (e.g. Hero's Cape +100, Bravery Charm +50, Ancient Booster +60)."""
        bonus = 0
        if self.attached_tool and getattr(self.attached_tool, 'tool_hp_boost', 0) > 0:
            cond = self.attached_tool.tool_condition
            if not cond:
                bonus += self.attached_tool.tool_hp_boost
            elif cond.lower() == "basic" and self.stage.lower() == "basic":
                bonus += self.attached_tool.tool_hp_boost
            elif cond.lower() == "ancient" and (self.is_ancient or self.tag == "Ancient"):
                bonus += self.attached_tool.tool_hp_boost
        return self.max_hp + bonus

    def is_knocked_out(self) -> bool:
        return self.damage_counters >= self.get_effective_max_hp()

    def apply_damage(self, amount: int, verbose: bool = True) -> bool:
        self.damage_counters += amount
        if verbose:
            eff_hp = self.get_effective_max_hp()
            print(f"{self.name} took {amount} damage. Total damage: {self.damage_counters}/{eff_hp} HP")
            if self.is_knocked_out():
                print(f"{self.name} has been knocked out!")
        return self.is_knocked_out()

    def get_effective_retreat_cost(self, player=None, game_state=None) -> int:
        """Calculates retreat cost accounting for passive abilities (Metal Bridge, Latias ex Skyliner) and Tools (Air Balloon)."""
        if player:
            in_play = [player.active_pokemon] + player.bench
            has_skyliner = any(p and p.is_ability_active(game_state) and p.ability.get("name") == "Skyliner" for p in in_play)
            if has_skyliner and self.stage == "Basic":
                return 0
            has_metal_bridge = any(p and p.is_ability_active(game_state) and p.ability.get("name") == "Metal Bridge" for p in in_play)
            if has_metal_bridge:
                has_metal_energy = any(e.energy_type == EnergyType.METAL or getattr(e, 'is_rainbow', False) or (getattr(e, 'is_basic_rainbow', False) and self.stage == "Basic") for e in self.attached_energy)
                if has_metal_energy:
                    return 0
        reduction = 0
        if self.attached_tool and getattr(self.attached_tool, 'tool_retreat_reduction', 0) > 0:
            reduction += self.attached_tool.tool_retreat_reduction
        return max(0, self.retreat_cost - reduction)

    def has_mist_energy(self) -> bool:
        return any(getattr(e, 'effect_protection', False) for e in self.attached_energy)

    def is_ability_active(self, game_state=None) -> bool:
        """Returns True if this Pokémon has an Ability that is NOT suppressed by Stadiums/Abilities (e.g. Team Rocket's Watchtower, Psyduck Damp)."""
        if not self.ability:
            return False
        if game_state:
            # Team Rocket's Watchtower: Colorless Pokémon in play have no Abilities
            if (
                game_state.active_stadium
                and game_state.active_stadium.name == "Team Rocket's Watchtower"
                and self.element == EnergyType.COLORLESS
            ):
                return False
            # Psyduck (Damp): Pokémon in play lose Abilities that require self-KO (Cursed Blast)
            if self.ability.get("name") == "Cursed Blast":
                for pl in game_state.players:
                    for p in ([pl.active_pokemon] + pl.bench):
                        if p and p.ability and p.ability.get("name") == "Damp":
                            return False
        return True

    def has_ability(self, game_state=None) -> bool:
        return self.is_ability_active(game_state)

    def get_total_energy_units(self, game_state=None, player=None) -> int:
        total = 0
        behind_in_prizes = False
        if game_state and player:
            opp = game_state.get_opponent(player)
            behind_in_prizes = len(player.prize_cards) > len(opp.prize_cards)
        for e in self.attached_energy:
            if getattr(e, 'is_reversal', False) and behind_in_prizes and self.stage != "Basic" and not self.is_rule_box:
                total += 3
            elif getattr(e, 'is_stage2_double_rainbow', False) and self.stage == "Stage 2":
                total += 2
            elif getattr(e, 'is_evo_triple_colorless', False) and self.stage in ("Stage 1", "Stage 2"):
                total += 3
            else:
                total += getattr(e, 'energy_units', 1)
        return total

    def can_afford(self, cost: list, game_state=None, player=None, attack_name: str = None) -> bool:
        """Checks if the Pokémon has sufficient attached energy to pay an attack or retreat cost."""
        cost_copy = list(cost)

        # Bloodmoon Ursaluna ex: Seasoned Skill reduces Blood Moon cost by 1 Colorless per opponent Prize taken
        if (
            game_state and player
            and self.is_ability_active(game_state) and self.ability.get("name") == "Seasoned Skill"
            and (attack_name == "Blood Moon" or attack_name is None)
        ):
            opp = game_state.get_opponent(player)
            opp_prizes_taken = max(0, 6 - len(opp.prize_cards))
            for _ in range(opp_prizes_taken):
                if EnergyType.COLORLESS in cost_copy:
                    cost_copy.remove(EnergyType.COLORLESS)

        # Count special energies for Luminous Energy condition
        special_count = sum(1 for e in self.attached_energy if getattr(e, 'is_special', False))
        behind_in_prizes = False
        if game_state and player:
            opp = game_state.get_opponent(player)
            behind_in_prizes = len(player.prize_cards) > len(opp.prize_cards)

        # Counter Gain Tool: if behind in prizes, attacks cost 1 less Colorless
        if (
            attack_name is not None
            and behind_in_prizes
            and self.attached_tool
            and self.attached_tool.name == "Counter Gain"
            and EnergyType.COLORLESS in cost_copy
        ):
            cost_copy.remove(EnergyType.COLORLESS)

        colored_pool = []
        rainbow_count = 0
        total_units = 0
        for e in self.attached_energy:
            if getattr(e, 'is_reversal', False) and behind_in_prizes and self.stage != "Basic" and not self.is_rule_box:
                rainbow_count += 3
                total_units += 3
                continue
            if getattr(e, 'is_stage2_double_rainbow', False) and self.stage == "Stage 2":
                rainbow_count += 2
                total_units += 2
                continue
            if getattr(e, 'is_evo_triple_colorless', False) and self.stage in ("Stage 1", "Stage 2"):
                total_units += 3
                continue

            units = getattr(e, 'energy_units', 1)
            total_units += units
            if getattr(e, 'is_basic_rainbow', False):
                if self.stage == "Basic":
                    rainbow_count += units
            elif getattr(e, 'is_rainbow', False):
                # Luminous Energy only provides rainbow if NO other Special Energy is attached; Legacy Energy always provides rainbow
                if e.name != "Luminous Energy" or special_count == 1:
                    rainbow_count += units
            elif not getattr(e, 'is_special', False) or e.energy_type != EnergyType.COLORLESS:
                colored_pool.extend([e.energy_type] * units)

        # Sparkling Crystal ACE SPEC Tool: Tera Pokémon attacks cost 1 less Energy of any type
        discount_any = 0
        if (
            attack_name is not None
            and self.is_tera
            and self.attached_tool
            and self.attached_tool.name == "Sparkling Crystal"
        ):
            discount_any = 1

        unmet_colored = []
        for req in cost_copy[:]:
            if req != EnergyType.COLORLESS:
                if req in colored_pool:
                    colored_pool.remove(req)
                    cost_copy.remove(req)
                    total_units -= 1
                elif rainbow_count > 0:
                    rainbow_count -= 1
                    cost_copy.remove(req)
                    total_units -= 1
                else:
                    unmet_colored.append(req)
                    cost_copy.remove(req)

        # Apply Sparkling Crystal discount to unmet colored costs first, then Colorless costs
        if unmet_colored:
            if len(unmet_colored) <= discount_any:
                discount_any -= len(unmet_colored)
            else:
                return False

        colorless_needed = max(0, cost_copy.count(EnergyType.COLORLESS) - discount_any)
        return total_units >= colorless_needed

    def add_special_condition(self, condition: SpecialCondition, poison_dmg: int = 10, turn_applied: int = 0, verbose: bool = True, game_state=None):
        # Prevent special conditions if Ancient Booster Energy Capsule is attached to Ancient Pokemon
        if self.attached_tool and getattr(self.attached_tool, 'prevents_conditions', False) and (self.is_ancient or self.tag == "Ancient"):
            if verbose:
                print(f"  {self.name} is immune to Special Conditions due to Ancient Booster Energy Capsule!")
            return

        # Festival Grounds Stadium: Pokémon with any Energy attached can't be affected by Special Conditions
        if game_state and game_state.active_stadium and game_state.active_stadium.name == "Festival Grounds" and self.attached_energy:
            if verbose:
                print(f"  {self.name} is immune to Special Conditions due to Festival Grounds!")
            return

        # Sleep, Confusion, and Paralysis overwrite each other
        if condition in (SpecialCondition.ASLEEP, SpecialCondition.CONFUSED, SpecialCondition.PARALYZED):
            self.special_conditions.pop(SpecialCondition.ASLEEP, None)
            self.special_conditions.pop(SpecialCondition.CONFUSED, None)
            self.special_conditions.pop(SpecialCondition.PARALYZED, None)

        self.special_conditions[condition] = {
            "poison_damage": poison_dmg,
            "turn_applied": turn_applied
        }
        if verbose:
            print(f"  {self.name} is now {condition.value}!")

    def remove_special_condition(self, condition: SpecialCondition):
        self.special_conditions.pop(condition, None)

    def clear_special_conditions(self):
        self.special_conditions.clear()

    def is_asleep(self) -> bool:
        return SpecialCondition.ASLEEP in self.special_conditions

    def is_burned(self) -> bool:
        return SpecialCondition.BURNED in self.special_conditions

    def is_confused(self) -> bool:
        return SpecialCondition.CONFUSED in self.special_conditions

    def is_paralyzed(self) -> bool:
        return SpecialCondition.PARALYZED in self.special_conditions

    def is_poisoned(self) -> bool:
        return SpecialCondition.POISONED in self.special_conditions

    def clone(self):
        cloned = PokemonCard(
            name=self.name,
            hp=self.max_hp,
            attacks=self.attacks,
            stage=self.stage,
            evolves_from=self.evolves_from,
            element=self.element,
            weakness=self.weakness,
            resistance=self.resistance,
            retreat_cost=self.retreat_cost,
            prize_yield=self.prize_yield,
            is_rule_box=self.is_rule_box,
            tag=self.tag,
            ability=self.ability,
            is_tera=self.is_tera,
            is_ancient=self.is_ancient
        )
        cloned.damage_counters = self.damage_counters
        cloned.attached_energy = [e.clone() for e in self.attached_energy]
        if self.attached_tool:
            cloned.attached_tool = self.attached_tool.clone()
        cloned.special_conditions = {k: dict(v) for k, v in self.special_conditions.items()}
        cloned.turn_played = self.turn_played
        cloned.ability_used_this_turn = self.ability_used_this_turn
        cloned.moved_to_active_this_turn = self.moved_to_active_this_turn
        cloned.cannot_attack_turn = self.cannot_attack_turn
        if self.base_card:
            cloned.base_card = self.base_card.clone()
        return cloned


class TrainerCard(Card):
    def __init__(
        self,
        name: str,
        trainer_type: TrainerType,
        effect_description: str,
        tag: str = None,
        is_ace_spec: bool = False,
        tool_hp_boost: int = 0,
        tool_damage_boost: int = 0,
        tool_condition: str = None,
        tool_target: str = None,
        prevents_conditions: bool = False,
        tool_prize_reduction: int = 0,
        tool_retreat_reduction: int = 0
    ):
        super().__init__(name, CardType.TRAINER, is_ace_spec=is_ace_spec)
        self.trainer_type = trainer_type
        self.effect_description = effect_description
        self.tag = tag
        self.tool_hp_boost = tool_hp_boost
        self.tool_damage_boost = tool_damage_boost
        self.tool_condition = tool_condition
        self.tool_target = tool_target
        self.prevents_conditions = prevents_conditions
        self.tool_prize_reduction = tool_prize_reduction
        self.tool_retreat_reduction = tool_retreat_reduction

    @staticmethod
    def _discard_lowest_value(player, count: int = 1):
        """Smartly discards lowest-priority cards from hand instead of blindly popping index 0."""
        def discard_priority(card):
            # Lower score = discarded first
            if getattr(card, 'is_ace_spec', False):
                return 100
            if isinstance(card, PokemonCard):
                if card.stage in ("Stage 1", "Stage 2"):
                    return 80
                if card.is_rule_box:
                    return 70
                return 35
            if isinstance(card, TrainerCard):
                if card.trainer_type == TrainerType.SUPPORTER:
                    return 60
                if card.name in ("Rare Candy", "Super Rod", "Night Stretcher"):
                    return 55
                return 30
            if isinstance(card, EnergyCard):
                # Discard excess basic energy preferentially (great for Gardevoir/Ceruledge/Sada!)
                if not getattr(card, 'is_special', False):
                    return 10
                return 45
            return 25

        for _ in range(count):
            if not player.hand:
                break
            best_idx = min(range(len(player.hand)), key=lambda idx: discard_priority(player.hand[idx]))
            player.discard_pile.append(player.hand.pop(best_idx))

    @staticmethod
    def _choose_best_gust_index(game_state, player, opp) -> int:
        """Selects the highest-value opponent bench target to gust into the Active Spot."""
        if not opp.bench:
            return 0
        best_idx = 0
        best_val = -1e9
        attacker = player.active_pokemon
        for idx, b in enumerate(opp.bench):
            rem_hp = max(10, b.get_effective_max_hp() - b.damage_counters)
            # Prioritize multi-prize targets & KO-able targets
            val = b.prize_yield * 120 - (rem_hp * 0.4)
            if attacker and attacker.attacks:
                max_est = max(
                    (game_state.estimate_attack_damage(attacker, b, atk, player, opp)
                     for atk in attacker.attacks if attacker.can_afford(atk['cost'], game_state, player, atk['name'])),
                    default=0
                )
                if max_est >= rem_hp:
                    val += 250 * b.prize_yield
            if b.name in ("Fezandipiti ex", "Pidgeot ex", "Lillie's Clefairy ex", "Kirlia", "Drakloak", "Metang"):
                val += 60
            if val > best_val:
                best_val = val
                best_idx = idx
        return best_idx

    def use_effect(self, game_state, player, verbose: bool = True, target_args: tuple = ()):
        """Executes the specific trainer card effect (supporting explicit ISMCTS target_args when provided)."""
        if verbose:
            ace_str = " [ACE SPEC]" if self.is_ace_spec else ""
            print(f"Using {self.name}{ace_str}: {self.effect_description}")

        opp = game_state.get_opponent_player()

        # --- ACE SPEC ITEMS ---
        if self.name == "Prime Catcher":
            if opp.bench and player.bench:
                # 1. Gust opponent target (explicit target_args[0] or smart heuristic)
                if len(target_args) >= 1 and 0 <= target_args[0] < len(opp.bench):
                    gust_idx = target_args[0]
                else:
                    gust_idx = self._choose_best_gust_index(game_state, player, opp)
                opp_swapped = opp.bench.pop(gust_idx)
                opp.bench.append(opp.active_pokemon)
                opp.active_pokemon.clear_special_conditions()
                opp.active_pokemon = opp_swapped

                # 2. Switch own active (explicit target_args[1] or smart heuristic)
                if len(target_args) >= 2 and 0 <= target_args[1] < len(player.bench):
                    best_my_idx = target_args[1]
                else:
                    best_my_idx = max(
                        range(len(player.bench)),
                        key=lambda idx: (
                            len(player.bench[idx].attached_energy) * 30
                            + (50 if player.bench[idx].is_rule_box else 0)
                            - player.bench[idx].damage_counters * 0.2
                        )
                    )
                my_swapped = player.bench.pop(best_my_idx)
                player.bench.append(player.active_pokemon)
                player.active_pokemon.clear_special_conditions()
                player.active_pokemon.cannot_attack_turn = -1
                player.active_pokemon = my_swapped
                player.active_pokemon.moved_to_active_this_turn = True

                if verbose:
                    print(f"  Prime Catcher gusted {opp_swapped.name} and switched active to {my_swapped.name}!")

        elif self.name == "Unfair Stamp":
            for p in [player, opp]:
                p.deck.extend(p.hand)
                p.hand = []
                p.shuffle_deck()
            drawn_player = player.draw_cards(5)
            drawn_opp = opp.draw_cards(2)
            if verbose:
                print(f"  Unfair Stamp shuffled hands: {player.name} drew {len(drawn_player)}, {opp.name} drew {len(drawn_opp)}.")

        elif self.name == "Master Ball":
            best_i = game_state._choose_pokemon_from_deck(player)
            if best_i is not None:
                found = player.deck.pop(best_i)
                player.hand.append(found)
                if verbose:
                    print(f"  Master Ball searched {found.name} into hand.")
            player.shuffle_deck()

        elif self.name == "Secret Box":
            if len(player.hand) >= 3:
                self._discard_lowest_value(player, 3)
                for t_type in [TrainerType.ITEM, TrainerType.TOOL, TrainerType.SUPPORTER, TrainerType.STADIUM]:
                    for i, c in enumerate(player.deck):
                        if isinstance(c, TrainerCard) and c.trainer_type == t_type and c.name != "Secret Box":
                            found = player.deck.pop(i)
                            player.hand.append(found)
                            if verbose:
                                print(f"  Secret Box found {found.name} ({t_type.value}).")
                            break
            player.shuffle_deck()

        elif self.name == "Max Rod":
            recoverable = [c for c in player.discard_pile if isinstance(c, PokemonCard) or (isinstance(c, EnergyCard) and not getattr(c, 'is_special', False))]
            for c in recoverable[:5]:
                player.discard_pile.remove(c)
                player.hand.append(c)
            if verbose and recoverable:
                print(f"  Max Rod returned {min(5, len(recoverable))} card(s) from discard to hand.")

        # --- STANDARD TRAINERS ---
        elif self.name == "Professor's Research":
            player.discard_pile.extend(player.hand)
            player.hand = []
            player.draw_cards(7)
            if verbose:
                print(f"{player.name} discarded their hand and drew 7 new cards.")

        elif self.name == "Lillie's Determination":
            player.deck.extend(player.hand)
            player.hand = []
            player.shuffle_deck()
            draw_n = 8 if len(player.prize_cards) == 6 else 6
            drawn = player.draw_cards(draw_n)
            if verbose:
                print(f"{player.name} used Lillie's Determination and drew {len(drawn)} cards.")

        elif self.name == "Arven":
            for t_type in (TrainerType.ITEM, TrainerType.TOOL):
                for i, c in enumerate(player.deck):
                    if isinstance(c, TrainerCard) and c.trainer_type == t_type:
                        found = player.deck.pop(i)
                        player.hand.append(found)
                        if verbose:
                            print(f"  Arven searched {found.name} ({t_type.value}).")
                        break
            player.shuffle_deck()

        elif self.name == "Crispin":
            found_types = set()
            chosen = []
            for i in range(len(player.deck) - 1, -1, -1):
                if len(chosen) >= 2:
                    break
                c = player.deck[i]
                if isinstance(c, EnergyCard) and not getattr(c, 'is_special', False) and c.energy_type not in found_types:
                    found_types.add(c.energy_type)
                    chosen.append(player.deck.pop(i))
            if chosen:
                # Attach first to Active or best attacker, put second in hand
                attach_e = chosen[0]
                target = player.active_pokemon or (player.bench[0] if player.bench else None)
                if target:
                    target.attached_energy.append(attach_e)
                    if verbose:
                        print(f"  Crispin attached {attach_e.name} to {target.name}.")
                else:
                    player.hand.append(attach_e)
                if len(chosen) > 1:
                    player.hand.append(chosen[1])
                    if verbose:
                        print(f"  Crispin put {chosen[1].name} into hand.")
            player.shuffle_deck()

        elif self.name == "Ciphermaniac's Codebreaking":
            # Search up to 2 high-value cards and place them on top of deck
            has_slowking = any(p and p.name in ("Slowpoke", "Slowking") for p in ([player.active_pokemon] + player.bench))
            picked = []
            for _ in range(2):
                best_i = None
                best_score = -1
                for i, c in enumerate(player.deck):
                    sc = 10
                    if has_slowking and isinstance(c, PokemonCard) and not c.is_rule_box and c.attacks:
                        max_atk = max((a.get('damage', 0) + a.get('bonus_vs_tera', 0) + (220 if a.get('multi_target_count', 0) >= 3 else 0) for a in c.attacks), default=0)
                        if max_atk >= 150 and len(picked) == 0:
                            sc = 500 + max_atk
                    elif isinstance(c, PokemonCard) and c.stage in ("Stage 1", "Stage 2"):
                        sc = 120
                    elif isinstance(c, TrainerCard) and c.name in ("Rare Candy", "Professor's Research", "Boss's Orders", "Prime Catcher"):
                        sc = 100
                    elif isinstance(c, EnergyCard):
                        sc = 60
                    if sc > best_score:
                        best_score = sc
                        best_i = i
                if best_i is not None:
                    picked.append(player.deck.pop(best_i))
            player.shuffle_deck()
            # Put picked cards on top of deck (picked[0] on very top)
            for card in reversed(picked):
                player.deck.insert(0, card)
            player.known_top_deck_count = len(picked)
            if verbose and picked:
                print(f"  Ciphermaniac's Codebreaking stacked {', '.join(c.name for c in picked)} on top of deck.")

        elif self.name == "Cyrano":
            found = 0
            for i in range(len(player.deck) - 1, -1, -1):
                if found >= 3:
                    break
                c = player.deck[i]
                if isinstance(c, PokemonCard) and c.is_rule_box:
                    player.hand.append(player.deck.pop(i))
                    found += 1
            player.shuffle_deck()
            if verbose:
                print(f"  Cyrano searched {found} Pokémon ex into hand.")

        elif self.name == "Lana's Aid":
            recoverable = [
                c for c in player.discard_pile
                if (isinstance(c, PokemonCard) and not c.is_rule_box)
                or (isinstance(c, EnergyCard) and not getattr(c, 'is_special', False))
            ]
            for c in recoverable[:3]:
                player.discard_pile.remove(c)
                player.hand.append(c)
            if verbose and recoverable:
                print(f"  Lana's Aid returned {min(3, len(recoverable))} card(s) to hand.")

        elif self.name == "Dusk Ball":
            if player.deck:
                count = min(7, len(player.deck))
                bottom_7 = [player.deck.pop() for _ in range(count)]
                taken = None
                remaining = []
                for c in bottom_7:
                    if taken is None and isinstance(c, PokemonCard):
                        taken = c
                        player.hand.append(c)
                    else:
                        remaining.append(c)
                player.deck.extend(remaining)
                if verbose and taken:
                    print(f"  Dusk Ball found {taken.name} from bottom 7 cards.")

        elif self.name == "Wondrous Patch":
            psychic_bench = [b for b in player.bench if b and b.element == EnergyType.PSYCHIC]
            if psychic_bench:
                for i, c in enumerate(player.discard_pile):
                    if isinstance(c, EnergyCard) and c.energy_type == EnergyType.PSYCHIC and not getattr(c, 'is_special', False):
                        e = player.discard_pile.pop(i)
                        target = max(psychic_bench, key=lambda b: (1 if b.is_rule_box else 0, -len(b.attached_energy)))
                        target.attached_energy.append(e)
                        if verbose:
                            print(f"  Wondrous Patch attached {e.name} to benched {target.name}.")
                        break

        elif self.name == "Boss's Orders":
            if opp.bench:
                if len(target_args) >= 1 and 0 <= target_args[0] < len(opp.bench):
                    gust_idx = target_args[0]
                else:
                    gust_idx = self._choose_best_gust_index(game_state, player, opp)
                swapped_in = opp.bench.pop(gust_idx)
                opp.bench.append(opp.active_pokemon)
                opp.active_pokemon.clear_special_conditions()
                opp.active_pokemon = swapped_in
                if verbose:
                    print(f"{player.name} used Boss's Orders to gust {swapped_in.name} into the Active Spot!")

        elif self.name == "Counter Catcher":
            if opp.bench and len(player.prize_cards) > len(opp.prize_cards):
                if len(target_args) >= 1 and 0 <= target_args[0] < len(opp.bench):
                    gust_idx = target_args[0]
                else:
                    gust_idx = self._choose_best_gust_index(game_state, player, opp)
                swapped_in = opp.bench.pop(gust_idx)
                opp.bench.append(opp.active_pokemon)
                opp.active_pokemon.clear_special_conditions()
                opp.active_pokemon = swapped_in
                if verbose:
                    print(f"{player.name} used Counter Catcher to gust {swapped_in.name} into the Active Spot!")

        elif self.name == "Iono":
            for p in [player, opp]:
                p.deck.extend(p.hand)
                p.hand = []
                p.shuffle_deck()
                drawn = p.draw_cards(len(p.prize_cards))
                if verbose:
                    print(f"{p.name} shuffled hand into deck and drew {len(drawn)} cards ({len(p.prize_cards)} prizes left).")

        elif self.name == "Professor Sada's Vitality":
            ancient_pokemon = [p for p in ([player.active_pokemon] + player.bench) if p and (p.is_ancient or p.tag == "Ancient")]
            basic_energies = [c for c in player.discard_pile if isinstance(c, EnergyCard) and not getattr(c, 'is_special', False)]
            attached_count = 0
            for target in ancient_pokemon[:2]:
                if basic_energies:
                    energy = basic_energies.pop(0)
                    player.discard_pile.remove(energy)
                    target.attached_energy.append(energy)
                    attached_count += 1
                    if verbose:
                        print(f"{player.name} attached {energy.name} from discard to Ancient {target.name}.")
            if attached_count > 0:
                drawn = player.draw_cards(3)
                if verbose:
                    print(f"{player.name} drew {len(drawn)} cards with Professor Sada's Vitality.")

        elif self.name == "Nest Ball":
            max_b = player.get_max_bench_size(game_state)
            if len(player.bench) < max_b:
                for i, c in enumerate(player.deck):
                    if isinstance(c, PokemonCard) and c.stage == "Basic":
                        benched = player.deck.pop(i)
                        benched.turn_played = game_state.turn_number
                        player.bench.append(benched)
                        if verbose:
                            print(f"{player.name} searched deck with Nest Ball and benched {benched.name}.")
                        break
            player.shuffle_deck()

        elif self.name == "Buddy-Buddy Poffin":
            max_b = player.get_max_bench_size(game_state)
            for _ in range(2):
                if len(player.bench) >= max_b:
                    break
                for i, c in enumerate(player.deck):
                    if isinstance(c, PokemonCard) and c.stage == "Basic" and c.max_hp <= 70:
                        benched = player.deck.pop(i)
                        benched.turn_played = game_state.turn_number
                        player.bench.append(benched)
                        if verbose:
                            print(f"{player.name} benched {benched.name} (HP: {benched.max_hp}) with Buddy-Buddy Poffin.")
                        break
            player.shuffle_deck()

        elif self.name == "Ultra Ball":
            if len(player.hand) >= 2:
                self._discard_lowest_value(player, 2)
                best_i = game_state._choose_pokemon_from_deck(player)
                if best_i is not None:
                    found = player.deck.pop(best_i)
                    player.hand.append(found)
                    if verbose:
                        print(f"{player.name} used Ultra Ball to search {found.name} into hand.")
            player.shuffle_deck()

        elif self.name == "Super Rod":
            recoverable = [c for c in player.discard_pile if isinstance(c, PokemonCard) or (isinstance(c, EnergyCard) and not getattr(c, 'is_special', False))]
            to_recover = recoverable[:3]
            for c in to_recover:
                player.discard_pile.remove(c)
                player.deck.append(c)
            player.shuffle_deck()
            if verbose and to_recover:
                print(f"{player.name} shuffled {len(to_recover)} card(s) from discard back into deck with Super Rod.")

        elif self.name == "Electric Generator":
            top_5 = [player.deck.pop(0) for _ in range(min(5, len(player.deck)))]
            benched_lightning = [p for p in player.bench if p and p.element == EnergyType.LIGHTNING]
            attached = 0
            remaining = []
            for c in top_5:
                if isinstance(c, EnergyCard) and c.energy_type == EnergyType.LIGHTNING and attached < 2 and benched_lightning:
                    target = benched_lightning[attached % len(benched_lightning)]
                    target.attached_energy.append(c)
                    attached += 1
                    if verbose:
                        print(f"Electric Generator attached {c.name} to {target.name}.")
                else:
                    remaining.append(c)
            player.deck.extend(remaining)
            player.shuffle_deck()

        elif self.name == "Switch":
            if player.bench:
                if len(target_args) >= 1 and 0 <= target_args[0] < len(player.bench):
                    best_my_idx = target_args[0]
                else:
                    best_my_idx = max(
                        range(len(player.bench)),
                        key=lambda idx: (
                            len(player.bench[idx].attached_energy) * 30
                            + (50 if player.bench[idx].is_rule_box else 0)
                            - player.bench[idx].damage_counters * 0.2
                        )
                    )
                swapped = player.bench.pop(best_my_idx)
                player.bench.append(player.active_pokemon)
                player.active_pokemon.clear_special_conditions()
                player.active_pokemon.cannot_attack_turn = -1
                player.active_pokemon = swapped
                player.active_pokemon.moved_to_active_this_turn = True
                if verbose:
                    print(f"{player.name} used Switch: {swapped.name} is now Active.")

        elif self.name == "Rare Candy":
            if player.turns_taken >= 1:
                stage2_in_hand = [c for c in player.hand if isinstance(c, PokemonCard) and c.stage == "Stage 2"]
                targets = [player.active_pokemon] + player.bench
                for s2 in stage2_in_hand:
                    for t_idx, target in enumerate(targets):
                        if (
                            target and target.stage == "Basic"
                            and target.turn_played < game_state.turn_number
                            and game_state._is_valid_rare_candy_pair(target, s2)
                        ):
                            player.hand.remove(s2)
                            if t_idx == 0:
                                base = player.active_pokemon
                                player.active_pokemon = s2
                            else:
                                base = player.bench[t_idx - 1]
                                player.bench[t_idx - 1] = s2
                            s2.damage_counters = base.damage_counters
                            s2.attached_energy = base.attached_energy
                            s2.attached_tool = base.attached_tool
                            s2.base_card = base
                            s2.turn_played = game_state.turn_number
                            s2.clear_special_conditions()
                            if verbose:
                                print(f"{player.name} used Rare Candy to evolve {base.name} directly into {s2.name}!")
                            if s2.ability and s2.ability.get("type") == "on_evolve":
                                game_state.trigger_on_evolve_ability(s2, player, verbose)
                            return

        elif self.name == "Artazon":
            max_b = player.get_max_bench_size(game_state)
            if len(player.bench) < max_b:
                for i, c in enumerate(player.deck):
                    if isinstance(c, PokemonCard) and c.stage == "Basic" and not c.is_rule_box:
                        benched = player.deck.pop(i)
                        benched.turn_played = game_state.turn_number
                        player.bench.append(benched)
                        if verbose:
                            print(f"{player.name} used Stadium Artazon to search and bench {benched.name}.")
                        break
            player.shuffle_deck()

        elif self.name == "Academy at Night":
            if player.hand:
                # Prioritize placing a high-damage non-Rule Box Pokémon on top for Slowking's Seek Inspiration
                best_idx = 0
                best_score = -1
                for i, c in enumerate(player.hand):
                    sc = 10
                    if isinstance(c, PokemonCard) and not c.is_rule_box and c.attacks:
                        max_atk = max((a.get('damage', 0) + a.get('bonus_vs_tera', 0) + (220 if a.get('multi_target_count', 0) >= 3 else 0) for a in c.attacks), default=0)
                        sc = 100 + max_atk
                    if sc > best_score:
                        best_score = sc
                        best_idx = i
                top_card = player.hand.pop(best_idx)
                player.deck.insert(0, top_card)
                player.known_top_deck_count = min(len(player.deck), player.known_top_deck_count + 1)
                if verbose:
                    print(f"  Academy at Night placed {top_card.name} on top of {player.name}'s deck.")

        elif self.name == "Dangerous Laser":
            if opp.active_pokemon and not opp.active_pokemon.has_mist_energy():
                opp.active_pokemon.add_special_condition(SpecialCondition.BURNED, verbose=verbose, game_state=game_state)
                opp.active_pokemon.add_special_condition(SpecialCondition.CONFUSED, verbose=verbose, game_state=game_state)
                if verbose:
                    print(f"  Dangerous Laser left {opp.active_pokemon.name} Burned and Confused!")

        elif self.name == "Precious Trolley":
            max_b = player.get_max_bench_size(game_state)
            for i in range(len(player.deck) - 1, -1, -1):
                if len(player.bench) >= max_b:
                    break
                c = player.deck[i]
                if isinstance(c, PokemonCard) and c.stage == "Basic":
                    benched = player.deck.pop(i)
                    benched.turn_played = game_state.turn_number
                    player.bench.append(benched)
                    if verbose:
                        print(f"  Precious Trolley benched {benched.name}.")
            player.shuffle_deck()

        elif self.name == "Night Stretcher":
            # Prefer recovering Pokémon first, else Basic Energy
            best_i = None
            for i, c in enumerate(player.discard_pile):
                if isinstance(c, PokemonCard):
                    best_i = i
                    break
            if best_i is None:
                for i, c in enumerate(player.discard_pile):
                    if isinstance(c, EnergyCard) and not getattr(c, 'is_special', False):
                        best_i = i
                        break
            if best_i is not None:
                found = player.discard_pile.pop(best_i)
                player.hand.append(found)
                if verbose:
                    print(f"  Night Stretcher put {found.name} from discard into hand.")

        elif self.name == "Earthen Vessel":
            if len(player.hand) >= 1:
                self._discard_lowest_value(player, 1)
                found_e = 0
                for i in range(len(player.deck) - 1, -1, -1):
                    if found_e >= 2:
                        break
                    c = player.deck[i]
                    if isinstance(c, EnergyCard) and not getattr(c, 'is_special', False):
                        e = player.deck.pop(i)
                        player.hand.append(e)
                        found_e += 1
                player.shuffle_deck()
                if verbose:
                    print(f"  Earthen Vessel searched {found_e} Basic Energy into hand.")

        elif self.name == "Bug Catching Set":
            top_7 = [player.deck.pop(0) for _ in range(min(7, len(player.deck)))]
            taken = 0
            remaining = []
            for c in top_7:
                if taken < 2 and ((isinstance(c, PokemonCard) and c.element == EnergyType.GRASS) or (isinstance(c, EnergyCard) and c.energy_type == EnergyType.GRASS)):
                    player.hand.append(c)
                    taken += 1
                    if verbose:
                        print(f"  Bug Catching Set took {c.name} into hand.")
                else:
                    remaining.append(c)
            player.deck.extend(remaining)
            player.shuffle_deck()

        elif self.name == "Grand Tree":
            targets = [player.active_pokemon] + player.bench
            for t_idx, target in enumerate(targets):
                if target and target.stage == "Basic":
                    for i, c in enumerate(player.deck):
                        if isinstance(c, PokemonCard) and c.stage == "Stage 1" and c.evolves_from == target.name:
                            s1 = player.deck.pop(i)
                            s1.damage_counters = target.damage_counters
                            s1.attached_energy = target.attached_energy
                            s1.attached_tool = target.attached_tool
                            s1.base_card = target
                            s1.turn_played = game_state.turn_number
                            s1.clear_special_conditions()
                            if t_idx == 0:
                                player.active_pokemon = s1
                            else:
                                player.bench[t_idx - 1] = s1
                            if verbose:
                                print(f"  Grand Tree evolved {target.name} into {s1.name}!")
                            for j, s2_c in enumerate(player.deck):
                                if isinstance(s2_c, PokemonCard) and s2_c.stage == "Stage 2" and s2_c.evolves_from == s1.name:
                                    s2 = player.deck.pop(j)
                                    s2.damage_counters = s1.damage_counters
                                    s2.attached_energy = s1.attached_energy
                                    s2.attached_tool = s1.attached_tool
                                    s2.base_card = s1
                                    s2.turn_played = game_state.turn_number
                                    s2.clear_special_conditions()
                                    if t_idx == 0:
                                        player.active_pokemon = s2
                                    else:
                                        player.bench[t_idx - 1] = s2
                                    if verbose:
                                        print(f"  Grand Tree further evolved {s1.name} into {s2.name}!")
                                    break
                            player.shuffle_deck()
                            return

        # --- DECEMBER 2026 STANDARD FORMAT (H/I/J) STAPLES ---
        elif self.name == "Poké Pad":
            best_i = None
            in_play_names = {p.name for p in ([player.active_pokemon] + player.bench) if p}
            best_sc = -1
            for i, c in enumerate(player.deck):
                if isinstance(c, PokemonCard) and not c.is_rule_box:
                    sc = 120 if (c.stage in ("Stage 1", "Stage 2") and c.evolves_from in in_play_names) else (80 if c.stage == "Basic" else 50)
                    if sc > best_sc:
                        best_sc = sc
                        best_i = i
            if best_i is not None:
                found = player.deck.pop(best_i)
                player.hand.append(found)
                if verbose:
                    print(f"  Poké Pad searched non-Rule Box Pokémon {found.name} into hand.")
            player.shuffle_deck()

        elif self.name == "Mega Signal":
            for i, c in enumerate(player.deck):
                if isinstance(c, PokemonCard) and c.name.startswith("Mega ") and c.name.endswith(" ex"):
                    found = player.deck.pop(i)
                    player.hand.append(found)
                    if verbose:
                        print(f"  Mega Signal searched {found.name} into hand.")
                    break
            player.shuffle_deck()

        elif self.name == "N's PP Up":
            n_bench = [b for b in player.bench if b and (b.tag == "N" or b.name.startswith("N's "))]
            if n_bench:
                for i, c in enumerate(player.discard_pile):
                    if isinstance(c, EnergyCard) and not getattr(c, 'is_special', False):
                        e = player.discard_pile.pop(i)
                        target = max(n_bench, key=lambda b: (1 if b.is_rule_box else 0, -len(b.attached_energy)))
                        target.attached_energy.append(e)
                        if verbose:
                            print(f"  N's PP Up attached {e.name} from discard to benched {target.name}.")
                        break

        elif self.name == "Brilliant Blender":
            # Discard up to 5 cards from deck (prioritize Basic Energy for Ceruledge / Blaziken / N's PP Up)
            discarded = 0
            for i in range(len(player.deck) - 1, -1, -1):
                if discarded >= 5:
                    break
                c = player.deck[i]
                if isinstance(c, EnergyCard) and not getattr(c, 'is_special', False):
                    player.discard_pile.append(player.deck.pop(i))
                    discarded += 1
            player.shuffle_deck()
            if verbose:
                print(f"  Brilliant Blender discarded {discarded} card(s) from deck.")

        elif self.name == "Carmine":
            player.discard_pile.extend(player.hand)
            player.hand = []
            drawn = player.draw_cards(5)
            if verbose:
                print(f"  Carmine discarded hand and drew {len(drawn)} cards.")

        elif self.name == "Judge":
            for p in [player, opp]:
                p.deck.extend(p.hand)
                p.hand = []
                p.shuffle_deck()
                drawn = p.draw_cards(4)
                if verbose:
                    print(f"  Judge: {p.name} shuffled hand and drew {len(drawn)} cards.")

        elif self.name == "Hilda":
            # Search 1 Evolution Pokémon + 1 Energy card
            in_play_names = {p.name for p in ([player.active_pokemon] + player.bench) if p}
            evo_idx = None
            for i, c in enumerate(player.deck):
                if isinstance(c, PokemonCard) and c.stage in ("Stage 1", "Stage 2"):
                    if c.evolves_from in in_play_names:
                        evo_idx = i
                        break
                    if evo_idx is None:
                        evo_idx = i
            if evo_idx is not None:
                found_p = player.deck.pop(evo_idx)
                player.hand.append(found_p)
                if verbose:
                    print(f"  Hilda searched Evolution {found_p.name}.")
            for i, c in enumerate(player.deck):
                if isinstance(c, EnergyCard):
                    found_e = player.deck.pop(i)
                    player.hand.append(found_e)
                    if verbose:
                        print(f"  Hilda searched Energy {found_e.name}.")
                    break
            player.shuffle_deck()

        elif self.name == "Dawn":
            # Search 1 Basic, 1 Stage 1, and 1 Stage 2 Pokémon
            for stage_req in ("Basic", "Stage 1", "Stage 2"):
                for i, c in enumerate(player.deck):
                    if isinstance(c, PokemonCard) and c.stage == stage_req:
                        found = player.deck.pop(i)
                        player.hand.append(found)
                        if verbose:
                            print(f"  Dawn searched {stage_req} {found.name}.")
                        break
            player.shuffle_deck()

        elif self.name == "Brock's Scouting":
            # Prefer an Evolution that evolves something in play, else up to 2 Basic Pokémon
            in_play_names = {p.name for p in ([player.active_pokemon] + player.bench) if p}
            evo_idx = next((i for i, c in enumerate(player.deck) if isinstance(c, PokemonCard) and c.stage in ("Stage 1", "Stage 2") and c.evolves_from in in_play_names), None)
            if evo_idx is not None:
                found = player.deck.pop(evo_idx)
                player.hand.append(found)
                if verbose:
                    print(f"  Brock's Scouting searched Evolution {found.name}.")
            else:
                taken = 0
                for i in range(len(player.deck) - 1, -1, -1):
                    if taken >= 2:
                        break
                    if isinstance(player.deck[i], PokemonCard) and player.deck[i].stage == "Basic":
                        found = player.deck.pop(i)
                        player.hand.append(found)
                        taken += 1
                        if verbose:
                            print(f"  Brock's Scouting searched Basic {found.name}.")
            player.shuffle_deck()

        elif self.name == "Colress's Tenacity":
            for i, c in enumerate(player.deck):
                if isinstance(c, TrainerCard) and c.trainer_type == TrainerType.STADIUM:
                    player.hand.append(player.deck.pop(i))
                    break
            for i, c in enumerate(player.deck):
                if isinstance(c, EnergyCard):
                    player.hand.append(player.deck.pop(i))
                    break
            player.shuffle_deck()

        elif self.name == "Kieran":
            # Choose +30 damage vs Pokémon ex if active can attack, otherwise switch active
            if player.active_pokemon and opp.active_pokemon and opp.active_pokemon.is_rule_box:
                game_state.kieran_bonus_this_turn = True
                if verbose:
                    print(f"  Kieran boosted {player.name}'s attacks by +30 vs opponent's Active Pokémon ex!")
            elif player.bench:
                best_my_idx = max(range(len(player.bench)), key=lambda idx: len(player.bench[idx].attached_energy) * 30 - player.bench[idx].damage_counters * 0.2)
                swapped = player.bench.pop(best_my_idx)
                player.bench.append(player.active_pokemon)
                player.active_pokemon.clear_special_conditions()
                player.active_pokemon.cannot_attack_turn = -1
                player.active_pokemon = swapped
                player.active_pokemon.moved_to_active_this_turn = True
                if verbose:
                    print(f"  Kieran switched {swapped.name} to Active!")

        elif self.name == "Pokégear 3.0":
            top_7 = [player.deck.pop(0) for _ in range(min(7, len(player.deck)))]
            taken = None
            remaining = []
            for c in top_7:
                if taken is None and isinstance(c, TrainerCard) and c.trainer_type == TrainerType.SUPPORTER:
                    taken = c
                    player.hand.append(c)
                else:
                    remaining.append(c)
            player.deck.extend(remaining)
            player.shuffle_deck()
            if verbose and taken:
                print(f"  Pokégear 3.0 found Supporter {taken.name}.")

        elif self.name == "Sacred Ash":
            pokes = [c for c in player.discard_pile if isinstance(c, PokemonCard)][:5]
            for c in pokes:
                player.discard_pile.remove(c)
                player.deck.append(c)
            player.shuffle_deck()
            if verbose and pokes:
                print(f"  Sacred Ash shuffled {len(pokes)} Pokémon from discard into deck.")

        elif self.name == "Energy Retrieval":
            energies = [c for c in player.discard_pile if isinstance(c, EnergyCard) and not getattr(c, 'is_special', False)][:2]
            for e in energies:
                player.discard_pile.remove(e)
                player.hand.append(e)
            if verbose and energies:
                print(f"  Energy Retrieval returned {len(energies)} Basic Energy to hand.")

        elif self.name == "Energy Switch":
            # Move 1 Basic Energy from a benched Pokémon with spare energy to the Active (or vice versa if Active can't attack)
            if player.active_pokemon and player.bench:
                donor = next((b for b in player.bench if any(not getattr(e, 'is_special', False) for e in b.attached_energy)), None)
                if donor:
                    e = next(e for e in donor.attached_energy if not getattr(e, 'is_special', False))
                    donor.attached_energy.remove(e)
                    player.active_pokemon.attached_energy.append(e)
                    if verbose:
                        print(f"  Energy Switch moved {e.name} from {donor.name} to {player.active_pokemon.name}.")

        else:
            # Generic Standard Trainer text-driven fallback so all 240+ Standard Trainers play meaningfully!
            desc = (self.effect_description or "").lower()
            if "shuffle your hand into your deck" in desc:
                m = re.search(r'draw (\d+) card', desc)
                draw_n = int(m.group(1)) if m else 4
                player.deck.extend(player.hand)
                player.hand = []
                player.shuffle_deck()
                player.draw_cards(draw_n)
            elif "discard your hand" in desc and "draw" in desc:
                m = re.search(r'draw (\d+) card', desc)
                draw_n = int(m.group(1)) if m else 5
                player.discard_pile.extend(player.hand)
                player.hand = []
                player.draw_cards(draw_n)
            elif re.search(r'draw (\d+) card', desc):
                m = re.search(r'draw (\d+) card', desc)
                player.draw_cards(int(m.group(1)))
            elif re.search(r'heal (\d+) damage', desc):
                m = re.search(r'heal (\d+) damage', desc)
                heal_amt = int(m.group(1))
                in_play = [p for p in ([player.active_pokemon] + player.bench) if p and p.damage_counters > 0]
                if in_play:
                    tgt = max(in_play, key=lambda p: p.damage_counters)
                    tgt.damage_counters = max(0, tgt.damage_counters - heal_amt)
            elif "search your deck for" in desc and "energy" in desc:
                for i, c in enumerate(player.deck):
                    if isinstance(c, EnergyCard):
                        player.hand.append(player.deck.pop(i))
                        break
                player.shuffle_deck()
            elif "search your deck for" in desc and "pokémon" in desc:
                best_i = game_state._choose_pokemon_from_deck(player)
                if best_i is not None:
                    player.hand.append(player.deck.pop(best_i))
                player.shuffle_deck()
            elif "switch in 1 of your opponent's benched" in desc and opp.bench:
                gust_idx = self._choose_best_gust_index(game_state, player, opp)
                swapped_in = opp.bench.pop(gust_idx)
                opp.bench.append(opp.active_pokemon)
                opp.active_pokemon.clear_special_conditions()
                opp.active_pokemon = swapped_in
            elif "switch your active pokémon" in desc and player.bench:
                swapped = player.bench.pop(0)
                player.bench.append(player.active_pokemon)
                player.active_pokemon.clear_special_conditions()
                player.active_pokemon.cannot_attack_turn = -1
                player.active_pokemon = swapped
                player.active_pokemon.moved_to_active_this_turn = True

    def clone(self):
        return TrainerCard(
            name=self.name,
            trainer_type=self.trainer_type,
            effect_description=self.effect_description,
            tag=self.tag,
            is_ace_spec=self.is_ace_spec,
            tool_hp_boost=self.tool_hp_boost,
            tool_damage_boost=self.tool_damage_boost,
            tool_condition=self.tool_condition,
            tool_target=self.tool_target,
            prevents_conditions=self.prevents_conditions,
            tool_prize_reduction=self.tool_prize_reduction,
            tool_retreat_reduction=self.tool_retreat_reduction
        )


class EnergyCard(Card):
    def __init__(
        self,
        name: str,
        energy_type: EnergyType,
        is_special: bool = False,
        energy_units: int = 1,
        damage_modifier: int = 0,
        on_attach_switch: bool = False,
        effect_protection: bool = False,
        is_rainbow: bool = False,
        is_reversal: bool = False,
        is_ace_spec: bool = False,
        is_basic_rainbow: bool = False,
        is_stage2_double_rainbow: bool = False,
        is_evo_triple_colorless: bool = False,
        prize_reduction: int = 0,
        on_attach_draw: int = 0
    ):
        super().__init__(name, CardType.ENERGY, is_ace_spec=is_ace_spec)
        self.energy_type = energy_type
        self.is_special = is_special
        self.energy_units = energy_units
        self.damage_modifier = damage_modifier
        self.on_attach_switch = on_attach_switch
        self.effect_protection = effect_protection
        self.is_rainbow = is_rainbow
        self.is_reversal = is_reversal
        self.is_basic_rainbow = is_basic_rainbow
        self.is_stage2_double_rainbow = is_stage2_double_rainbow
        self.is_evo_triple_colorless = is_evo_triple_colorless
        self.prize_reduction = prize_reduction
        self.on_attach_draw = on_attach_draw

    def clone(self):
        return EnergyCard(
            name=self.name,
            energy_type=self.energy_type,
            is_special=self.is_special,
            energy_units=self.energy_units,
            damage_modifier=self.damage_modifier,
            on_attach_switch=self.on_attach_switch,
            effect_protection=self.effect_protection,
            is_rainbow=self.is_rainbow,
            is_reversal=self.is_reversal,
            is_ace_spec=self.is_ace_spec,
            is_basic_rainbow=self.is_basic_rainbow,
            is_stage2_double_rainbow=self.is_stage2_double_rainbow,
            is_evo_triple_colorless=self.is_evo_triple_colorless,
            prize_reduction=self.prize_reduction,
            on_attach_draw=self.on_attach_draw
        )


# ============================================================================
# 3. Card Factory
# ============================================================================

class CardFactory:
    def __init__(self, json_path: str = "cards.json"):
        resolved_path = json_path
        if not os.path.exists(resolved_path):
            candidate = os.path.join(os.path.dirname(os.path.abspath(__file__)), os.path.basename(json_path))
            if os.path.exists(candidate):
                resolved_path = candidate
        if os.path.exists(resolved_path):
            with open(resolved_path, "r", encoding="utf-8") as f:
                self.cards_data = json.load(f)
        else:
            self.cards_data = []

        self.cards_by_name = {c["name"]: c for c in self.cards_data}
        # Precompute Stage 2 -> Basic evolution lookup for strict Rare Candy validation
        self.stage2_to_basic: Dict[str, str] = {}
        for c in self.cards_data:
            if c.get("card_type") == "Pokemon" and c.get("stage") == "Stage 2":
                s1_name = c.get("evolves_from")
                s1_data = self.cards_by_name.get(s1_name, {}) if s1_name else {}
                basic_name = s1_data.get("evolves_from")
                if basic_name:
                    self.stage2_to_basic[c["name"]] = basic_name

    def create_card(self, card_name: str) -> Card:
        if card_name not in self.cards_by_name:
            raise ValueError(f"Card '{card_name}' not found in database.")

        card_info = self.cards_by_name[card_name]
        card_type = card_info.get("card_type")

        if card_type == "Pokemon":
            element_str = card_info.get("element", "Colorless").upper()
            element = getattr(EnergyType, element_str, EnergyType.COLORLESS)

            weakness_str = card_info.get("weakness")
            weakness = getattr(EnergyType, weakness_str.upper(), None) if weakness_str else None

            resistance_str = card_info.get("resistance")
            resistance = getattr(EnergyType, resistance_str.upper(), None) if resistance_str else None

            attacks = []
            for atk in card_info.get("attacks", []):
                cost = [getattr(EnergyType, c.upper(), EnergyType.COLORLESS) for c in atk.get("cost", [])]
                attacks.append({
                    "name": atk.get("name"),
                    "cost": cost,
                    "damage": atk.get("damage", 0),
                    "bench_damage": atk.get("bench_damage", 0),
                    "damage_multiplier": atk.get("damage_multiplier"),
                    "scaling_type": atk.get("scaling_type"),
                    "scaling_multiplier": atk.get("scaling_multiplier", atk.get("damage", 0)),
                    "extra_prizes": atk.get("extra_prizes", 0),
                    "target_any": atk.get("target_any", False),
                    "cures_conditions": atk.get("cures_conditions", False),
                    "inflicts_condition": atk.get("inflicts_condition"),
                    "poison_damage": atk.get("poison_damage", 10),
                    "discard_all_energy": atk.get("discard_all_energy", False),
                    "draw_count": atk.get("draw_count", 0),
                    "shred": atk.get("shred", False),
                    "is_damage_counters": atk.get("is_damage_counters", False),
                    "effect": atk.get("effect"),
                    "mill_count": atk.get("mill_count", 0),
                    "extra_energy_threshold": atk.get("extra_energy_threshold", 0),
                    "extra_energy_bonus": atk.get("extra_energy_bonus", 0),
                    "multi_target_count": atk.get("multi_target_count", 0),
                    "bonus_vs_tera": atk.get("bonus_vs_tera", 0),
                    "coin_flip_bonus": atk.get("coin_flip_bonus", 0),
                    "coin_flip_streak_bonus": atk.get("coin_flip_streak_bonus", 0),
                    "moved_to_active_bonus": atk.get("moved_to_active_bonus", 0),
                    "cannot_attack_next_turn": atk.get("cannot_attack_next_turn", False),
                    "item_lock": atk.get("item_lock", False),
                    "heal_amount": atk.get("heal_amount", 0),
                    "self_damage": atk.get("self_damage", 0),
                    "bounce_self": atk.get("bounce_self", False),
                    "bonus_damage_per_benched_opp": atk.get("bonus_damage_per_benched_opp", 0)
                })

            return PokemonCard(
                name=card_info["name"],
                hp=card_info.get("hp", 60),
                attacks=attacks,
                stage=card_info.get("stage", "Basic"),
                evolves_from=card_info.get("evolves_from"),
                element=element,
                weakness=weakness,
                resistance=resistance,
                retreat_cost=card_info.get("retreat_cost", 0),
                prize_yield=card_info.get("prize_yield", 1),
                is_rule_box=card_info.get("is_rule_box", False),
                tag=card_info.get("tag"),
                ability=card_info.get("ability"),
                is_tera=card_info.get("is_tera", False),
                is_ancient=card_info.get("is_ancient", False)
            )

        elif card_type == "Trainer":
            t_type_str = card_info.get("trainer_type", "Item")
            trainer_type = TrainerType(t_type_str)

            return TrainerCard(
                name=card_info["name"],
                trainer_type=trainer_type,
                effect_description=card_info.get("effect_description", ""),
                tag=card_info.get("tag"),
                is_ace_spec=card_info.get("is_ace_spec", False),
                tool_hp_boost=card_info.get("tool_hp_boost", 0),
                tool_damage_boost=card_info.get("tool_damage_boost", 0),
                tool_condition=card_info.get("tool_condition"),
                tool_target=card_info.get("tool_target"),
                prevents_conditions=card_info.get("prevents_conditions", False),
                tool_prize_reduction=card_info.get("tool_prize_reduction", 0),
                tool_retreat_reduction=card_info.get("tool_retreat_reduction", 0)
            )

        elif card_type == "Energy":
            e_type_str = card_info.get("energy_type", "Colorless").upper()
            is_special = bool(card_info.get("is_special", False)) or (e_type_str == "SPECIAL")
            if is_special:
                energy_type = getattr(EnergyType, card_info.get("element", "Colorless").upper(), EnergyType.COLORLESS)
            else:
                energy_type = getattr(EnergyType, e_type_str, EnergyType.COLORLESS)

            return EnergyCard(
                name=card_info["name"],
                energy_type=energy_type,
                is_special=is_special,
                energy_units=card_info.get("energy_units", 1),
                damage_modifier=card_info.get("damage_modifier", 0),
                on_attach_switch=card_info.get("on_attach_switch", False),
                effect_protection=card_info.get("effect_protection", False),
                is_rainbow=card_info.get("is_rainbow", False),
                is_reversal=card_info.get("is_reversal", False),
                is_ace_spec=card_info.get("is_ace_spec", False),
                is_basic_rainbow=card_info.get("is_basic_rainbow", False),
                is_stage2_double_rainbow=card_info.get("is_stage2_double_rainbow", False),
                is_evo_triple_colorless=card_info.get("is_evo_triple_colorless", False),
                prize_reduction=card_info.get("prize_reduction", 0),
                on_attach_draw=card_info.get("on_attach_draw", 0)
            )

        else:
            raise ValueError(f"Unknown card type: {card_type}")


# ============================================================================
# 4. Player & GameState
# ============================================================================

class Player:
    def __init__(self, name: str, deck_list: list, card_factory: CardFactory, controller=None):
        self.name = name
        self.card_factory = card_factory
        self.deck = [card_factory.create_card(card_name) for card_name in deck_list]
        self.hand = []
        self.prize_cards = []
        self.discard_pile = []
        self.active_pokemon = None
        self.bench = []
        self.controller = controller
        self.turns_taken = 0
        self.pokemon_ko_last_turn = False  # Tracked for Unfair Stamp & Fezandipiti ex Flip the Script
        self.known_top_deck_count = 0  # Cards intentionally placed on top of deck (Academy at Night / Ciphermaniac)

        # Validate ACE SPEC rule (Max 1 ACE SPEC card per deck)
        ace_specs = [c for c in self.deck if c.is_ace_spec]
        if len(ace_specs) > 1:
            raise ValueError(f"Illegal Deck: {self.name} contains {len(ace_specs)} ACE SPEC cards ({', '.join(c.name for c in ace_specs)}). Maximum allowed is 1.")

    def __eq__(self, other):
        if not isinstance(other, Player):
            return False
        return self.name == other.name

    def get_max_bench_size(self, game_state) -> int:
        """Standard bench size is 5; expanded to 8 if Area Zero Underdepths is active with a Tera Pokémon in play."""
        if game_state.active_stadium and game_state.active_stadium.name == "Area Zero Underdepths":
            has_tera = any(p and p.is_tera for p in ([self.active_pokemon] + self.bench))
            if has_tera:
                return 8
        return 5

    def shuffle_deck(self):
        random.shuffle(self.deck)
        self.known_top_deck_count = 0

    def draw_cards(self, count: int = 1) -> list:
        drawn = []
        for _ in range(count):
            if self.deck:
                drawn.append(self.deck.pop(0))
                if self.known_top_deck_count > 0:
                    self.known_top_deck_count -= 1
        self.hand.extend(drawn)
        return drawn

    def setup_board(self, verbose: bool = True):
        # Prefer starting with a non-Rule Box Basic or highest HP Basic if available
        basic_indices = [i for i, c in enumerate(self.hand) if isinstance(c, PokemonCard) and c.stage == "Basic"]
        if basic_indices:
            # Prefer a durable starter Basic (e.g. non-support or high HP)
            start_idx = max(
                basic_indices,
                key=lambda i: (
                    0 if self.hand[i].name in ("Fezandipiti ex", "Squawkabilly ex", "Meowth ex", "Latias ex") else 1,
                    self.hand[i].max_hp
                )
            )
            self.active_pokemon = self.hand.pop(start_idx)
            self.active_pokemon.turn_played = -1
            if verbose:
                print(f"{self.name} placed {self.active_pokemon.name} into the Active Spot.")

        for i in range(len(self.hand) - 1, -1, -1):
            if len(self.bench) >= 5:
                break
            card = self.hand[i]
            if isinstance(card, PokemonCard) and card.stage == "Basic":
                # Do not blindly bench on-bench-play trigger Pokémon during setup if we want their trigger on Turn 1
                if card.ability and card.ability.get("type") in ("on_bench", "on_bench_play"):
                    continue
                benched = self.hand.pop(i)
                benched.turn_played = -1
                self.bench.append(benched)
                if verbose:
                    print(f"{self.name} placed {benched.name} onto the Bench.")

    def clone(self):
        cloned = Player(self.name, [], self.card_factory, self.controller)
        cloned.deck = [c.clone() for c in self.deck]
        cloned.hand = [c.clone() for c in self.hand]
        cloned.prize_cards = [c.clone() for c in self.prize_cards]
        cloned.discard_pile = [c.clone() for c in self.discard_pile]
        cloned.active_pokemon = self.active_pokemon.clone() if self.active_pokemon else None
        cloned.bench = [b.clone() for b in self.bench]
        cloned.turns_taken = self.turns_taken
        cloned.pokemon_ko_last_turn = self.pokemon_ko_last_turn
        cloned.known_top_deck_count = self.known_top_deck_count
        return cloned


class GameState:
    def __init__(self, player1: Player, player2: Player):
        self.players = [player1, player2]
        self.active_player_index = 0
        self.turn_number = 0
        self.supporter_played_this_turn = False
        self.energy_attached_this_turn = False
        self.retreated_this_turn = False
        self.active_stadium = None
        self.stadium_played_this_turn = False
        self.stadium_ability_used_this_turn = False
        self.attacks_used_this_turn = 0
        self.item_locked_turn = -1  # Set by Budew Itchy Pollen to block Items on opponent's next turn
        self.kieran_bonus_this_turn = False  # Set by Kieran (+30 damage vs opponent's Active Pokémon ex)
        self.mulligans = [0, 0]
        self.game_over = False
        self.winner = None
        self.win_reason = ""

    def get_active_player(self) -> Player:
        return self.players[self.active_player_index]

    def get_opponent_player(self) -> Player:
        return self.players[1 - self.active_player_index]

    def get_opponent(self, player: Player) -> Player:
        p_idx = self.players.index(player)
        return self.players[1 - p_idx]

    def _get_card_factory(self) -> Optional[CardFactory]:
        for p in self.players:
            cf = getattr(p, 'card_factory', None)
            if cf is not None and hasattr(cf, 'stage2_to_basic'):
                return cf
        return None

    def _is_valid_rare_candy_pair(self, basic_card: PokemonCard, stage2_card: PokemonCard) -> bool:
        """Verifies that stage2_card legally evolves from basic_card via a Stage 1 intermediate."""
        if not basic_card or not stage2_card or basic_card.stage != "Basic" or stage2_card.stage != "Stage 2":
            return False
        cf = self._get_card_factory()
        if cf and cf.stage2_to_basic:
            expected_basic = cf.stage2_to_basic.get(stage2_card.name)
            if expected_basic:
                return basic_card.name == expected_basic
            # If Stage 2 has no registered Basic in DB (e.g. standalone Conkeldurr), disallow random evolution
            return False
        return True

    def _choose_pokemon_from_deck(self, player: Player) -> Optional[int]:
        """Smartly chooses the highest-priority Pokémon to search from deck (Ultra Ball / Master Ball)."""
        in_play_names = {p.name for p in ([player.active_pokemon] + player.bench) if p}
        has_rare_candy = any(c.name == "Rare Candy" for c in player.hand)
        cf = self._get_card_factory()

        best_i = None
        best_score = -1
        for i, c in enumerate(player.deck):
            if not isinstance(c, PokemonCard):
                continue
            sc = 20
            # Evolution directly usable on an in-play Pokémon
            if c.stage in ("Stage 1", "Stage 2") and c.evolves_from in in_play_names:
                sc = 150 + (40 if c.is_rule_box else 20)
            elif c.stage == "Stage 2" and has_rare_candy and cf:
                base_req = cf.stage2_to_basic.get(c.name)
                if base_req and base_req in in_play_names:
                    sc = 165
            elif c.stage == "Basic":
                if c.is_rule_box:
                    sc = 100
                else:
                    sc = 60
            if c.name == "Fezandipiti ex" and player.pokemon_ko_last_turn and "Fezandipiti ex" not in in_play_names:
                sc = 180
            if sc > best_score:
                best_score = sc
                best_i = i
        return best_i

    def _enforce_bench_limits(self, verbose: bool = False):
        """Enforces official Area Zero Underdepths bench shrink rule whenever stadium changes or Tera leaves play."""
        for player in self.players:
            max_b = player.get_max_bench_size(self)
            while len(player.bench) > max_b:
                # Discard lowest-priority benched Pokémon (fewest energies, non-Rule Box first)
                drop_idx = min(
                    range(len(player.bench)),
                    key=lambda idx: (
                        len(player.bench[idx].attached_energy) * 40
                        + (80 if player.bench[idx].is_rule_box else 0)
                        - player.bench[idx].damage_counters * 0.2
                    )
                )
                dropped = player.bench.pop(drop_idx)
                if dropped.attached_tool:
                    player.discard_pile.append(dropped.attached_tool)
                    dropped.attached_tool = None
                player.discard_pile.extend(dropped.attached_energy)
                dropped.attached_energy = []
                player.discard_pile.append(dropped)
                if verbose:
                    print(f"  [Bench Shrink] {player.name} discarded benched {dropped.name} (max bench {max_b}).")

    def setup_game(self, verbose: bool = True):
        if verbose:
            print("--- Setting up the game (Official Tournament Rules - Standard Format) ---")

        mulligans = [0, 0]
        for idx, player in enumerate(self.players):
            for _ in range(100):
                player.shuffle_deck()
                if player.hand:
                    player.deck.extend(player.hand)
                    player.hand = []
                    mulligans[idx] += 1
                player.draw_cards(7)
                has_basic = any(isinstance(c, PokemonCard) and c.stage == "Basic" for c in player.hand)
                if has_basic:
                    break
                if verbose:
                    print(f"{player.name} has no Basic Pokémon in hand. Taking a Mulligan ({mulligans[idx] + 1}).")

            if not any(isinstance(c, PokemonCard) and c.stage == "Basic" for c in player.hand):
                opponent = self.players[1 - idx]
                self.winner = opponent
                self.win_reason = f"{opponent.name} won because {player.name} had no Basic Pokémon in deck."
                self.game_over = True
                return

        self.mulligans = mulligans

        for idx, player in enumerate(self.players):
            opp_mulligans = mulligans[1 - idx]
            if opp_mulligans > 0:
                bonus = player.draw_cards(opp_mulligans)
                if verbose:
                    print(f"{player.name} drew {len(bonus)} extra card(s) due to opponent's mulligan(s).")

        for player in self.players:
            player.setup_board(verbose)

        # Official Rules: Place 6 cards face-down from top of deck as Prize cards (NOT into hand!)
        for player in self.players:
            player.prize_cards = []
            for _ in range(min(6, len(player.deck))):
                player.prize_cards.append(player.deck.pop(0))

        if verbose:
            print("-------------------------------------------------------")

    def pokemon_checkup(self, verbose: bool = False):
        """Resolves between-turns Pokémon Checkup: Poison, Burn, Sleep, Paralysis, Freezing Shroud, and Ability reset."""
        # Count Froslass in play across BOTH sides for Freezing Shroud
        froslass_count = 0
        for pl in self.players:
            for p in ([pl.active_pokemon] + pl.bench):
                if p and p.ability and p.ability.get("name") == "Freezing Shroud":
                    froslass_count += 1

        for player in self.players:
            in_play = [player.active_pokemon] + player.bench
            for p in in_play:
                if p:
                    p.ability_used_this_turn = False
                    # Festival Grounds clears special conditions if energy is attached
                    if self.active_stadium and self.active_stadium.name == "Festival Grounds" and p.attached_energy and p.special_conditions:
                        p.clear_special_conditions()
                    # Froslass Freezing Shroud: +10 damage per Froslass to every Pokémon with an Ability (except Froslass)
                    if froslass_count > 0 and p.has_ability() and p.name != "Froslass":
                        p.apply_damage(10 * froslass_count, verbose)
                        if verbose:
                            print(f"  [Checkup] Freezing Shroud placed {10 * froslass_count} damage on {p.name}.")

            # Active Pokémon Special Conditions resolution
            active_p = player.active_pokemon
            if active_p and active_p.special_conditions:
                # 1. Poison
                if active_p.is_poisoned():
                    pois_dmg = active_p.special_conditions[SpecialCondition.POISONED].get("poison_damage", 10)
                    active_p.apply_damage(pois_dmg, verbose)
                    if verbose:
                        print(f"  [Checkup] {active_p.name} took {pois_dmg} Poison damage.")

                # 2. Burn
                if active_p.is_burned():
                    active_p.apply_damage(20, verbose)
                    if verbose:
                        print(f"  [Checkup] {active_p.name} took 20 Burn damage.")
                    if random.random() < 0.5:
                        active_p.remove_special_condition(SpecialCondition.BURNED)
                        if verbose:
                            print(f"  [Checkup] Coin flip Heads: {active_p.name} recovered from Burn!")

                # 3. Asleep
                if active_p.is_asleep():
                    if random.random() < 0.5:
                        active_p.remove_special_condition(SpecialCondition.ASLEEP)
                        if verbose:
                            print(f"  [Checkup] Coin flip Heads: {active_p.name} woke up from Sleep!")

                # 4. Paralyzed
                if active_p.is_paralyzed():
                    applied_turn = active_p.special_conditions[SpecialCondition.PARALYZED].get("turn_applied", -1)
                    if self.turn_number > applied_turn:
                        active_p.remove_special_condition(SpecialCondition.PARALYZED)
                        if verbose:
                            print(f"  [Checkup] {active_p.name} is no longer Paralyzed.")

        # Check for knockouts from checkup damage (not attack damage)
        self._handle_simultaneous_knockouts(extra_prizes_active=0, verbose=verbose, from_attack_damage=False)

    def switch_turns(self, verbose: bool = True):
        active_p = self.get_active_player()
        active_p.turns_taken += 1
        # Clear active_p's KO flag now that their turn is over (preserving opponent's KO flag for their upcoming turn!)
        active_p.pokemon_ko_last_turn = False
        # Discard Ignition Energy at the end of turn & clear moved_to_active_this_turn
        for p in ([active_p.active_pokemon] + active_p.bench):
            if p:
                p.moved_to_active_this_turn = False
                ign = [e for e in p.attached_energy if getattr(e, 'is_evo_triple_colorless', False)]
                for e in ign:
                    p.attached_energy.remove(e)
                    active_p.discard_pile.append(e)

        self.pokemon_checkup(verbose)
        if self.game_over:
            return

        self.active_player_index = 1 - self.active_player_index
        self.turn_number += 1
        self.supporter_played_this_turn = False
        self.energy_attached_this_turn = False
        self.retreated_this_turn = False
        self.stadium_played_this_turn = False
        self.stadium_ability_used_this_turn = False
        self.attacks_used_this_turn = 0
        self.kieran_bonus_this_turn = False

        next_player = self.get_active_player()

        if verbose:
            print(f"\n--- Turn {self.turn_number + 1}: It is now {next_player.name}'s turn ---")

        drawn_cards = next_player.draw_cards(1)
        if not drawn_cards:
            opponent = self.get_opponent_player()
            self.winner = opponent
            self.win_reason = f"{opponent.name} won because {next_player.name} could not draw a card (deck out)."
            self.game_over = True
            if verbose:
                print(self.win_reason)
            return

        if verbose:
            print(f"{next_player.name} drew a card.")

    def trigger_on_evolve_ability(self, evolved_card: PokemonCard, player: Player, verbose: bool = True):
        """Executes on-evolve triggered abilities (Infernal Reign, Jewel Hunt / Jewel Seeker, Psychic Draw)."""
        if not evolved_card.is_ability_active(self):
            return
        ab_name = evolved_card.ability.get("name") if evolved_card.ability else None

        if ab_name == "Infernal Reign":
            fire_energies = [c for c in player.deck if isinstance(c, EnergyCard) and c.energy_type == EnergyType.FIRE and not getattr(c, 'is_special', False)]
            attached = 0
            targets = [player.active_pokemon] + player.bench
            valid_targets = [t for t in targets if t]
            # Prioritize attaching to evolved Charizard ex first
            if evolved_card in valid_targets:
                valid_targets.remove(evolved_card)
                valid_targets.insert(0, evolved_card)
            for energy in fire_energies[:3]:
                player.deck.remove(energy)
                target = valid_targets[0] if len(valid_targets[0].attached_energy) < 2 else valid_targets[attached % len(valid_targets)]
                target.attached_energy.append(energy)
                attached += 1
                if verbose:
                    print(f"  Infernal Reign attached Fire Energy to {target.name}.")
            player.shuffle_deck()

        elif ab_name in ("Jewel Hunt", "Jewel Seeker"):
            has_tera = any(p and p.is_tera for p in ([player.active_pokemon] + player.bench))
            if has_tera:
                found_count = 0
                for i in range(len(player.deck) - 1, -1, -1):
                    if found_count >= 2:
                        break
                    c = player.deck[i]
                    if isinstance(c, TrainerCard):
                        player.hand.append(player.deck.pop(i))
                        found_count += 1
                        if verbose:
                            print(f"  {ab_name} found Trainer: {c.name}.")
                player.shuffle_deck()

        elif ab_name == "Psychic Draw":
            draw_n = evolved_card.ability.get("draw_count", 2)
            drawn = player.draw_cards(draw_n)
            if verbose:
                print(f"  Psychic Draw ({evolved_card.name}) drew {len(drawn)} card(s).")

    def trigger_on_bench_play_ability(self, played_card: PokemonCard, player: Player, verbose: bool = True):
        """Executes abilities triggered when a Basic Pokémon is played from hand onto the Bench (Meowth ex, Mega Rayquaza ex)."""
        if not played_card.is_ability_active(self):
            return
        ab_name = played_card.ability.get("name") if played_card.ability else None
        if ab_name == "Last-Ditch Catch":
            for i, c in enumerate(player.deck):
                if isinstance(c, TrainerCard) and c.trainer_type == TrainerType.SUPPORTER:
                    found = player.deck.pop(i)
                    player.hand.append(found)
                    if verbose:
                        print(f"  Last-Ditch Catch searched Supporter: {found.name}.")
                    break
            player.shuffle_deck()
        elif ab_name == "Ruler's Roar":
            # Look at top 4 cards of deck, attach 1 Basic Energy found to Mega Rayquaza ex, put rest on bottom
            top_4 = [player.deck.pop(0) for _ in range(min(4, len(player.deck)))]
            attached_e = None
            remaining = []
            for c in top_4:
                if attached_e is None and isinstance(c, EnergyCard) and not getattr(c, 'is_special', False):
                    attached_e = c
                    played_card.attached_energy.append(c)
                    if verbose:
                        print(f"  Ruler's Roar attached {c.name} to {played_card.name}!")
                else:
                    remaining.append(c)
            random.shuffle(remaining)
            player.deck.extend(remaining)

    def get_legal_moves(self) -> list:
        if self.game_over:
            return []

        moves = []
        player = self.get_active_player()
        opponent = self.get_opponent_player()
        is_p1_turn_1 = (self.turn_number == 0)
        max_bench = player.get_max_bench_size(self)

        # If Dipplin already attacked once this turn via Festival Lead, only second attack or pass is allowed
        if self.attacks_used_this_turn >= 1:
            active_p = player.active_pokemon
            if active_p and not (active_p.is_asleep() or active_p.is_paralyzed()):
                for i, attack in enumerate(active_p.attacks):
                    if active_p.can_afford(attack['cost'], self, player, attack['name']):
                        moves.append(('attack', i))
            moves.append(('pass',))
            return moves

        # Helper: distinct bench signatures to avoid exploding identical-state combinations
        def _distinct_bench_indices(bench_list):
            seen_sigs = set()
            idxs = []
            for bi, b in enumerate(bench_list):
                if not b:
                    continue
                sig = (b.name, b.damage_counters, len(b.attached_energy), b.attached_tool.name if b.attached_tool else None)
                if sig not in seen_sigs:
                    seen_sigs.add(sig)
                    idxs.append(bi)
            return idxs

        opp_bench_idxs = _distinct_bench_indices(opponent.bench)
        my_bench_idxs = _distinct_bench_indices(player.bench)

        # --- Hand Actions (deduplicated by card name so duplicate copies in hand don't bloat branching factor!) ---
        seen_hand_names = set()
        for i, card in enumerate(player.hand):
            if card.name in seen_hand_names:
                continue
            seen_hand_names.add(card.name)

            if isinstance(card, PokemonCard):
                if card.stage == "Basic" and len(player.bench) < max_bench:
                    moves.append(('play_pokemon', i))
                elif card.stage in ("Stage 1", "Stage 2"):
                    if player.turns_taken >= 1:
                        targets = [player.active_pokemon] + player.bench
                        for target_idx, p in enumerate(targets):
                            if p and p.name == card.evolves_from and p.turn_played < self.turn_number:
                                moves.append(('evolve', i, target_idx))

            elif isinstance(card, TrainerCard):
                if card.trainer_type == TrainerType.ITEM:
                    if self.item_locked_turn == self.turn_number:
                        continue
                    if card.name == "Counter Catcher":
                        if opponent.bench and len(player.prize_cards) > len(opponent.prize_cards):
                            for ob in opp_bench_idxs:
                                moves.append(('play_item', i, ob))
                    elif card.name == "Prime Catcher":
                        if opponent.bench and player.bench:
                            for ob in opp_bench_idxs:
                                for mb in my_bench_idxs:
                                    moves.append(('play_item', i, ob, mb))
                    elif card.name == "Unfair Stamp":
                        if player.pokemon_ko_last_turn:
                            moves.append(('play_item', i))
                    elif card.name == "Secret Box":
                        if len(player.hand) >= 4:  # Secret Box + 3 other cards
                            moves.append(('play_item', i))
                    elif card.name == "Ultra Ball":
                        if len(player.hand) >= 3 and len(player.deck) > 0:
                            moves.append(('play_item', i))
                    elif card.name == "Earthen Vessel":
                        if len(player.hand) >= 2 and len(player.deck) > 0:
                            moves.append(('play_item', i))
                    elif card.name == "Rare Candy":
                        if player.turns_taken >= 1:
                            s2_cards = [c for c in player.hand if isinstance(c, PokemonCard) and c.stage == "Stage 2"]
                            targets = [player.active_pokemon] + player.bench
                            can_rc = any(
                                t and t.stage == "Basic" and t.turn_played < self.turn_number and self._is_valid_rare_candy_pair(t, s2)
                                for s2 in s2_cards for t in targets
                            )
                            if can_rc:
                                moves.append(('play_item', i))
                    elif card.name in ("Nest Ball", "Buddy-Buddy Poffin", "Precious Trolley"):
                        if len(player.bench) < max_bench and len(player.deck) > 0:
                            moves.append(('play_item', i))
                    elif card.name == "Switch":
                        if player.bench:
                            for mb in my_bench_idxs:
                                moves.append(('play_item', i, mb))
                    elif card.name in ("Night Stretcher", "Super Rod", "Max Rod"):
                        has_rec = any(
                            isinstance(c, PokemonCard) or (isinstance(c, EnergyCard) and not getattr(c, 'is_special', False))
                            for c in player.discard_pile
                        )
                        if has_rec:
                            moves.append(('play_item', i))
                    elif card.name == "Sacred Ash":
                        if any(isinstance(c, PokemonCard) for c in player.discard_pile):
                            moves.append(('play_item', i))
                    elif card.name == "Energy Retrieval":
                        if any(isinstance(c, EnergyCard) and not getattr(c, 'is_special', False) for c in player.discard_pile):
                            moves.append(('play_item', i))
                    elif card.name == "Energy Switch":
                        has_bench_e = any(b and any(not getattr(e, 'is_special', False) for e in b.attached_energy) for b in player.bench)
                        if player.active_pokemon and has_bench_e:
                            moves.append(('play_item', i))
                    elif card.name == "Wondrous Patch":
                        has_psy_e = any(isinstance(c, EnergyCard) and c.energy_type == EnergyType.PSYCHIC and not getattr(c, 'is_special', False) for c in player.discard_pile)
                        has_psy_bench = any(b and b.element == EnergyType.PSYCHIC for b in player.bench)
                        if has_psy_e and has_psy_bench:
                            moves.append(('play_item', i))
                    elif card.name == "N's PP Up":
                        has_be = any(isinstance(c, EnergyCard) and not getattr(c, 'is_special', False) for c in player.discard_pile)
                        has_n_bench = any(b and (b.tag == "N" or b.name.startswith("N's ")) for b in player.bench)
                        if has_be and has_n_bench:
                            moves.append(('play_item', i))
                    elif card.name in ("Master Ball", "Electric Generator", "Bug Catching Set", "Dusk Ball", "Poké Pad", "Mega Signal", "Brilliant Blender", "Pokégear 3.0"):
                        if len(player.deck) > 0:
                            moves.append(('play_item', i))
                    else:
                        moves.append(('play_item', i))

                elif card.trainer_type == TrainerType.TOOL:
                    targets = [player.active_pokemon] + player.bench
                    for target_idx, p in enumerate(targets):
                        if p and p.attached_tool is None:
                            moves.append(('attach_tool', i, target_idx))

                elif card.trainer_type == TrainerType.STADIUM:
                    if not self.stadium_played_this_turn and (not self.active_stadium or self.active_stadium.name != card.name):
                        moves.append(('play_stadium', i))

                elif card.trainer_type == TrainerType.SUPPORTER:
                    can_play_supp = (not self.supporter_played_this_turn) and (not is_p1_turn_1 or card.name == "Carmine")
                    if can_play_supp:
                        if card.name == "Boss's Orders":
                            if opponent.bench:
                                for ob in opp_bench_idxs:
                                    moves.append(('play_supporter', i, ob))
                        elif card.name == "Professor Sada's Vitality":
                            has_anc = any(p and (p.is_ancient or p.tag == "Ancient") for p in ([player.active_pokemon] + player.bench))
                            has_be = any(isinstance(c, EnergyCard) and not getattr(c, 'is_special', False) for c in player.discard_pile)
                            if has_anc and has_be:
                                moves.append(('play_supporter', i))
                        elif card.name == "Lana's Aid":
                            has_rec = any(
                                (isinstance(c, PokemonCard) and not c.is_rule_box)
                                or (isinstance(c, EnergyCard) and not getattr(c, 'is_special', False))
                                for c in player.discard_pile
                            )
                            if has_rec:
                                moves.append(('play_supporter', i))
                        elif card.name in ("Crispin", "Arven", "Cyrano", "Ciphermaniac's Codebreaking", "Hilda", "Dawn", "Brock's Scouting", "Colress's Tenacity"):
                            if len(player.deck) > 0:
                                moves.append(('play_supporter', i))
                        else:
                            moves.append(('play_supporter', i))

            elif isinstance(card, EnergyCard):
                if not self.energy_attached_this_turn:
                    targets = [player.active_pokemon] + player.bench
                    for target_idx, p in enumerate(targets):
                        if p:
                            moves.append(('attach_energy', i, target_idx))

        # --- Stadium Actions ---
        if self.active_stadium and not self.stadium_ability_used_this_turn:
            if self.active_stadium.name == "Artazon" and len(player.bench) < max_bench and len(player.deck) > 0:
                moves.append(('use_stadium_ability',))
            elif self.active_stadium.name == "Academy at Night" and len(player.hand) >= 1:
                moves.append(('use_stadium_ability',))
            elif self.active_stadium.name == "Grand Tree":
                targets = [player.active_pokemon] + player.bench
                can_grand_tree = False
                for t in targets:
                    if t and t.stage == "Basic":
                        if any(isinstance(c, PokemonCard) and c.stage == "Stage 1" and c.evolves_from == t.name for c in player.deck):
                            can_grand_tree = True
                            break
                if can_grand_tree:
                    moves.append(('use_stadium_ability',))

        # --- In-Play Pokémon Activated Abilities ---
        in_play = [player.active_pokemon] + player.bench
        for target_idx, p in enumerate(in_play):
            if p and p.is_ability_active(self) and p.ability.get("type") == "activated":
                ab_name = p.ability.get("name")

                if ab_name == "Psychic Embrace":
                    has_psychic_e = any(isinstance(c, EnergyCard) and c.energy_type == EnergyType.PSYCHIC and not getattr(c, 'is_special', False) for c in player.discard_pile)
                    if has_psychic_e:
                        for attach_idx, tgt in enumerate(in_play):
                            if tgt and tgt.element == EnergyType.PSYCHIC and (tgt.get_effective_max_hp() - tgt.damage_counters > 20):
                                moves.append(('use_pokemon_ability', target_idx, ab_name, attach_idx))

                elif not p.ability_used_this_turn:
                    if ab_name in ("Teal Dance", "Ripening Charge"):
                        has_grass = any(isinstance(c, EnergyCard) and c.energy_type == EnergyType.GRASS and not getattr(c, 'is_special', False) for c in player.hand)
                        if has_grass:
                            moves.append(('use_pokemon_ability', target_idx, ab_name))
                    elif ab_name == "Boom Boom Groove":
                        active_has_fl = (
                            player.active_pokemon
                            and player.active_pokemon.is_ability_active(self)
                            and player.active_pokemon.ability.get("name") == "Festival Lead"
                        )
                        if active_has_fl and len(player.deck) > 0:
                            moves.append(('use_pokemon_ability', target_idx, ab_name))
                    elif ab_name == "Seething Spirit":
                        has_be = any(isinstance(c, EnergyCard) and not getattr(c, 'is_special', False) for c in player.discard_pile)
                        if has_be:
                            moves.append(('use_pokemon_ability', target_idx, ab_name))
                    elif ab_name == "Fan Call":
                        if player.turns_taken == 0 and len(player.deck) > 0:
                            moves.append(('use_pokemon_ability', target_idx, ab_name))
                    elif ab_name == "Tandem Unit":
                        if len(player.bench) < max_bench and len(player.deck) > 0:
                            moves.append(('use_pokemon_ability', target_idx, ab_name))
                    elif ab_name in ("Refinement", "Trade"):
                        if len(player.hand) >= 1 and len(player.deck) > 0:
                            moves.append(('use_pokemon_ability', target_idx, ab_name))
                    elif ab_name == "Run Away Draw":
                        if len(player.deck) > 0 and (target_idx != 0 or len(player.bench) > 0):
                            moves.append(('use_pokemon_ability', target_idx, ab_name))
                    elif ab_name == "Metal Maker":
                        if len(player.deck) > 0:
                            moves.append(('use_pokemon_ability', target_idx, ab_name))
                    elif ab_name == "Cursed Blast":
                        battle_cage = (self.active_stadium and self.active_stadium.name == "Battle Cage")
                        # Don't self-wipe if this is our only Pokémon in play
                        if target_idx != 0 or len(player.bench) > 0:
                            if opponent.active_pokemon and not opponent.active_pokemon.has_mist_energy():
                                moves.append(('use_pokemon_ability', target_idx, ab_name, 0))
                            if not battle_cage:
                                for ob in opp_bench_idxs:
                                    if not opponent.bench[ob].has_mist_energy():
                                        moves.append(('use_pokemon_ability', target_idx, ab_name, ob + 1))
                    elif ab_name == "Run Errand":
                        if target_idx == 0 and len(player.deck) > 0:
                            moves.append(('use_pokemon_ability', target_idx, ab_name))
                    elif ab_name == "Squawk and Seize":
                        if player.turns_taken == 0 and len(player.deck) > 0:
                            moves.append(('use_pokemon_ability', target_idx, ab_name))
                    elif ab_name == "Subjugating Chains":
                        has_dark_bench = any(b and b.element == EnergyType.DARKNESS for b in player.bench)
                        if has_dark_bench:
                            moves.append(('use_pokemon_ability', target_idx, ab_name))
                    elif ab_name == "Flip the Script":
                        if player.pokemon_ko_last_turn and len(player.deck) > 0:
                            moves.append(('use_pokemon_ability', target_idx, ab_name))
                    elif ab_name == "Adrena-Brain":
                        has_dark_e = any(e.energy_type == EnergyType.DARKNESS or getattr(e, 'is_rainbow', False) or (getattr(e, 'is_basic_rainbow', False) and p.stage == "Basic") for e in p.attached_energy)
                        has_friendly_dmg = any(t and t.damage_counters >= 10 for t in in_play)
                        if has_dark_e and has_friendly_dmg:
                            moves.append(('use_pokemon_ability', target_idx, ab_name))
                    elif ab_name == "Toxic Powder":
                        has_capsule = p.attached_tool and p.attached_tool.name == "Ancient Booster Energy Capsule"
                        if has_capsule:
                            moves.append(('use_pokemon_ability', target_idx, ab_name))
                    elif ab_name in ("Quick Search", "Recon Directive", "Coin Bonus"):
                        if len(player.deck) > 0:
                            moves.append(('use_pokemon_ability', target_idx, ab_name))
                    else:
                        # Generic activated ability guard (prevent infinite no-op calls on unimplemented standard abilities)
                        pass

        # --- Active Pokémon Actions ---
        active_p = player.active_pokemon
        if active_p:
            is_locked = active_p.is_asleep() or active_p.is_paralyzed()
            can_attack_turn = (active_p.cannot_attack_turn != self.turn_number)

            if not is_p1_turn_1 and not is_locked and can_attack_turn:
                for i, attack in enumerate(active_p.attacks):
                    if active_p.can_afford(attack['cost'], self, player, attack['name']):
                        moves.append(('attack', i))

            # Retreat (blocked by Sleep and Paralysis; respects Metal Bridge, Latias ex Skyliner & Air Balloon)
            if not is_locked:
                eff_cost = active_p.get_effective_retreat_cost(player, self)
                retreat_cost_req = [EnergyType.COLORLESS] * eff_cost
                if len(player.bench) > 0 and not self.retreated_this_turn and (eff_cost == 0 or active_p.can_afford(retreat_cost_req)):
                    for bench_idx in range(len(player.bench)):
                        moves.append(('retreat', bench_idx))

        moves.append(('pass',))
        return moves

    def handle_action(self, move: tuple, verbose: bool = True) -> bool:
        action_type = move[0]
        player = self.get_active_player()
        opponent = self.get_opponent_player()

        if action_type == 'play_pokemon':
            card_idx = move[1]
            pokemon_card = player.hand.pop(card_idx)
            pokemon_card.turn_played = self.turn_number
            player.bench.append(pokemon_card)
            if verbose:
                print(f"{player.name} played {pokemon_card.name} to the bench.")
            if pokemon_card.ability and pokemon_card.ability.get("type") in ("on_bench", "on_bench_play"):
                self.trigger_on_bench_play_ability(pokemon_card, player, verbose)
            return False

        elif action_type == 'play_item':
            card_to_play = player.hand.pop(move[1])
            card_to_play.use_effect(self, player, verbose, target_args=move[2:])
            player.discard_pile.append(card_to_play)
            return False

        elif action_type == 'attach_tool':
            card_idx, target_idx = move[1], move[2]
            tool_card = player.hand.pop(card_idx)
            target = player.active_pokemon if target_idx == 0 else player.bench[target_idx - 1]
            target.attached_tool = tool_card

            if tool_card.name == "Ancient Booster Energy Capsule" and (target.is_ancient or target.tag == "Ancient"):
                target.clear_special_conditions()

            if verbose:
                print(f"{player.name} attached Tool {tool_card.name} to {target.name} (Max HP: {target.get_effective_max_hp()}).")
            return False

        elif action_type == 'play_stadium':
            stadium_card = player.hand.pop(move[1])
            if self.active_stadium and verbose:
                print(f"Stadium {self.active_stadium.name} was discarded.")
            self.active_stadium = stadium_card
            self.stadium_played_this_turn = True
            self.stadium_ability_used_this_turn = False
            if verbose:
                print(f"{player.name} played Stadium {stadium_card.name} onto the field.")
            # Enforce Area Zero Underdepths bench shrink if replaced
            self._enforce_bench_limits(verbose)
            return False

        elif action_type == 'use_stadium_ability':
            if self.active_stadium:
                self.active_stadium.use_effect(self, player, verbose)
                self.stadium_ability_used_this_turn = True
            return False

        elif action_type == 'use_pokemon_ability':
            target_idx, ab_name = move[1], move[2]
            target = player.active_pokemon if target_idx == 0 else player.bench[target_idx - 1]

            if ab_name != "Psychic Embrace":
                target.ability_used_this_turn = True

            if verbose:
                print(f"{player.name} activated {target.name}'s Ability: {ab_name}!")

            if ab_name == "Quick Search":
                if player.deck:
                    # Smart search (respects Boss's Orders / key trainers / evolutions; falls back to deck[0])
                    pick_i = 0
                    for idx, c in enumerate(player.deck):
                        if c.name in ("Boss's Orders", "Rare Candy", "Prime Catcher", "Unfair Stamp"):
                            pick_i = idx
                            break
                    found = player.deck.pop(pick_i)
                    player.hand.append(found)
                    player.shuffle_deck()
                    if verbose:
                        print(f"  Quick Search placed {found.name} into hand.")

            elif ab_name == "Tandem Unit":
                max_b = player.get_max_bench_size(self)
                for _ in range(2):
                    if len(player.bench) >= max_b:
                        break
                    for i, c in enumerate(player.deck):
                        if isinstance(c, PokemonCard) and c.stage == "Basic" and c.element == EnergyType.LIGHTNING:
                            benched = player.deck.pop(i)
                            benched.turn_played = self.turn_number
                            player.bench.append(benched)
                            if verbose:
                                print(f"  Tandem Unit benched {benched.name}.")
                            break
                player.shuffle_deck()

            elif ab_name == "Recon Directive":
                if len(player.deck) >= 2:
                    c1 = player.deck.pop(0)
                    c2 = player.deck.pop(0)
                    # Keep the higher utility card
                    keep, bottom = (c1, c2) if (isinstance(c1, (PokemonCard, TrainerCard)) and isinstance(c2, EnergyCard)) else (c1, c2)
                    player.hand.append(keep)
                    player.deck.append(bottom)
                    if verbose:
                        print(f"  Recon Directive placed {keep.name} into hand and bottom-decked {bottom.name}.")
                elif len(player.deck) == 1:
                    c1 = player.deck.pop(0)
                    player.hand.append(c1)

            elif ab_name == "Teal Dance":
                for i, c in enumerate(player.hand):
                    if isinstance(c, EnergyCard) and c.energy_type == EnergyType.GRASS and not getattr(c, 'is_special', False):
                        grass_energy = player.hand.pop(i)
                        target.attached_energy.append(grass_energy)
                        drawn = player.draw_cards(1)
                        if verbose:
                            print(f"  Teal Dance attached {grass_energy.name} to {target.name} and drew {len(drawn)} card.")
                        break

            elif ab_name == "Ripening Charge":
                # Hydrapple ex: attach Basic Grass Energy from hand to 1 of your Pokémon & heal 30 damage from it
                for i, c in enumerate(player.hand):
                    if isinstance(c, EnergyCard) and c.energy_type == EnergyType.GRASS and not getattr(c, 'is_special', False):
                        grass_energy = player.hand.pop(i)
                        all_mine = [p for p in ([player.active_pokemon] + player.bench) if p]
                        attach_tgt = max(all_mine, key=lambda p: (1 if p.name == "Hydrapple ex" else 0, 1 if p is player.active_pokemon else 0, p.damage_counters))
                        attach_tgt.attached_energy.append(grass_energy)
                        attach_tgt.damage_counters = max(0, attach_tgt.damage_counters - 30)
                        if verbose:
                            print(f"  Ripening Charge attached Grass Energy to {attach_tgt.name} and healed 30 damage!")
                        break

            elif ab_name == "Boom Boom Groove":
                # Thwackey: search deck for any 1 card (prioritize Festival Grounds / Boss's Orders / Grass Energy / Dipplin)
                if player.deck:
                    pick_i = 0
                    for idx, c in enumerate(player.deck):
                        if c.name in ("Festival Grounds", "Boss's Orders", "Dipplin", "Grass Energy", "Prime Catcher", "Neutralization Zone"):
                            pick_i = idx
                            break
                    found = player.deck.pop(pick_i)
                    player.hand.append(found)
                    player.shuffle_deck()
                    if verbose:
                        print(f"  Boom Boom Groove searched {found.name} into hand.")

            elif ab_name == "Seething Spirit":
                # Blaziken ex: attach 1 Basic Energy from discard pile to 1 of your Pokémon
                for i, c in enumerate(player.discard_pile):
                    if isinstance(c, EnergyCard) and not getattr(c, 'is_special', False):
                        e = player.discard_pile.pop(i)
                        all_mine = [p for p in ([player.active_pokemon] + player.bench) if p]
                        attach_tgt = max(all_mine, key=lambda p: (1 if p.is_rule_box else 0, 1 if p is player.active_pokemon else 0, -len(p.attached_energy)))
                        attach_tgt.attached_energy.append(e)
                        if verbose:
                            print(f"  Seething Spirit attached {e.name} from discard to {attach_tgt.name}!")
                        break

            elif ab_name == "Fan Call":
                # Fan Rotom: on first turn, search up to 3 Colorless Pokémon with <=100 HP into hand
                taken = 0
                for i in range(len(player.deck) - 1, -1, -1):
                    if taken >= 3:
                        break
                    c = player.deck[i]
                    if isinstance(c, PokemonCard) and c.element == EnergyType.COLORLESS and c.max_hp <= 100:
                        player.hand.append(player.deck.pop(i))
                        taken += 1
                player.shuffle_deck()
                if verbose and taken:
                    print(f"  Fan Call searched {taken} Colorless Pokémon (<=100 HP) into hand.")

            elif ab_name in ("Refinement", "Trade"):
                if player.hand:
                    TrainerCard._discard_lowest_value(player, 1)
                    drawn = player.draw_cards(2)
                    if verbose:
                        print(f"  {ab_name} discarded 1 card and drew {len(drawn)} cards.")

            elif ab_name == "Run Away Draw":
                drawn = player.draw_cards(3)
                # Shuffle Dudunsparce and all attached cards back into deck
                if target_idx == 0:
                    removed = player.active_pokemon
                    player.active_pokemon = player.bench.pop(0) if player.bench else None
                else:
                    removed = player.bench.pop(target_idx - 1)
                if removed:
                    if removed.attached_tool:
                        player.deck.append(removed.attached_tool)
                        removed.attached_tool = None
                    player.deck.extend(removed.attached_energy)
                    removed.attached_energy = []
                    if removed.base_card:
                        player.deck.append(removed.base_card)
                        removed.base_card = None
                    removed.damage_counters = 0
                    removed.clear_special_conditions()
                    player.deck.append(removed)
                player.shuffle_deck()
                if verbose:
                    print(f"  Run Away Draw drew {len(drawn)} cards and shuffled Dudunsparce back into deck.")

            elif ab_name == "Metal Maker":
                top_4 = [player.deck.pop(0) for _ in range(min(4, len(player.deck)))]
                targets = [p for p in ([player.active_pokemon] + player.bench) if p]
                # Prefer attaching to Mega Excadrill ex / Archaludon ex / Active first
                targets.sort(key=lambda p: (1 if p.is_rule_box else 0, 1 if p is player.active_pokemon else 0, -len(p.attached_energy)), reverse=True)
                remaining = []
                for c in top_4:
                    if isinstance(c, EnergyCard) and c.energy_type == EnergyType.METAL and not getattr(c, 'is_special', False) and targets:
                        targets[0].attached_energy.append(c)
                        if verbose:
                            print(f"  Metal Maker attached Metal Energy to {targets[0].name}.")
                    else:
                        remaining.append(c)
                player.deck.extend(remaining)
                if verbose and not remaining:
                    pass

            elif ab_name == "Cursed Blast":
                blast_dmg = 130 if target.name == "Dusknoir" else 50
                battle_cage = (self.active_stadium and self.active_stadium.name == "Battle Cage")
                chosen_opp = None
                if len(move) >= 4:
                    opp_t_idx = move[3]
                    if opp_t_idx == 0 and opponent.active_pokemon and not opponent.active_pokemon.has_mist_energy():
                        chosen_opp = opponent.active_pokemon
                    elif opp_t_idx > 0 and not battle_cage and (opp_t_idx - 1) < len(opponent.bench):
                        cand_b = opponent.bench[opp_t_idx - 1]
                        if not cand_b.has_mist_energy():
                            chosen_opp = cand_b
                if chosen_opp is None:
                    # Battle Cage prevents damage counters from being placed on Benched Pokémon!
                    opp_targets = [
                        p for p in ([opponent.active_pokemon] + ([] if battle_cage else opponent.bench))
                        if p and not p.has_mist_energy()
                    ]
                    if opp_targets:
                        ko_targets = [p for p in opp_targets if (p.get_effective_max_hp() - p.damage_counters) <= blast_dmg]
                        if ko_targets:
                            chosen_opp = max(ko_targets, key=lambda p: p.prize_yield)
                        else:
                            chosen_opp = opponent.active_pokemon if opponent.active_pokemon in opp_targets else opp_targets[0]
                if chosen_opp:
                    chosen_opp.apply_damage(blast_dmg, verbose)
                    if verbose:
                        print(f"  Cursed Blast placed {blast_dmg} damage on {chosen_opp.name}!")
                # Self-KO Dusknoir/Dusclops (opponent takes 1 prize)
                target.damage_counters = target.get_effective_max_hp()
                self._handle_simultaneous_knockouts(extra_prizes_active=0, verbose=verbose, from_attack_damage=False)

            elif ab_name == "Run Errand":
                drawn = player.draw_cards(2)
                if verbose:
                    print(f"  Run Errand drew {len(drawn)} cards.")

            elif ab_name == "Squawk and Seize":
                player.discard_pile.extend(player.hand)
                player.hand = []
                drawn = player.draw_cards(6)
                if verbose:
                    print(f"  Squawk and Seize discarded hand and drew {len(drawn)} cards.")

            elif ab_name == "Psychic Embrace":
                attach_tgt_idx = move[3]
                in_play = [player.active_pokemon] + player.bench
                attach_tgt = in_play[attach_tgt_idx]
                for i, c in enumerate(player.discard_pile):
                    if isinstance(c, EnergyCard) and c.energy_type == EnergyType.PSYCHIC and not getattr(c, 'is_special', False):
                        e = player.discard_pile.pop(i)
                        attach_tgt.attached_energy.append(e)
                        attach_tgt.damage_counters += 20
                        if verbose:
                            print(f"  Psychic Embrace attached {e.name} to {attach_tgt.name} (+20 self-damage: {attach_tgt.damage_counters}/{attach_tgt.get_effective_max_hp()} HP).")
                        break

            elif ab_name == "Subjugating Chains":
                for i, b in enumerate(player.bench):
                    if b.element == EnergyType.DARKNESS:
                        swapped = player.bench.pop(i)
                        player.bench.append(player.active_pokemon)
                        player.active_pokemon.clear_special_conditions()
                        player.active_pokemon.cannot_attack_turn = -1
                        player.active_pokemon = swapped
                        player.active_pokemon.moved_to_active_this_turn = True
                        player.active_pokemon.add_special_condition(SpecialCondition.POISONED, poison_dmg=10, turn_applied=self.turn_number, verbose=verbose, game_state=self)
                        if verbose:
                            print(f"  Subjugating Chains switched {swapped.name} to Active and Poisoned it!")
                        break

            elif ab_name == "Flip the Script":
                drawn = player.draw_cards(3)
                if verbose:
                    print(f"  Flip the Script drew {len(drawn)} cards in response to last turn's KO.")

            elif ab_name == "Adrena-Brain":
                in_play = [player.active_pokemon] + player.bench
                battle_cage = (self.active_stadium and self.active_stadium.name == "Battle Cage")
                for friendly in in_play:
                    if friendly and friendly.damage_counters >= 10:
                        moved = min(30, friendly.damage_counters)
                        friendly.damage_counters -= moved
                        opp_targets = [p for p in ([opponent.active_pokemon] + ([] if battle_cage else opponent.bench)) if p]
                        if opp_targets:
                            ko_cands = [p for p in opp_targets if (p.get_effective_max_hp() - p.damage_counters) <= moved]
                            opp_target = ko_cands[0] if ko_cands else (opponent.active_pokemon or opp_targets[0])
                            opp_target.apply_damage(moved, verbose)
                            if verbose:
                                print(f"  Adrena-Brain moved {moved} damage from {friendly.name} to {opp_target.name}!")
                        break
                self._handle_simultaneous_knockouts(extra_prizes_active=0, verbose=verbose, from_attack_damage=False)

            elif ab_name == "Toxic Powder":
                if player.active_pokemon:
                    player.active_pokemon.add_special_condition(SpecialCondition.POISONED, poison_dmg=10, turn_applied=self.turn_number, verbose=verbose, game_state=self)
                if opponent.active_pokemon and not opponent.active_pokemon.has_mist_energy():
                    opponent.active_pokemon.add_special_condition(SpecialCondition.POISONED, poison_dmg=10, turn_applied=self.turn_number, verbose=verbose, game_state=self)

            elif ab_name == "Coin Bonus":
                cards_to_draw = 2 if target_idx == 0 else 1
                drawn = player.draw_cards(cards_to_draw)
                if verbose:
                    loc_str = "Active Spot" if target_idx == 0 else "Bench"
                    print(f"  Coin Bonus ({loc_str}) drew {len(drawn)} card(s).")

            return False

        elif action_type == 'play_supporter':
            card_to_play = player.hand.pop(move[1])
            card_to_play.use_effect(self, player, verbose, target_args=move[2:])
            player.discard_pile.append(card_to_play)
            self.supporter_played_this_turn = True
            return False

        elif action_type == 'evolve':
            card_idx, target_idx = move[1], move[2]
            evolution_card = player.hand.pop(card_idx)

            if target_idx == 0:
                base_pokemon = player.active_pokemon
                player.active_pokemon = evolution_card
            else:
                base_pokemon = player.bench[target_idx - 1]
                player.bench[target_idx - 1] = evolution_card

            evolution_card.damage_counters = base_pokemon.damage_counters
            evolution_card.attached_energy = base_pokemon.attached_energy
            evolution_card.attached_tool = base_pokemon.attached_tool
            evolution_card.base_card = base_pokemon
            evolution_card.turn_played = self.turn_number
            evolution_card.clear_special_conditions()

            if verbose:
                print(f"{player.name} evolved {base_pokemon.name} into {evolution_card.name}!")

            if evolution_card.ability and evolution_card.ability.get("type") == "on_evolve":
                self.trigger_on_evolve_ability(evolution_card, player, verbose)

            return False

        elif action_type == 'attach_energy':
            card_idx, target_idx = move[1], move[2]
            energy_card = player.hand.pop(card_idx)

            if target_idx == 0:
                player.active_pokemon.attached_energy.append(energy_card)
                target_name = player.active_pokemon.name
            else:
                benched_target = player.bench[target_idx - 1]
                benched_target.attached_energy.append(energy_card)
                target_name = benched_target.name

                if getattr(energy_card, 'on_attach_switch', False):
                    swapped = player.bench.pop(target_idx - 1)
                    player.bench.append(player.active_pokemon)
                    player.active_pokemon.clear_special_conditions()
                    player.active_pokemon.cannot_attack_turn = -1
                    player.active_pokemon = swapped
                    player.active_pokemon.moved_to_active_this_turn = True
                    if verbose:
                        print(f"  Jet Energy triggered! {swapped.name} switched to the Active Spot.")

            if getattr(energy_card, 'on_attach_draw', 0) > 0:
                drawn = player.draw_cards(energy_card.on_attach_draw)
                if verbose:
                    print(f"  {energy_card.name} triggered! {player.name} drew {len(drawn)} cards.")

            self.energy_attached_this_turn = True
            if verbose:
                print(f"{player.name} attached {energy_card.name} to {target_name}.")
            return False

        elif action_type == 'retreat':
            bench_idx_to_promote = move[1]
            cost = player.active_pokemon.get_effective_retreat_cost(player, self)
            if verbose:
                print(f"{player.name} retreats {player.active_pokemon.name} (Cost: {cost} energy).")

            if cost > 0:
                units_paid = 0
                while units_paid < cost and player.active_pokemon.attached_energy:
                    e = player.active_pokemon.attached_energy.pop(0)
                    units_paid += getattr(e, 'energy_units', 1)
                    player.discard_pile.append(e)

            promoted_pokemon = player.bench[bench_idx_to_promote]
            player.active_pokemon.clear_special_conditions()
            player.active_pokemon.cannot_attack_turn = -1
            player.bench[bench_idx_to_promote] = player.active_pokemon
            player.active_pokemon = promoted_pokemon
            player.active_pokemon.moved_to_active_this_turn = True
            self.retreated_this_turn = True
            if verbose:
                print(f"{promoted_pokemon.name} is now Active.")
            return False

        elif action_type == 'attack':
            attacker = player.active_pokemon
            self._handle_attack(move[1], verbose)
            self.attacks_used_this_turn += 1
            # Dipplin Festival Lead: if Festival Grounds is in play, Dipplin may attack twice per turn!
            if (
                not self.game_over
                and self.attacks_used_this_turn == 1
                and attacker
                and player.active_pokemon is attacker
                and attacker.ability
                and attacker.ability.get("name") == "Festival Lead"
                and self.active_stadium
                and self.active_stadium.name == "Festival Grounds"
            ):
                if verbose:
                    print(f"  Festival Lead triggered! {attacker.name} may use a second attack this turn!")
                return False
            return True

        elif action_type == 'pass':
            if verbose:
                print(f"{player.name} passes the turn.")
            return True

        return False

    def _resolve_copied_attack(self, attacker: PokemonCard, chosen_attack: dict, player: Player, opponent: Player, mutate: bool = False, verbose: bool = False) -> Tuple[dict, PokemonCard]:
        """Resolves Night Joker (N's Zoroark ex) or Seek Inspiration (Slowking) into the effective attack dict."""
        eff = chosen_attack.get("effect")
        if eff == "copy_benched_n_attack":
            n_bench = [b for b in player.bench if b and (b.tag == "N" or b.name.startswith("N's ")) and b.attacks]
            best_atk = None
            best_dmg = -1
            for b in n_bench:
                for sub_atk in b.attacks:
                    if sub_atk.get("effect") == "copy_benched_n_attack":
                        continue
                    est = self.estimate_attack_damage(attacker, opponent.active_pokemon, sub_atk, player, opponent, _recurse=False)
                    est += sub_atk.get("bench_damage", 0)
                    # Don't discard all energy with Flamebody Cannon if a non-discard attack (Virtuous Flame / Rampaging Thunder) is strong or KOs
                    if sub_atk.get("discard_all_energy", False):
                        opp_rem = (opponent.active_pokemon.get_effective_max_hp() - opponent.active_pokemon.damage_counters) if opponent.active_pokemon else 999
                        if est < opp_rem:
                            est -= 40
                    if est > best_dmg:
                        best_dmg = est
                        best_atk = sub_atk
            if best_atk:
                if verbose:
                    print(f"  Night Joker copied '{best_atk['name']}' from a Benched N's Pokémon!")
                return best_atk, attacker
            return chosen_attack, attacker

        if eff == "seek_inspiration":
            if not player.deck:
                return chosen_attack, attacker
            top_card = player.deck[0]
            if mutate:
                top_card = player.deck.pop(0)
                player.discard_pile.append(top_card)
                if verbose:
                    print(f"  Seek Inspiration discarded {top_card.name} from top of deck.")
            if isinstance(top_card, PokemonCard) and not top_card.is_rule_box and top_card.attacks:
                best_atk = max(
                    top_card.attacks,
                    key=lambda a: (
                        self.estimate_attack_damage(attacker, opponent.active_pokemon, a, player, opponent, _recurse=False)
                        + (a.get("damage", 0) * max(0, a.get("multi_target_count", 1) - 1))
                        + a.get("bench_damage", 0)
                    )
                )
                if verbose:
                    print(f"  Seek Inspiration copies {top_card.name}'s '{best_atk['name']}'!")
                return best_atk, attacker
            return chosen_attack, attacker

        return chosen_attack, attacker

    def estimate_attack_damage(
        self,
        attacker: PokemonCard,
        defender: Optional[PokemonCard],
        chosen_attack: dict,
        player: Player,
        opponent: Player,
        _recurse: bool = True
    ) -> int:
        """Pure, side-effect-free damage calculator shared by _handle_attack, AI controllers, Coach, and StrategyPlanner."""
        if not attacker or not defender:
            return 0

        if _recurse and chosen_attack.get("effect") in ("copy_benched_n_attack", "seek_inspiration"):
            eff_atk, _ = self._resolve_copied_attack(attacker, chosen_attack, player, opponent, mutate=False, verbose=False)
            if eff_atk is chosen_attack:
                return 0
            chosen_attack = eff_atk

        base_damage = chosen_attack.get('damage', 0)
        damage_multiplier = chosen_attack.get('damage_multiplier')
        scaling_type = chosen_attack.get('scaling_type')
        is_damage_counters = chosen_attack.get('is_damage_counters', False)
        shred = chosen_attack.get('shred', False)

        # Dynamic Attack Scaling
        if chosen_attack.get('name') == "Burning Darkness":
            # Official rule: +30 for each Prize card your OPPONENT has taken
            opp_prizes_taken = max(0, 6 - len(opponent.prize_cards))
            base_damage = 180 + (30 * opp_prizes_taken)
        elif damage_multiplier == "energy_discard":
            in_play = [player.active_pokemon] + player.bench
            basic_e_count = sum(
                sum(1 for e in p.attached_energy if not getattr(e, 'is_special', False))
                for p in in_play if p
            )
            base_damage = 70 * basic_e_count
        elif scaling_type == "damage_counters":
            base_damage = base_damage * (attacker.damage_counters // 10)
        elif scaling_type == "bench_count":
            base_damage = base_damage * len(player.bench)
        elif scaling_type == "total_bench_count":
            mult = chosen_attack.get("scaling_multiplier", 20)
            base_damage = base_damage + mult * (len(player.bench) + len(opponent.bench))
        elif scaling_type == "hand_size":
            mult = chosen_attack.get("scaling_multiplier", 20)
            base_damage = mult * len(player.hand)
        elif scaling_type == "discard_energy_from_hand":
            basic_e_hand = sum(1 for c in player.hand if isinstance(c, EnergyCard) and not getattr(c, 'is_special', False))
            base_damage = 50 * basic_e_hand
        elif scaling_type == "discard_energy_count":
            discard_e = sum(1 for c in player.discard_pile if isinstance(c, EnergyCard))
            base_damage = 30 + (30 * discard_e)
        elif scaling_type == "opp_discard_basic_energy":
            opp_be = sum(1 for c in opponent.discard_pile if isinstance(c, EnergyCard) and not getattr(c, 'is_special', False))
            base_damage = chosen_attack.get("scaling_multiplier", 30) * opp_be
        elif scaling_type == "fire_lightning_in_play":
            # Mega Rayquaza ex: Storm Emerald — 50x each Fire and Lightning Energy attached to all of your Pokémon
            in_play = [player.active_pokemon] + player.bench
            fl_count = sum(
                sum(
                    1 for e in p.attached_energy
                    if e.energy_type in (EnergyType.FIRE, EnergyType.LIGHTNING)
                    or getattr(e, 'is_rainbow', False)
                    or (getattr(e, 'is_basic_rainbow', False) and p.stage == "Basic")
                )
                for p in in_play if p
            )
            base_damage = chosen_attack.get("scaling_multiplier", 50) * fl_count
        elif scaling_type == "grass_energy_in_play":
            # Hydrapple ex: Syrup Storm — 30 + 30x each Grass Energy attached to all of your Pokémon
            in_play = [player.active_pokemon] + player.bench
            g_count = sum(
                sum(
                    1 for e in p.attached_energy
                    if e.energy_type == EnergyType.GRASS
                    or getattr(e, 'is_rainbow', False)
                    or (getattr(e, 'is_basic_rainbow', False) and p.stage == "Basic")
                )
                for p in in_play if p
            )
            base_damage = base_damage + chosen_attack.get("scaling_multiplier", 30) * g_count

        # Mega Lopunny ex: Gale Thrust (+170 if moved from Bench to Active this turn!)
        if chosen_attack.get("moved_to_active_bonus", 0) > 0 and attacker.moved_to_active_this_turn:
            base_damage += chosen_attack["moved_to_active_bonus"]

        # Extra energy bonus (Mega Excadrill ex: Maximum Drilling)
        e_thresh = chosen_attack.get("extra_energy_threshold", 0)
        if e_thresh > 0 and attacker.get_total_energy_units(self, player) >= e_thresh:
            base_damage += chosen_attack.get("extra_energy_bonus", 0)

        # Bonus vs Tera (Regigigas Jewel Break)
        if chosen_attack.get("bonus_vs_tera", 0) > 0 and defender.is_tera:
            base_damage += chosen_attack["bonus_vs_tera"]

        # Bonus per benched opponent (legacy fallback)
        if chosen_attack.get("bonus_damage_per_benched_opp", 0) > 0:
            base_damage += chosen_attack["bonus_damage_per_benched_opp"] * len(opponent.bench)

        # Coin-flip expectation for estimates (Mega Kangaskhan ex Rapid-Fire Combo: E[heads] = 1 -> +50; single flip: +bonus/2)
        if chosen_attack.get("coin_flip_streak_bonus", 0) > 0:
            base_damage += chosen_attack["coin_flip_streak_bonus"]
        elif chosen_attack.get("coin_flip_bonus", 0) > 0:
            base_damage += chosen_attack["coin_flip_bonus"] // 2

        # Damage-counter placement (e.g. Alakazam Powerful Hand) ignores Weakness, Resistance, and damage-blocking abilities
        if is_damage_counters:
            if defender.has_mist_energy():
                return 0
            return max(0, base_damage)

        damage = base_damage

        # Special Energy Damage Modifiers (e.g. Double Turbo Energy -20)
        for e in attacker.attached_energy:
            if getattr(e, 'damage_modifier', 0) != 0 and damage > 0:
                damage = max(0, damage + e.damage_modifier)

        # Kieran Supporter boost (+30 damage vs opponent's Active Pokémon ex)
        if self.kieran_bonus_this_turn and defender.is_rule_box and damage > 0:
            damage += 30

        # Pokémon Tool Damage Boost (Maximum Belt +50 vs ex)
        if attacker.attached_tool and attacker.attached_tool.tool_damage_boost > 0 and damage > 0:
            if not attacker.attached_tool.tool_target or (attacker.attached_tool.tool_target == "ex" and defender.is_rule_box):
                damage += attacker.attached_tool.tool_damage_boost

        # Weakness (including Lillie's Clefairy ex Fairy Zone: Opponent's Dragon Pokémon become Weak to Psychic ×2!)
        effective_weakness = defender.weakness
        has_fairy_zone = any(
            p and p.is_ability_active(self) and p.ability.get("name") == "Fairy Zone"
            for p in ([player.active_pokemon] + player.bench)
        )
        if has_fairy_zone and defender.element == EnergyType.DRAGON:
            effective_weakness = EnergyType.PSYCHIC

        if effective_weakness and effective_weakness == attacker.element:
            damage *= 2

        # Resistance (-30)
        if not shred and defender.resistance and defender.resistance == attacker.element and damage > 0:
            damage = max(0, damage - 30)

        # Defensive Abilities & Stadiums (bypassed if attack has shred=True like Demolish / Superb Scissors / Spiky Hopper)
        if not shred and damage > 0:
            # Neutralization Zone / Neutral Center Stadium ACE SPEC
            if self.active_stadium and self.active_stadium.name in ("Neutralization Zone", "Neutral Center"):
                if attacker.is_rule_box and not defender.is_rule_box:
                    return 0

            def_ab = defender.ability.get("name") if defender.is_ability_active(self) else None
            # Crustle: Mysterious Rock Inn (blocks all damage from Pokémon ex)
            if def_ab == "Mysterious Rock Inn" and attacker.is_rule_box:
                return 0
            # Cornerstone Mask Ogerpon ex: Cornerstone Stance (blocks all damage from Pokémon with an Ability)
            if def_ab == "Cornerstone Stance" and attacker.has_ability(self):
                return 0
            # Milotic ex: Sparkling Scales (blocks all damage & effects from Tera Pokémon)
            if def_ab == "Sparkling Scales" and attacker.is_tera:
                return 0
            # Bouffalant: Curly Wall (-60 damage to Basic Colorless if 2+ Bouffalant in play; disabled by Team Rocket's Watchtower)
            opp_in_play = [opponent.active_pokemon] + opponent.bench
            bouff_count = sum(1 for p in opp_in_play if p and p.is_ability_active(self) and p.ability.get("name") == "Curly Wall")
            if bouff_count >= 2 and defender.stage == "Basic" and defender.element == EnergyType.COLORLESS:
                damage = max(0, damage - 60)

        return max(0, damage)

    def _handle_attack(self, attack_idx: int, verbose: bool = True):
        player = self.get_active_player()
        opponent = self.get_opponent_player()
        attacker = player.active_pokemon
        defender = opponent.active_pokemon

        if not attacker or not defender:
            return

        # Special Condition: Confusion Check
        if attacker.is_confused():
            if random.random() < 0.5:
                attacker.apply_damage(30, verbose)
                if verbose:
                    print(f"  Confusion check: Tails! {attacker.name} took 30 self-damage and attack failed.")
                self._handle_simultaneous_knockouts(extra_prizes_active=0, verbose=verbose, from_attack_damage=False)
                return
            elif verbose:
                print(f"  Confusion check: Heads! {attacker.name} attacked through Confusion.")

        raw_attack = attacker.attacks[attack_idx]
        # Resolve Night Joker / Seek Inspiration (mutates deck discard for Seek Inspiration)
        chosen_attack, _ = self._resolve_copied_attack(attacker, raw_attack, player, opponent, mutate=True, verbose=verbose)
        if chosen_attack.get("effect") in ("copy_benched_n_attack", "seek_inspiration"):
            # No valid attack was copied
            if verbose:
                print(f"  {chosen_attack['name']} had no valid attack target to copy.")
            return

        bench_damage = chosen_attack.get('bench_damage', 0)
        damage_multiplier = chosen_attack.get('damage_multiplier')
        scaling_type = chosen_attack.get('scaling_type')
        extra_prizes = chosen_attack.get('extra_prizes', 0)
        target_any = chosen_attack.get('target_any', False)
        inflicts_cond = chosen_attack.get('inflicts_condition')
        cures_cond = chosen_attack.get('cures_conditions', False)
        discard_all_e = chosen_attack.get('discard_all_energy', False)
        draw_count = chosen_attack.get('draw_count', 0)
        mill_count = chosen_attack.get('mill_count', 0)
        multi_target = chosen_attack.get('multi_target_count', 0)
        coin_flip_bonus = chosen_attack.get('coin_flip_bonus', 0)
        coin_flip_streak_bonus = chosen_attack.get('coin_flip_streak_bonus', 0)
        bounce_self = chosen_attack.get('bounce_self', False)
        is_damage_counters = chosen_attack.get('is_damage_counters', False)
        heal_amount = chosen_attack.get('heal_amount', 0)
        self_damage = chosen_attack.get('self_damage', 0)
        item_lock = chosen_attack.get('item_lock', False)
        cannot_attack_next = chosen_attack.get('cannot_attack_next_turn', False)

        # Compute base damage (and execute coin flips cleanly)
        if coin_flip_streak_bonus > 0:
            # Mega Kangaskhan ex Rapid-Fire Combo: flip until tails (+50 per heads)
            heads = 0
            while random.random() < 0.5 and heads < 10:
                heads += 1
            adj_attack = dict(chosen_attack)
            adj_attack["coin_flip_streak_bonus"] = 0
            adj_attack["damage"] = chosen_attack.get("damage", 0) + heads * coin_flip_streak_bonus
            damage = self.estimate_attack_damage(attacker, defender, adj_attack, player, opponent, _recurse=False)
        elif coin_flip_bonus > 0:
            heads = 1 if random.random() < 0.5 else 0
            adj_attack = dict(chosen_attack)
            adj_attack["coin_flip_bonus"] = 0
            adj_attack["damage"] = chosen_attack.get("damage", 0) + heads * coin_flip_bonus
            damage = self.estimate_attack_damage(attacker, defender, adj_attack, player, opponent, _recurse=False)
        else:
            damage = self.estimate_attack_damage(attacker, defender, chosen_attack, player, opponent, _recurse=False)

        # Execute resource-costing attack side effects
        if damage_multiplier == "energy_discard":
            in_play = [player.active_pokemon] + player.bench
            for p in in_play:
                if p:
                    basic_e = [e for e in p.attached_energy if not getattr(e, 'is_special', False)]
                    for e in basic_e:
                        p.attached_energy.remove(e)
                        player.discard_pile.append(e)
        elif scaling_type == "discard_energy_from_hand":
            basic_e_hand = [c for c in player.hand if isinstance(c, EnergyCard) and not getattr(c, 'is_special', False)]
            for e in basic_e_hand:
                player.hand.remove(e)
                player.discard_pile.append(e)

        if discard_all_e:
            player.discard_pile.extend(attacker.attached_energy)
            attacker.attached_energy.clear()
            if verbose:
                print(f"  {chosen_attack['name']} discarded all energy attached to {attacker.name}.")

        if verbose:
            print(f"{attacker.name} uses {chosen_attack['name']} for {damage} total damage!")

        # Multi-target attack (e.g. Kyurem Trifrost: 110 damage to up to 3 opponent Pokémon)
        if multi_target > 0:
            raw_hit = chosen_attack.get("damage", 0)
            opp_pool = [p for p in ([opponent.active_pokemon] + opponent.bench) if p]
            # Sort to snipe KO-able / low HP targets (Tera Pokémon on bench are immune to bench attack damage!)
            valid_pool = [
                p for p in opp_pool
                if (p is opponent.active_pokemon) or not p.is_tera
            ]
            valid_pool.sort(key=lambda p: (0 if (p.get_effective_max_hp() - p.damage_counters) <= raw_hit else 1, -p.prize_yield, p.get_effective_max_hp() - p.damage_counters))
            for tgt in valid_pool[:multi_target]:
                hit = damage if tgt is opponent.active_pokemon else raw_hit
                tgt.apply_damage(hit, verbose)
        elif target_any:
            # Snipe attacks (Scream Tail / Fezandipiti ex Cruel Arrow): choose best target across active + non-Tera bench
            opp_pool = [opponent.active_pokemon] + [b for b in opponent.bench if not b.is_tera]
            best_tgt = opponent.active_pokemon
            best_val = -1e9
            for tgt in opp_pool:
                hit = damage if tgt is opponent.active_pokemon else self.estimate_attack_damage(attacker, tgt, chosen_attack, player, opponent, _recurse=False)
                # Bench hits don't apply weakness/resistance in TCG
                if tgt is not opponent.active_pokemon:
                    hit = min(hit, chosen_attack.get("damage", 0) * (attacker.damage_counters // 10) if scaling_type == "damage_counters" else chosen_attack.get("damage", 0))
                rem = tgt.get_effective_max_hp() - tgt.damage_counters
                val = (300 * tgt.prize_yield if hit >= rem else hit) + (40 if tgt.is_rule_box else 0)
                if val > best_val:
                    best_val = val
                    best_tgt = tgt
            final_hit = damage if best_tgt is opponent.active_pokemon else (
                chosen_attack.get("damage", 0) * (attacker.damage_counters // 10) if scaling_type == "damage_counters" else chosen_attack.get("damage", 0)
            )
            best_tgt.apply_damage(final_hit, verbose)
        else:
            defender.apply_damage(damage, verbose)

        # Bench spread damage (e.g. Dragapult ex Phantom Dive 60 damage counters / Flamebody Cannon 90)
        if bench_damage > 0 and opponent.bench:
            is_phantom_dive = (chosen_attack.get("name") == "Phantom Dive")
            battle_cage = (self.active_stadium and self.active_stadium.name == "Battle Cage")
            # Phantom Dive places damage counters (blocked by Mist Energy & Battle Cage, bypasses Tera bench damage immunity);
            # Flamebody Cannon / Torrential Pump deal attack damage (blocked by Tera bench immunity, bypasses Battle Cage)
            if is_phantom_dive and battle_cage:
                eligible_bench = []
                if verbose:
                    print("  Battle Cage prevented Phantom Dive's bench damage counters!")
            else:
                eligible_bench = [
                    b for b in opponent.bench
                    if (not b.has_mist_energy() if is_phantom_dive else not b.is_tera)
                ]
            if eligible_bench:
                target_bench = min(eligible_bench, key=lambda b: (b.get_effective_max_hp() - b.damage_counters))
                target_bench.apply_damage(bench_damage, verbose)
                if verbose:
                    print(f"  {chosen_attack['name']} dealt {bench_damage} bench damage to {target_bench.name}!")

        # Inflict Special Conditions (blocked by Mist Energy and Milotic ex Sparkling Scales vs Tera)
        if inflicts_cond:
            cond_enum = getattr(SpecialCondition, inflicts_cond.upper(), None)
            blocked_by_scales = (defender.ability and defender.ability.get("name") == "Sparkling Scales" and attacker.is_tera)
            if cond_enum and not defender.is_knocked_out() and not defender.has_mist_energy() and not blocked_by_scales:
                pois_d = chosen_attack.get("poison_damage", 10)
                defender.add_special_condition(cond_enum, poison_dmg=pois_d, turn_applied=self.turn_number, verbose=verbose, game_state=self)

        # Cure attacker conditions (e.g. Miracle Force)
        if cures_cond:
            attacker.clear_special_conditions()
            if verbose:
                print(f"  {attacker.name} recovered from all Special Conditions!")

        # Draw cards on attack (e.g. Gimmighoul Collect)
        if draw_count > 0:
            player.draw_cards(draw_count)

        # Mill opponent deck (e.g. Mega Excadrill ex Undermine)
        if mill_count > 0:
            for _ in range(min(mill_count, len(opponent.deck))):
                opponent.discard_pile.append(opponent.deck.pop(0))

        # Azurill Bouncy-Bounce Charge: search deck for an Energy and attach to a Benched Pokémon
        if chosen_attack.get("effect") == "accelerate_deck_energy_bench" and player.bench:
            for i, c in enumerate(player.deck):
                if isinstance(c, EnergyCard):
                    e = player.deck.pop(i)
                    tgt = max(player.bench, key=lambda b: (1 if b.is_rule_box else 0, -len(b.attached_energy)))
                    tgt.attached_energy.append(e)
                    if verbose:
                        print(f"  Bouncy-Bounce Charge attached {e.name} from deck to benched {tgt.name}!")
                    break
            player.shuffle_deck()

        # Heal attacker / Self-damage recoil
        if heal_amount > 0:
            attacker.damage_counters = max(0, attacker.damage_counters - heal_amount)
        if self_damage > 0:
            attacker.apply_damage(self_damage, verbose)

        # Budew Itchy Pollen: lock opponent out of playing Item cards on their next turn
        if item_lock:
            self.item_locked_turn = self.turn_number + 1
            if verbose:
                print(f"  {chosen_attack['name']} locked {opponent.name} out of playing Item cards next turn!")

        # Cannot attack next turn (e.g. N's Zekrom Rampaging Thunder, Blaziken ex Smolder-sault)
        if cannot_attack_next:
            attacker.cannot_attack_turn = self.turn_number + 2

        # Bounce self to hand (e.g. Meowth ex Tuck Tail)
        if bounce_self and player.bench and not attacker.is_knocked_out():
            bounced = player.active_pokemon
            player.active_pokemon = player.bench.pop(0)
            player.active_pokemon.moved_to_active_this_turn = True
            if bounced.attached_tool:
                player.hand.append(bounced.attached_tool)
                bounced.attached_tool = None
            player.hand.extend(bounced.attached_energy)
            bounced.attached_energy = []
            bounced.damage_counters = 0
            bounced.clear_special_conditions()
            bounced.cannot_attack_turn = -1
            player.hand.append(bounced)

        # Resolve all knockouts simultaneously
        self._handle_simultaneous_knockouts(extra_prizes, verbose, from_attack_damage=(not is_damage_counters))

    def _handle_simultaneous_knockouts(self, extra_prizes_active: int = 0, verbose: bool = True, from_attack_damage: bool = True):
        """Processes knockouts across active and all benched Pokémon simultaneously."""
        for player in self.players:
            opp = self.get_opponent(player)

            # 1. Check Active Pokémon
            if player.active_pokemon and player.active_pokemon.is_knocked_out():
                defeated = player.active_pokemon
                player.pokemon_ko_last_turn = True  # Trigger for Unfair Stamp and Flip the Script
                rule_box_str = f" [Rule Box: {defeated.prize_yield} Prizes]" if defeated.is_rule_box else ""
                if verbose:
                    print(f"{defeated.name}{rule_box_str} was knocked out!")

                # Lillie's Pearl & Legacy Energy: -1 Prize card when KO'd by opponent's attack damage
                prize_reduction = 0
                if (
                    from_attack_damage
                    and defeated.attached_tool
                    and getattr(defeated.attached_tool, 'tool_prize_reduction', 0) > 0
                    and (defeated.tag == "Lillie" or "Lillie's" in defeated.name)
                ):
                    prize_reduction += defeated.attached_tool.tool_prize_reduction
                    if verbose:
                        print(f"  Lillie's Pearl reduced Prize cards taken by {defeated.attached_tool.tool_prize_reduction}!")
                if from_attack_damage and any(getattr(e, 'prize_reduction', 0) > 0 for e in defeated.attached_energy):
                    prize_reduction += 1
                    if verbose:
                        print("  Legacy Energy reduced Prize cards taken by 1!")

                if defeated.attached_tool:
                    player.discard_pile.append(defeated.attached_tool)
                    defeated.attached_tool = None
                player.discard_pile.extend(defeated.attached_energy)
                player.discard_pile.append(defeated)
                player.active_pokemon = None

                raw_prizes = max(0, defeated.prize_yield + extra_prizes_active - prize_reduction)
                prizes_to_take = min(raw_prizes, len(opp.prize_cards))
                for _ in range(prizes_to_take):
                    if opp.prize_cards:
                        opp.hand.append(opp.prize_cards.pop())

                if verbose:
                    print(f"* {opp.name} took {prizes_to_take} Prize Card(s)! ({len(opp.prize_cards)} remaining)")

            # 2. Check Benched Pokémon
            for b_idx in range(len(player.bench) - 1, -1, -1):
                benched_p = player.bench[b_idx]
                if benched_p.is_knocked_out():
                    defeated = player.bench.pop(b_idx)
                    player.pokemon_ko_last_turn = True
                    if verbose:
                        print(f"Benched {defeated.name} was knocked out!")

                    prize_reduction = 0
                    if (
                        from_attack_damage
                        and defeated.attached_tool
                        and getattr(defeated.attached_tool, 'tool_prize_reduction', 0) > 0
                        and (defeated.tag == "Lillie" or "Lillie's" in defeated.name)
                    ):
                        prize_reduction += defeated.attached_tool.tool_prize_reduction
                    if from_attack_damage and any(getattr(e, 'prize_reduction', 0) > 0 for e in defeated.attached_energy):
                        prize_reduction += 1

                    if defeated.attached_tool:
                        player.discard_pile.append(defeated.attached_tool)
                        defeated.attached_tool = None
                    player.discard_pile.extend(defeated.attached_energy)
                    player.discard_pile.append(defeated)

                    raw_prizes = max(0, defeated.prize_yield - prize_reduction)
                    prizes_to_take = min(raw_prizes, len(opp.prize_cards))
                    for _ in range(prizes_to_take):
                        if opp.prize_cards:
                            opp.hand.append(opp.prize_cards.pop())

                    if verbose:
                        print(f"* {opp.name} took {prizes_to_take} Prize Card(s) from bench KO! ({len(opp.prize_cards)} remaining)")

        # Win condition checks
        for player in self.players:
            opp = self.get_opponent(player)
            if len(opp.prize_cards) == 0:
                self.winner = opp
                self.win_reason = f"{opp.name} won by taking all prize cards."
                self.game_over = True
                if verbose:
                    print(self.win_reason)
                return

            if player.active_pokemon is None and len(player.bench) == 0:
                self.winner = opp
                self.win_reason = f"{opp.name} won as {player.name} has no Pokémon left in play (bench wipe)."
                self.game_over = True
                if verbose:
                    print(self.win_reason)
                return

            if player.active_pokemon is None and len(player.bench) > 0:
                # Smart promotion: promote best powered/healthy attacker from bench
                best_b_idx = max(
                    range(len(player.bench)),
                    key=lambda idx: (
                        len(player.bench[idx].attached_energy) * 35
                        + (40 if player.bench[idx].is_rule_box else 0)
                        - player.bench[idx].damage_counters * 0.2
                    )
                )
                player.active_pokemon = player.bench.pop(best_b_idx)
                player.active_pokemon.moved_to_active_this_turn = True
                if verbose:
                    print(f"{player.name} promoted {player.active_pokemon.name} to Active.")

        # Enforce Area Zero bench shrink if the last Tera Pokémon was KO'd
        self._enforce_bench_limits(verbose)

    def clone(self):
        cloned_p1 = self.players[0].clone()
        cloned_p2 = self.players[1].clone()
        cloned_game = GameState(cloned_p1, cloned_p2)
        cloned_game.active_player_index = self.active_player_index
        cloned_game.turn_number = self.turn_number
        cloned_game.supporter_played_this_turn = self.supporter_played_this_turn
        cloned_game.energy_attached_this_turn = self.energy_attached_this_turn
        cloned_game.retreated_this_turn = self.retreated_this_turn
        if self.active_stadium:
            cloned_game.active_stadium = self.active_stadium.clone()
        cloned_game.stadium_played_this_turn = self.stadium_played_this_turn
        cloned_game.stadium_ability_used_this_turn = self.stadium_ability_used_this_turn
        cloned_game.attacks_used_this_turn = self.attacks_used_this_turn
        cloned_game.item_locked_turn = self.item_locked_turn
        cloned_game.kieran_bonus_this_turn = self.kieran_bonus_this_turn
        cloned_game.mulligans = list(self.mulligans)
        cloned_game.game_over = self.game_over
        if self.winner:
            cloned_game.winner = cloned_p1 if self.winner == self.players[0] else cloned_p2
        cloned_game.win_reason = self.win_reason
        return cloned_game

    def display_board_state(self, verbose: bool = True):
        if not verbose:
            return
        p1 = self.players[0]
        p2 = self.players[1]
        print("\n" + "=" * 60)
        print(f"Turn {self.turn_number + 1} | Active: {self.get_active_player().name} | Stadium: {self.active_stadium.name if self.active_stadium else 'None'}")
        print("-" * 60)
        print(f"[{p2.name}] Deck: {len(p2.deck)} | Hand: {len(p2.hand)} | Prizes: {len(p2.prize_cards)}")
        if p2.active_pokemon:
            tool_str = f" [Tool: {p2.active_pokemon.attached_tool.name}]" if p2.active_pokemon.attached_tool else ""
            cond_str = f" [Cond: {', '.join(k.value for k in p2.active_pokemon.special_conditions)}]" if p2.active_pokemon.special_conditions else ""
            print(f"  Active: {p2.active_pokemon.name} ({p2.active_pokemon.damage_counters}/{p2.active_pokemon.get_effective_max_hp()} HP, {len(p2.active_pokemon.attached_energy)} Energy){tool_str}{cond_str}")
        print(f"  Bench: {', '.join(b.name for b in p2.bench) if p2.bench else 'Empty'}")
        print("-" * 60)
        print(f"[{p1.name}] Deck: {len(p1.deck)} | Hand: {len(p1.hand)} | Prizes: {len(p1.prize_cards)}")
        if p1.active_pokemon:
            tool_str = f" [Tool: {p1.active_pokemon.attached_tool.name}]" if p1.active_pokemon.attached_tool else ""
            cond_str = f" [Cond: {', '.join(k.value for k in p1.active_pokemon.special_conditions)}]" if p1.active_pokemon.special_conditions else ""
            print(f"  Active: {p1.active_pokemon.name} ({p1.active_pokemon.damage_counters}/{p1.active_pokemon.get_effective_max_hp()} HP, {len(p1.active_pokemon.attached_energy)} Energy){tool_str}{cond_str}")
        print(f"  Bench: {', '.join(b.name for b in p1.bench) if p1.bench else 'Empty'}")
        print(f"  Hand: {', '.join(c.name for c in p1.hand)}")
        print("=" * 60 + "\n")

    def run_game(self, verbose: bool = True, max_turns: int = 100):
        self.setup_game(verbose)
        if self.game_over:
            return self.winner, self.win_reason

        while not self.game_over and self.turn_number < max_turns:
            active_player = self.get_active_player()
            actions_this_turn = 0

            while actions_this_turn < 50:
                if verbose:
                    self.display_board_state(verbose)

                legal_moves = self.get_legal_moves()
                if not legal_moves:
                    break

                chosen_move = active_player.controller.choose_action(self, legal_moves)

                if verbose:
                    move_details = " ".join(map(str, chosen_move))
                    print(f"{active_player.name} chooses: {move_details}")

                turn_ended = self.handle_action(chosen_move, verbose)
                actions_this_turn += 1
                if turn_ended or self.game_over:
                    break

            if self.game_over:
                break

            self.switch_turns(verbose)

        if not self.game_over:
            self.game_over = True
            p1_prizes = len(self.players[0].prize_cards)
            p2_prizes = len(self.players[1].prize_cards)
            if p1_prizes < p2_prizes:
                self.winner = self.players[0]
                self.win_reason = f"{self.players[0].name} won on turn limit with fewer prize cards remaining ({p1_prizes} vs {p2_prizes})."
            elif p2_prizes < p1_prizes:
                self.winner = self.players[1]
                self.win_reason = f"{self.players[1].name} won on turn limit with fewer prize cards remaining ({p2_prizes} vs {p1_prizes})."
            else:
                self.winner = None
                self.win_reason = "Match resulted in a draw on turn limit with identical prize counts."

        return self.winner, self.win_reason


# ============================================================================
# 5. AI Controllers (TurnBasedGreedyAI & Information-Set MCTS)
# ============================================================================

class TurnBasedGreedyAI:
    """
    Tactical heuristic AI for modern Standard format:
    - Evaluates real dynamic attack damage (weakness, resistance, scaling, walls, bench spread).
    - Sequences draw/search abilities & items before committing energy/supporters.
    - Retreats out of walled matchups or low-damage actives when a ready bench attacker exists.
    - Avoids wasteful Psychic Embrace loops or premature self-KO Cursed Blasts.
    """
    def _best_attack_move(self, game_state: GameState, legal_moves: list) -> Tuple[Optional[tuple], int]:
        player = game_state.get_active_player()
        opp = game_state.get_opponent_player()
        attacker = player.active_pokemon
        defender = opp.active_pokemon
        if not attacker or not defender:
            return None, 0

        best_move = None
        best_val = -1
        best_dmg = 0
        rem_hp = max(10, defender.get_effective_max_hp() - defender.damage_counters)

        for move in legal_moves:
            if move[0] != 'attack':
                continue
            atk = attacker.attacks[move[1]]
            dmg = game_state.estimate_attack_damage(attacker, defender, atk, player, opp)
            bench_val = atk.get('bench_damage', 0) if opp.bench else 0
            multi_val = (atk.get('damage', 0) * min(len(opp.bench), max(0, atk.get('multi_target_count', 1) - 1)))
            ko_bonus = (250 * (defender.prize_yield + atk.get('extra_prizes', 0))) if dmg >= rem_hp else 0
            draw_bonus = atk.get('draw_count', 0) * 15
            total_val = dmg + bench_val + multi_val + ko_bonus + draw_bonus
            # Penalize self-discarding all energy if a non-discard attack already KOs
            if atk.get('discard_all_energy', False) and dmg < rem_hp:
                total_val -= 25
            if total_val > best_val:
                best_val = total_val
                best_move = move
                best_dmg = dmg + bench_val + multi_val

        return best_move, best_dmg

    def choose_action(self, game_state: GameState, legal_moves: list) -> tuple:
        player = game_state.get_active_player()
        opp = game_state.get_opponent_player()
        in_play = [player.active_pokemon] + player.bench

        # 0. Immediate Game-Winning Lethal Check (never shuffle hand or delay when an immediate attack wins the game!)
        best_attack, best_dmg = self._best_attack_move(game_state, legal_moves)
        if best_attack and opp.active_pokemon and player.active_pokemon:
            atk_obj = player.active_pokemon.attacks[best_attack[1]]
            rem_hp_now = max(10, opp.active_pokemon.get_effective_max_hp() - opp.active_pokemon.damage_counters)
            direct_dmg = game_state.estimate_attack_damage(player.active_pokemon, opp.active_pokemon, atk_obj, player, opp)
            prizes_if_ko = opp.active_pokemon.prize_yield + atk_obj.get('extra_prizes', 0)
            if direct_dmg >= rem_hp_now and (prizes_if_ko >= len(player.prize_cards) or len(opp.bench) == 0):
                return best_attack

        # 0b. Immediate 2-Step Lethal via Retreat / Switch / Boss's Orders / Prime Catcher / Counter Catcher / Cursed Blast!
        if opp.active_pokemon:
            rem_active_hp = max(10, opp.active_pokemon.get_effective_max_hp() - opp.active_pokemon.damage_counters)
            # Check if retreating or Switch into a bench attacker immediately wins the game
            for move in legal_moves:
                if move[0] == 'retreat' or (move[0] == 'play_item' and player.hand[move[1]].name == "Switch" and len(move) >= 3):
                    b_idx = move[1] if move[0] == 'retreat' else move[2]
                    if 0 <= b_idx < len(player.bench):
                        cand = player.bench[b_idx]
                        if cand.attacks:
                            was_m = cand.moved_to_active_this_turn
                            cand.moved_to_active_this_turn = True
                            for a in cand.attacks:
                                if cand.can_afford(a['cost'], game_state, player, a['name']):
                                    d = game_state.estimate_attack_damage(cand, opp.active_pokemon, a, player, opp)
                                    if d >= rem_active_hp and (opp.active_pokemon.prize_yield + a.get('extra_prizes', 0) >= len(player.prize_cards) or len(opp.bench) == 0):
                                        cand.moved_to_active_this_turn = was_m
                                        return move
                            cand.moved_to_active_this_turn = was_m

            # Check if Boss's Orders / Counter Catcher / Prime Catcher gusts a bench Pokémon for an immediate game-winning KO!
            for move in legal_moves:
                is_boss = (move[0] == 'play_supporter' and player.hand[move[1]].name == "Boss's Orders" and len(move) >= 3)
                is_cc = (move[0] == 'play_item' and player.hand[move[1]].name == "Counter Catcher" and len(move) >= 3)
                is_pc = (move[0] == 'play_item' and player.hand[move[1]].name == "Prime Catcher" and len(move) >= 4)
                if is_boss or is_cc or is_pc:
                    ob_idx = move[2]
                    if 0 <= ob_idx < len(opp.bench):
                        tgt_opp = opp.bench[ob_idx]
                        tgt_hp = max(10, tgt_opp.get_effective_max_hp() - tgt_opp.damage_counters)
                        atk_cand = player.bench[move[3]] if (is_pc and move[3] < len(player.bench)) else player.active_pokemon
                        if atk_cand and atk_cand.attacks:
                            was_m = atk_cand.moved_to_active_this_turn
                            if is_pc:
                                atk_cand.moved_to_active_this_turn = True
                            for a in atk_cand.attacks:
                                if atk_cand.can_afford(a['cost'], game_state, player, a['name']):
                                    d = game_state.estimate_attack_damage(atk_cand, tgt_opp, a, player, opp)
                                    if d >= tgt_hp and (tgt_opp.prize_yield + a.get('extra_prizes', 0) >= len(player.prize_cards)):
                                        atk_cand.moved_to_active_this_turn = was_m
                                        return move
                            atk_cand.moved_to_active_this_turn = was_m

            # Check if Cursed Blast (when safe on prizes) immediately wins or unlocks game-winning KO on Active!
            for move in legal_moves:
                if move[0] == 'use_pokemon_ability' and move[2] == "Cursed Blast" and len(move) >= 4:
                    src = in_play[move[1]]
                    blast_dmg = 130 if src and src.name == "Dusknoir" else 50
                    opp_t_idx = move[3]
                    opp_tgt = opp.active_pokemon if opp_t_idx == 0 else (opp.bench[opp_t_idx - 1] if (opp_t_idx - 1) < len(opp.bench) else None)
                    if not opp_tgt:
                        continue
                    tgt_hp = max(10, opp_tgt.get_effective_max_hp() - opp_tgt.damage_counters)
                    direct_ko_wins = (blast_dmg >= tgt_hp and opp_tgt.prize_yield >= len(player.prize_cards))
                    # Never self-KO if opponent has 1 prize left unless we win simultaneously!
                    if len(opp.prize_cards) <= 1 and not direct_ko_wins:
                        continue
                    if direct_ko_wins:
                        return move
                    # Enables immediate Active KO that wouldn't KO otherwise
                    if opp_t_idx == 0 and best_dmg > 0 and best_dmg < rem_active_hp and (best_dmg + blast_dmg) >= rem_active_hp:
                        if opp.active_pokemon.prize_yield >= len(player.prize_cards) or opp.active_pokemon.prize_yield >= 2:
                            return move

        # 1. High-value Draw / Search / Setup Abilities first (with Deck-Out Safety Guard!)
        priority_abilities = {
            "Flip the Script", "Squawk and Seize", "Quick Search", "Tandem Unit",
            "Run Errand", "Coin Bonus", "Recon Directive", "Teal Dance",
            "Ripening Charge", "Boom Boom Groove", "Seething Spirit", "Fan Call",
            "Metal Maker", "Trade", "Refinement", "Run Away Draw", "Adrena-Brain", "Toxic Powder"
        }
        draw_abilities = {"Flip the Script", "Squawk and Seize", "Run Errand", "Coin Bonus", "Recon Directive", "Teal Dance", "Trade", "Refinement", "Run Away Draw"}
        for move in legal_moves:
            if move[0] == 'use_pokemon_ability' and move[2] in priority_abilities:
                ab_n = move[2]
                if ab_n == "Squawk and Seize" and (len(player.hand) >= 5 or len(player.deck) <= 10):
                    continue
                if ab_n in draw_abilities and len(player.deck) <= 6:
                    continue
                if ab_n in ("Trade", "Refinement") and len(player.hand) >= 7 and len(player.deck) <= 14:
                    continue
                return move

        # Smart Psychic Embrace: attach only to Psychic Pokémon that still need energy or scale with damage counters
        for move in legal_moves:
            if move[0] == 'use_pokemon_ability' and move[2] == "Psychic Embrace":
                tgt = in_play[move[3]]
                if tgt:
                    scales_with_dmg = any(a.get("scaling_type") == "damage_counters" for a in tgt.attacks)
                    needs_energy = any(not tgt.can_afford(a['cost'], game_state, player, a['name']) for a in tgt.attacks)
                    if scales_with_dmg or needs_energy:
                        return move

        # 2. Search / Setup Items & Stadiums before Energy/Supporter commitment (respect deck-out guard!)
        setup_items = {
            "Precious Trolley", "Buddy-Buddy Poffin", "Nest Ball", "Rare Candy",
            "Ultra Ball", "Master Ball", "Secret Box", "Earthen Vessel",
            "Electric Generator", "Bug Catching Set", "Wondrous Patch",
            "Night Stretcher", "Super Rod", "Max Rod", "Dusk Ball",
            "Poké Pad", "Mega Signal", "N's PP Up", "Brilliant Blender",
            "Pokégear 3.0", "Sacred Ash", "Energy Retrieval", "Energy Switch"
        }
        deck_thin_items = {"Buddy-Buddy Poffin", "Nest Ball", "Ultra Ball", "Master Ball", "Secret Box", "Earthen Vessel", "Poké Pad", "Mega Signal", "Brilliant Blender", "Pokégear 3.0", "Bug Catching Set", "Dusk Ball"}
        for move in legal_moves:
            if move[0] == 'play_item' and player.hand[move[1]].name in setup_items:
                iname = player.hand[move[1]].name
                if iname in deck_thin_items and len(player.deck) <= 5:
                    continue
                if iname == "Brilliant Blender" and len(player.deck) <= 12:
                    continue
                return move

        # 3. Bench Basics & Evolve
        for move in legal_moves:
            if move[0] == 'evolve':
                return move
        for move in legal_moves:
            if move[0] == 'play_pokemon':
                return move

        # 4. Play Stadium / Use Stadium Ability
        for move in legal_moves:
            if move[0] in ('play_stadium', 'use_stadium_ability'):
                return move

        # 5. Smart Energy Attachment (prefer Pokémon that need that energy type to unlock attacks)
        energy_moves = [m for m in legal_moves if m[0] == 'attach_energy']
        if energy_moves:
            best_e_move = energy_moves[0]
            best_e_score = -1e9
            for m in energy_moves:
                e_card = player.hand[m[1]]
                tgt = in_play[m[2]]
                if not tgt:
                    continue
                score = 0.0
                if getattr(e_card, 'on_attach_switch', False) and m[2] > 0:
                    score += 60 if tgt.is_rule_box or len(tgt.attached_energy) > 0 else -10
                needs = any(not tgt.can_afford(a['cost'], game_state, player, a['name']) for a in tgt.attacks)
                if needs:
                    score += 80
                if m[2] == 0:
                    score += 35
                needed_types = {c for a in tgt.attacks for c in a['cost'] if c != EnergyType.COLORLESS}
                if e_card.energy_type in needed_types or getattr(e_card, 'is_rainbow', False) or getattr(e_card, 'is_reversal', False) or (getattr(e_card, 'is_basic_rainbow', False) and tgt.stage == "Basic"):
                    score += 50
                if tgt.name == "Mega Excadrill ex" and tgt.get_total_energy_units(game_state, player) < 5:
                    score += 70
                if tgt.name == "Munkidori" and e_card.energy_type == EnergyType.DARKNESS and not any(e.energy_type == EnergyType.DARKNESS for e in tgt.attached_energy):
                    score += 90
                if score > best_e_score:
                    best_e_score = score
                    best_e_move = m
            return best_e_move

        # 6. Smart Tool Attachment
        tool_moves = [m for m in legal_moves if m[0] == 'attach_tool']
        if tool_moves:
            best_t_move = tool_moves[0]
            best_t_score = -1e9
            for m in tool_moves:
                tool = player.hand[m[1]]
                tgt = in_play[m[2]]
                if not tgt:
                    continue
                sc = 10.0 + (20.0 if m[2] == 0 else 0.0)
                if tool.name == "Ancient Booster Energy Capsule":
                    sc += 100 if (tgt.is_ancient or tgt.tag == "Ancient") else -50
                elif tool.name == "Sparkling Crystal":
                    sc += 100 if tgt.is_tera else -50
                elif tool.name == "Lillie's Pearl":
                    sc += 100 if (tgt.tag == "Lillie" or "Lillie's" in tgt.name) else -50
                elif tool.name == "Bravery Charm":
                    sc += 60 if tgt.stage == "Basic" else -50
                elif tool.name == "Hero's Cape":
                    sc += 90 if tgt.name in ("Drifloon", "Crustle", "Alakazam") or tgt.is_rule_box else 30
                elif tool.name == "Maximum Belt":
                    sc += 80 if m[2] == 0 else 20
                elif tool.name == "Air Balloon":
                    sc += 75 if tgt.retreat_cost >= 2 else 35
                elif tool.name == "Counter Gain":
                    sc += 70 if m[2] == 0 else 30
                if sc > best_t_score:
                    best_t_score = sc
                    best_t_move = m
            return best_t_move

        # 7. Supporters (draw/acceleration first; smart Boss's Orders target selection when gusting secures a KO or bypasses a wall)
        supporter_moves = [m for m in legal_moves if m[0] == 'play_supporter']
        if supporter_moves:
            boss_moves = [m for m in supporter_moves if player.hand[m[1]].name == "Boss's Orders"]
            non_boss = [m for m in supporter_moves if player.hand[m[1]].name != "Boss's Orders"]

            # Check if Boss's Orders bypasses a wall (best_dmg == 0) or secures a higher-prize KO on bench
            if boss_moves and player.active_pokemon and opp.bench:
                best_boss = None
                best_boss_val = -1e9
                for bm in boss_moves:
                    ob = bm[2] if len(bm) >= 3 else 0
                    if ob >= len(opp.bench):
                        continue
                    b_tgt = opp.bench[ob]
                    b_hp = max(10, b_tgt.get_effective_max_hp() - b_tgt.damage_counters)
                    b_dmg = max(
                        (game_state.estimate_attack_damage(player.active_pokemon, b_tgt, a, player, opp)
                         for a in player.active_pokemon.attacks if player.active_pokemon.can_afford(a['cost'], game_state, player, a['name'])),
                        default=0
                    )
                    val = (b_tgt.prize_yield * 300 if b_dmg >= b_hp and b_dmg > 0 else b_dmg) + b_tgt.prize_yield * 40
                    if val > best_boss_val and (b_dmg >= b_hp or (best_dmg == 0 and b_dmg > 0)):
                        best_boss_val = val
                        best_boss = bm
                if best_boss:
                    return best_boss

            if non_boss:
                supp_order = [
                    "Professor Sada's Vitality", "Crispin", "Dawn", "Hilda", "Arven",
                    "Brock's Scouting", "Colress's Tenacity", "Cyrano", "Ciphermaniac's Codebreaking",
                    "Lillie's Determination", "Carmine", "Professor's Research", "Lana's Aid",
                    "Kieran", "Iono", "Judge"
                ]
                non_boss.sort(key=lambda m: supp_order.index(player.hand[m[1]].name) if player.hand[m[1]].name in supp_order else 99)
                chosen_s = non_boss[0]
                chosen_name = player.hand[chosen_s[1]].name
                # Don't deck ourselves out with draw-discard Supporters when deck is low!
                if chosen_name in ("Professor's Research", "Carmine") and len(player.deck) <= 10:
                    chosen_s = None
                elif chosen_name in ("Lillie's Determination", "Judge", "Iono") and (len(player.deck) + len(player.hand)) <= 8:
                    chosen_s = None
                # Don't discard/shuffle away a huge Alakazam hand
                elif chosen_name in ("Professor's Research", "Carmine", "Judge", "Iono") and any(p and p.name == "Alakazam" for p in in_play) and len(player.hand) >= 6:
                    chosen_s = None
                if chosen_s is not None:
                    return chosen_s

        # 8. Remaining Disruption / Smart Gust Items (Unfair Stamp, Dangerous Laser, Prime Catcher, Counter Catcher)
        for move in legal_moves:
            if move[0] == 'play_item':
                item_name = player.hand[move[1]].name
                if item_name in ("Unfair Stamp", "Dangerous Laser"):
                    return move
        gust_items = [m for m in legal_moves if m[0] == 'play_item' and player.hand[m[1]].name in ("Prime Catcher", "Counter Catcher")]
        if gust_items and opp.bench:
            best_g = None
            best_gv = -1e9
            for gm in gust_items:
                ob = gm[2] if len(gm) >= 3 else 0
                if ob >= len(opp.bench):
                    continue
                b_tgt = opp.bench[ob]
                b_hp = max(10, b_tgt.get_effective_max_hp() - b_tgt.damage_counters)
                atk_cand = player.bench[gm[3]] if (len(gm) >= 4 and gm[3] < len(player.bench)) else player.active_pokemon
                b_dmg = 0
                if atk_cand and atk_cand.attacks:
                    was_m = atk_cand.moved_to_active_this_turn
                    if len(gm) >= 4:
                        atk_cand.moved_to_active_this_turn = True
                    b_dmg = max(
                        (game_state.estimate_attack_damage(atk_cand, b_tgt, a, player, opp)
                         for a in atk_cand.attacks if atk_cand.can_afford(a['cost'], game_state, player, a['name'])),
                        default=0
                    )
                    atk_cand.moved_to_active_this_turn = was_m
                if b_dmg >= b_hp or (best_dmg == 0 and b_dmg > 0):
                    val = b_tgt.prize_yield * 300 + b_dmg
                    if val > best_gv:
                        best_gv = val
                        best_g = gm
            if best_g:
                return best_g

        # 9. Smart Cursed Blast (ONLY if safe on prizes AND it either KOs a target or unlocks a KO on Active!)
        if len(opp.prize_cards) > 1 and opp.active_pokemon:
            rem_a = max(10, opp.active_pokemon.get_effective_max_hp() - opp.active_pokemon.damage_counters)
            best_cb = None
            best_cb_val = 0
            for move in legal_moves:
                if move[0] == 'use_pokemon_ability' and move[2] == "Cursed Blast":
                    src = in_play[move[1]]
                    blast_dmg = 130 if src and src.name == "Dusknoir" else 50
                    ot = move[3] if len(move) >= 4 else 0
                    tgt = opp.active_pokemon if ot == 0 else (opp.bench[ot - 1] if (ot - 1) < len(opp.bench) else None)
                    if not tgt:
                        continue
                    t_hp = max(10, tgt.get_effective_max_hp() - tgt.damage_counters)
                    val = 0
                    if blast_dmg >= t_hp:
                        val = tgt.prize_yield * 200
                    elif ot == 0 and best_dmg > 0 and best_dmg < rem_a and (best_dmg + blast_dmg) >= rem_a:
                        val = opp.active_pokemon.prize_yield * 180
                    if val > best_cb_val:
                        best_cb_val = val
                        best_cb = move
            if best_cb:
                return best_cb

        # 10. Evaluate Active Attack vs Smart Retreat / Switch (including Mega Lopunny ex Gale Thrust +170 switch-in!)
        if opp.active_pokemon:
            best_swap = None
            best_swap_dmg = best_dmg
            for move in legal_moves:
                is_ret = (move[0] == 'retreat')
                is_sw = (move[0] == 'play_item' and player.hand[move[1]].name == "Switch" and len(move) >= 3)
                if is_ret or is_sw:
                    b_idx = move[1] if is_ret else move[2]
                    if 0 <= b_idx < len(player.bench):
                        cand = player.bench[b_idx]
                        if cand.attacks:
                            was_moved = cand.moved_to_active_this_turn
                            cand.moved_to_active_this_turn = True
                            cand_best = max(
                                (game_state.estimate_attack_damage(cand, opp.active_pokemon, a, player, opp)
                                 for a in cand.attacks if cand.can_afford(a['cost'], game_state, player, a['name'])),
                                default=0
                            )
                            cand.moved_to_active_this_turn = was_moved
                            if (cand_best > best_swap_dmg + 40) or (best_dmg == 0 and cand_best > best_swap_dmg):
                                best_swap_dmg = cand_best
                                best_swap = move
            if best_swap:
                return best_swap

            if best_dmg == 0:
                for move in legal_moves:
                    if move[0] == 'use_pokemon_ability' and move[2] == "Subjugating Chains":
                        return move

        if best_attack and best_dmg > 0:
            return best_attack

        if best_attack:
            return best_attack

        return ('pass',)


class MCTSNode:
    """
    Single-Observer Information-Set MCTS (SO-ISMCTS) Node (Cowling, Powley & Whitehouse, 2012).
    - Keyed by index-independent semantic action keys across determinizations (eliminating hand-index collisions).
    - Tracks `availability_count` (n'(v)) for proper ISMCTS-UCB availability-aware selection.
    - Stores tactical move priors `prior` P(a|s) for PUCT guidance without sacrificing asymptotic optimality.
    """
    def __init__(
        self,
        game_state: Optional[GameState] = None,
        parent=None,
        move=None,
        action_key=None,
        acting_player_idx: Optional[int] = None,
        prior: float = 0.5
    ):
        self.game_state = game_state  # Kept for legacy callers; SO-ISMCTS passes sampled state down dynamically
        self.parent = parent
        self.move = move
        self.action_key = action_key
        self.acting_player_idx = (
            acting_player_idx
            if acting_player_idx is not None
            else (game_state.active_player_index if game_state is not None else 0)
        )
        self.prior = prior
        self.children: List["MCTSNode"] = []
        self.children_by_key: Dict[tuple, "MCTSNode"] = {}
        self.visits = 0
        self.availability_count = 0
        self.total_score = 0.0  # Stored from parent's acting_player_idx perspective!
        self.max_score = -float('inf')  # Best achieved score (prevents same-turn multi-action dilution)
        self.untried_moves = game_state.get_legal_moves() if game_state is not None else []

    def effective_q(self) -> float:
        """
        Multi-action TCG value estimate: on a SAME-PLAYER continuation node (no adversary
        between move 1 and move 2), the acting player chooses the optimal follow-up rather than
        averaging over exploratory blunders like `Retreat -> Pass`. Regularizes max-child value
        with sample mean (75% best_sub + 25% mean_q) to damp Monte Carlo variance.
        """
        if self.visits == 0:
            return 0.0
        mean_q = self.total_score / self.visits
        if self.parent is not None and self.acting_player_idx == self.parent.acting_player_idx and self.children:
            best_sub = max((c.effective_q() for c in self.children if c.visits > 0), default=mean_q)
            if best_sub > mean_q:
                return 0.25 * mean_q + 0.75 * best_sub
        return mean_q

    def select_child_ismcts(
        self,
        available_keys: List[tuple],
        exploration_constant: float = 0.65,
        prior_weight: float = 0.55
    ) -> Optional["MCTSNode"]:
        """Availability-aware SO-ISMCTS UCB + decaying tactical prior selection."""
        best_score = -float('inf')
        best_child = None
        for k in available_keys:
            child = self.children_by_key.get(k)
            if child is None:
                continue
            child.availability_count += 1
            if child.visits == 0:
                return child
            # child.effective_q() is ALWAYS from THIS node's acting_player_idx perspective!
            q_val = child.effective_q()
            explore = exploration_constant * math.sqrt(math.log(max(1, child.availability_count)) / child.visits)
            prior_bonus = prior_weight * child.prior / (1.0 + child.visits)
            ucb = q_val + explore + prior_bonus
            if ucb > best_score:
                best_score = ucb
                best_child = child
        return best_child

    def select_child(self, exploration_constant: float = 1.414):
        """Legacy UCB1 child selection preserved for unit-test compatibility."""
        best_score = -float('inf')
        best_child = None
        for child in self.children:
            if child.visits == 0:
                return child
            q_val = child.total_score / child.visits
            explore = exploration_constant * math.sqrt(math.log(max(1, self.visits)) / child.visits)
            if q_val + explore > best_score:
                best_score = q_val + explore
                best_child = child
        return best_child

    def expand(self):
        """Legacy single-state expansion preserved for unit-test compatibility."""
        move = self.untried_moves.pop()
        new_state = self.game_state.clone()
        turn_ended = new_state.handle_action(move, verbose=False)
        if turn_ended and not new_state.game_over:
            new_state.switch_turns(verbose=False)
        child = MCTSNode(new_state, parent=self, move=move, acting_player_idx=new_state.active_player_index)
        self.children.append(child)
        return child

    def backpropagate(self, score_for_root: float, root_player_idx: int):
        """
        Backpropagates a zero-sum score in [-1, +1] (from `root_player_idx`'s perspective).
        Each child's `total_score` accumulates value from its PARENT's acting player perspective,
        so parent nodes always MAXIMIZE `child.total_score / child.visits` regardless of same-turn vs turn-switch!
        """
        if isinstance(root_player_idx, Player):
            root_player_idx = 0 if (self.game_state and self.game_state.players[0] == root_player_idx) else 1
        node = self
        while node is not None:
            node.visits += 1
            if node.parent is not None:
                chooser_idx = node.parent.acting_player_idx
                signed = score_for_root if chooser_idx == root_player_idx else -score_for_root
                node.total_score += signed
                if signed > node.max_score:
                    node.max_score = signed
            node = node.parent


class MCTSController:
    """
    True Single-Observer Information-Set Monte Carlo Tree Search (SO-ISMCTS) Controller.
    Fixes all 6 classic TCG MCTS pitfalls:
    1. Honest Hidden-Info Determinization: shuffles BOTH opponent hidden zones (hand+deck+prizes)
       AND active player's unknown deck+prizes (preserving only known stacked top-deck cards).
    2. Unified Single-Observer Information-Set Tree keyed by index-independent semantic actions
       with availability-aware ISMCTS-UCB (eliminating strategy fusion and visit fragmentation).
    3. Strictly Symmetric Zero-Sum Evaluation: eval(s, P1) + eval(s, P2) == 0.0000 always.
    4. Full Turn-Boundary Rollout Horizon (evaluates after complete turns, never mid-turn).
    5. Tactical PUCT Move Priors (prevents wasting iterations on Pass/0-dmg attacks while preserving exploration).
    6. Rich Search Telemetry (`last_search_stats`) for AI Coach, Replay Inspector & optimality auditing.
    """
    def __init__(
        self,
        iteration_limit: int = 200,
        simulation_depth: int = 12,
        exploration_constant: float = 0.85,
        determinizations: int = 4,
        verbose: bool = False
    ):
        self.iteration_limit = iteration_limit
        self.simulation_depth = simulation_depth
        self.exploration_constant = exploration_constant
        self.determinizations = max(1, determinizations)
        self.verbose = verbose
        self._rollout_ai = TurnBasedGreedyAI()
        self.last_search_stats: Dict = {}

    def _determinize_state(self, game_state: GameState, perspective_player: Player) -> GameState:
        """
        Honest imperfect-information determinization:
        - Opponent's unseen pool (hand + deck + prize_cards) is fully pooled & shuffled.
        - Active player's own unknown pool (deck[known_top:] + prize_cards) is ALSO pooled & shuffled
          so the AI has ZERO X-ray vision of its own topdeck or prizes (while preserving cards
          explicitly stacked via Academy at Night or Ciphermaniac's Codebreaking).
        """
        cloned = game_state.clone()
        p_idx = cloned.players.index(perspective_player)
        my_p = cloned.players[p_idx]
        opp = cloned.players[1 - p_idx]

        # 1. Shuffle opponent's completely unseen pool (hand + deck + prizes)
        opp_pool = opp.hand + opp.deck + opp.prize_cards
        random.shuffle(opp_pool)
        opp_hand_len = len(opp.hand)
        opp_prizes_len = len(opp.prize_cards)
        opp.hand = opp_pool[:opp_hand_len]
        opp.prize_cards = opp_pool[opp_hand_len:opp_hand_len + opp_prizes_len]
        opp.deck = opp_pool[opp_hand_len + opp_prizes_len:]

        # 2. Shuffle active player's OWN unknown cards (deck below known_top + prize_cards)
        known_top = max(0, min(getattr(my_p, 'known_top_deck_count', 0), len(my_p.deck)))
        known_cards = my_p.deck[:known_top]
        my_unknown_pool = my_p.deck[known_top:] + my_p.prize_cards
        random.shuffle(my_unknown_pool)
        my_prizes_len = len(my_p.prize_cards)
        my_p.prize_cards = my_unknown_pool[:my_prizes_len]
        my_p.deck = known_cards + my_unknown_pool[my_prizes_len:]

        return cloned

    @staticmethod
    def _action_key(game_state: GameState, move: tuple) -> tuple:
        """Maps a legal move tuple to an index-independent semantic key safe across determinizations."""
        player = game_state.get_active_player()
        opp = game_state.get_opponent_player()
        atype = move[0]

        if atype == 'play_pokemon':
            return ('play_pokemon', player.hand[move[1]].name)
        if atype == 'evolve':
            tgt = player.active_pokemon if move[2] == 0 else player.bench[move[2] - 1]
            return ('evolve', player.hand[move[1]].name, move[2], tgt.name if tgt else '')
        if atype == 'play_item':
            cname = player.hand[move[1]].name
            if cname in ("Counter Catcher",) and len(move) >= 3 and move[2] < len(opp.bench):
                return ('play_item', cname, opp.bench[move[2]].name, move[2])
            if cname == "Switch" and len(move) >= 3 and move[2] < len(player.bench):
                return ('play_item', cname, player.bench[move[2]].name, move[2])
            if cname == "Prime Catcher" and len(move) >= 4 and move[2] < len(opp.bench) and move[3] < len(player.bench):
                return ('play_item', cname, opp.bench[move[2]].name, move[2], player.bench[move[3]].name, move[3])
            return ('play_item', cname)
        if atype == 'attach_tool':
            tgt = player.active_pokemon if move[2] == 0 else player.bench[move[2] - 1]
            return ('attach_tool', player.hand[move[1]].name, move[2], tgt.name if tgt else '')
        if atype == 'play_stadium':
            return ('play_stadium', player.hand[move[1]].name)
        if atype == 'use_stadium_ability':
            return ('use_stadium_ability', game_state.active_stadium.name if game_state.active_stadium else '')
        if atype == 'use_pokemon_ability':
            src = player.active_pokemon if move[1] == 0 else player.bench[move[1] - 1]
            if len(move) >= 4:
                return ('use_pokemon_ability', move[1], src.name if src else '', move[2], move[3])
            return ('use_pokemon_ability', move[1], src.name if src else '', move[2])
        if atype == 'play_supporter':
            cname = player.hand[move[1]].name
            if cname == "Boss's Orders" and len(move) >= 3 and move[2] < len(opp.bench):
                return ('play_supporter', cname, opp.bench[move[2]].name, move[2])
            return ('play_supporter', cname)
        if atype == 'attach_energy':
            tgt = player.active_pokemon if move[2] == 0 else player.bench[move[2] - 1]
            return ('attach_energy', player.hand[move[1]].name, move[2], tgt.name if tgt else '')
        if atype == 'retreat':
            b = player.bench[move[1]] if move[1] < len(player.bench) else None
            return ('retreat', move[1], b.name if b else '')
        if atype == 'attack':
            atk = player.active_pokemon.attacks[move[1]] if (player.active_pokemon and move[1] < len(player.active_pokemon.attacks)) else {}
            return ('attack', move[1], atk.get('name', ''))
        return move

    def _move_prior(self, game_state: GameState, move: tuple) -> float:
        """Fast domain-informed tactical prior P(a|s) in [0.02, 1.0] for PUCT ordering."""
        player = game_state.get_active_player()
        opp = game_state.get_opponent_player()
        atype = move[0]

        if atype == 'pass':
            return 0.04

        if atype == 'attack':
            if not player.active_pokemon or not opp.active_pokemon:
                return 0.20
            atk = player.active_pokemon.attacks[move[1]]
            dmg = game_state.estimate_attack_damage(player.active_pokemon, opp.active_pokemon, atk, player, opp)
            rem = max(10, opp.active_pokemon.get_effective_max_hp() - opp.active_pokemon.damage_counters)
            if dmg >= rem and dmg > 0:
                prizes = opp.active_pokemon.prize_yield + atk.get('extra_prizes', 0)
                return 1.00 if (prizes >= len(player.prize_cards) or len(opp.bench) == 0) else 0.92
            if dmg > 0 or atk.get('item_lock', False):
                return 0.68
            if atk.get('bench_damage', 0) > 0:
                return 0.35  # Active damage walled, only bench spread lands
            return 0.06  # Completely walled 0-damage attack

        if atype == 'evolve':
            return 0.82

        if atype == 'play_pokemon':
            cname = player.hand[move[1]].name
            # Avoid needlessly benching 2-prize liabilities late-game when opponent is close to winning
            if cname in ("Fezandipiti ex", "Squawkabilly ex") and len(opp.prize_cards) <= 2 and not player.pokemon_ko_last_turn:
                return 0.25
            return 0.72

        if atype == 'use_pokemon_ability':
            ab = move[2]
            if ab == "Cursed Blast":
                src = player.active_pokemon if move[1] == 0 else player.bench[move[1] - 1]
                blast_dmg = 130 if (src and src.name == "Dusknoir") else 50
                ot = move[3] if len(move) >= 4 else 0
                tgt = opp.active_pokemon if ot == 0 else (opp.bench[ot - 1] if (ot - 1) < len(opp.bench) else None)
                if not tgt:
                    return 0.05
                t_hp = max(10, tgt.get_effective_max_hp() - tgt.damage_counters)
                if len(opp.prize_cards) <= 1 and not (blast_dmg >= t_hp and tgt.prize_yield >= len(player.prize_cards)):
                    return 0.02  # Instant self-loss!
                if blast_dmg >= t_hp:
                    return 0.90
                if ot == 0 and player.active_pokemon:
                    best_a = max(
                        (game_state.estimate_attack_damage(player.active_pokemon, opp.active_pokemon, a, player, opp)
                         for a in player.active_pokemon.attacks if player.active_pokemon.can_afford(a['cost'], game_state, player, a['name'])),
                        default=0
                    )
                    if best_a > 0 and best_a < t_hp and (best_a + blast_dmg) >= t_hp:
                        return 0.88
                return 0.25
            return 0.78

        if atype in ('retreat',):
            cand = player.bench[move[1]] if move[1] < len(player.bench) else None
            if cand and opp.active_pokemon and cand.attacks:
                was_m = cand.moved_to_active_this_turn
                cand.moved_to_active_this_turn = True
                cand_d = max(
                    (game_state.estimate_attack_damage(cand, opp.active_pokemon, a, player, opp)
                     for a in cand.attacks if cand.can_afford(a['cost'], game_state, player, a['name'])),
                    default=0
                )
                cand.moved_to_active_this_turn = was_m
                rem = max(10, opp.active_pokemon.get_effective_max_hp() - opp.active_pokemon.damage_counters)
                if cand_d >= rem and cand_d > 0:
                    return 0.96
                if cand_d > 0:
                    return 0.62
            return 0.22

        if atype == 'play_item':
            cname = player.hand[move[1]].name
            if cname == "Switch" and len(move) >= 3 and move[2] < len(player.bench) and opp.active_pokemon:
                cand = player.bench[move[2]]
                was_m = cand.moved_to_active_this_turn
                cand.moved_to_active_this_turn = True
                cand_d = max(
                    (game_state.estimate_attack_damage(cand, opp.active_pokemon, a, player, opp)
                     for a in cand.attacks if cand.can_afford(a['cost'], game_state, player, a['name'])),
                    default=0
                )
                cand.moved_to_active_this_turn = was_m
                rem = max(10, opp.active_pokemon.get_effective_max_hp() - opp.active_pokemon.damage_counters)
                if cand_d >= rem and cand_d > 0:
                    return 0.96
                return 0.55 if cand_d > 0 else 0.20
            if cname in ("Prime Catcher", "Counter Catcher") and len(move) >= 3 and move[2] < len(opp.bench):
                tgt = opp.bench[move[2]]
                t_hp = max(10, tgt.get_effective_max_hp() - tgt.damage_counters)
                atk_c = player.bench[move[3]] if (len(move) >= 4 and move[3] < len(player.bench)) else player.active_pokemon
                if atk_c and atk_c.attacks:
                    d = max(
                        (game_state.estimate_attack_damage(atk_c, tgt, a, player, opp)
                         for a in atk_c.attacks if atk_c.can_afford(a['cost'], game_state, player, a['name'])),
                        default=0
                    )
                    if d >= t_hp and d > 0:
                        return 0.95
                    if d > 0:
                        return 0.62
                return 0.30
            if cname in ("Buddy-Buddy Poffin", "Poké Pad", "Ultra Ball", "Rare Candy", "Precious Trolley", "Mega Signal", "Nest Ball", "Master Ball", "Secret Box"):
                return 0.80
            return 0.64

        if atype == 'play_supporter':
            cname = player.hand[move[1]].name
            if cname == "Boss's Orders" and len(move) >= 3 and move[2] < len(opp.bench) and player.active_pokemon:
                tgt = opp.bench[move[2]]
                t_hp = max(10, tgt.get_effective_max_hp() - tgt.damage_counters)
                d = max(
                    (game_state.estimate_attack_damage(player.active_pokemon, tgt, a, player, opp)
                     for a in player.active_pokemon.attacks if player.active_pokemon.can_afford(a['cost'], game_state, player, a['name'])),
                    default=0
                )
                if d >= t_hp and d > 0:
                    return 0.96
                if d > 0:
                    return 0.65
                return 0.25
            if cname in ("Judge", "Iono", "Professor's Research", "Carmine") and any(p and p.name == "Alakazam" for p in ([player.active_pokemon] + player.bench)) and len(player.hand) >= 6:
                return 0.12
            return 0.60

        if atype == 'attach_energy':
            tgt = player.active_pokemon if move[2] == 0 else player.bench[move[2] - 1]
            if tgt and any(not tgt.can_afford(a['cost'], game_state, player, a['name']) for a in tgt.attacks):
                return 0.76 if move[2] == 0 else 0.66
            return 0.42

        if atype in ('attach_tool', 'play_stadium', 'use_stadium_ability'):
            return 0.62

        return 0.45

    @staticmethod
    def _single_player_score(game_state: GameState, me: Player, opp: Player) -> float:
        """Pure per-player positional score so `eval(P1) = S(P1) - S(P2)` is strictly zero-sum!"""
        # 1. Prizes taken (dominant signal)
        prizes_taken = (6 - len(me.prize_cards)) / 6.0

        # 2. Board development & remaining HP health
        my_board = [p for p in ([me.active_pokemon] + me.bench) if p]
        board_val = 0.0
        for p in my_board:
            stage_w = 1.0 if p.stage == "Basic" else (1.5 if p.stage == "Stage 1" else 2.1)
            hp_ratio = max(0.0, (p.get_effective_max_hp() - p.damage_counters) / max(1, p.get_effective_max_hp()))
            board_val += stage_w * (0.45 + 0.55 * hp_ratio)
        board_norm = min(1.5, board_val / 6.0)

        # 3. Energy tempo across board
        my_energy = sum(p.get_total_energy_units(game_state, me) for p in my_board)
        energy_norm = min(1.5, my_energy / 6.0)

        # 4. Hand economy (extra value when Alakazam Powerful Hand is in play)
        has_alakazam = any(p.name == "Alakazam" for p in my_board)
        hand_norm = min(1.5, len(me.hand) / (6.0 if has_alakazam else 8.0))

        # 5. Active Attack KO Threat (symmetric: computed for BOTH players!)
        threat_norm = 0.0
        if me.active_pokemon and opp.active_pokemon and me.active_pokemon.attacks:
            opp_rem_hp = max(10, opp.active_pokemon.get_effective_max_hp() - opp.active_pokemon.damage_counters)
            best_dmg = max(
                (game_state.estimate_attack_damage(me.active_pokemon, opp.active_pokemon, atk, me, opp)
                 for atk in me.active_pokemon.attacks
                 if me.active_pokemon.can_afford(atk['cost'], game_state, me, atk['name'])),
                default=0
            )
            ko_mult = 1.0 + 0.25 * (opp.active_pokemon.prize_yield - 1) if best_dmg >= opp_rem_hp and best_dmg > 0 else 1.0
            threat_norm = min(1.4, (best_dmg / opp_rem_hp) * ko_mult)

        # 6. Special condition & imminent deck-out penalty on own side (symmetric!)
        cond_pen = -0.15 if (me.active_pokemon and me.active_pokemon.special_conditions) else 0.0
        deck_pen = -0.35 if len(me.deck) <= 2 else (-0.12 if len(me.deck) <= 5 else 0.0)

        return (
            prizes_taken * 1.40
            + board_norm * 0.28
            + threat_norm * 0.30
            + energy_norm * 0.16
            + hand_norm * 0.14
            + cond_pen
            + deck_pen
        )

    def _evaluate_state(self, game_state: GameState, perspective_player: Player) -> float:
        """Strictly symmetric zero-sum evaluation: eval(s, P1) + eval(s, P2) == 0.0000 always."""
        if game_state.game_over:
            if game_state.winner == perspective_player:
                return 1.0
            elif game_state.winner is not None:
                return -1.0
            return 0.0

        p_idx = game_state.players.index(perspective_player)
        my_player = game_state.players[p_idx]
        opp_player = game_state.players[1 - p_idx]

        s_me = self._single_player_score(game_state, my_player, opp_player)
        s_opp = self._single_player_score(game_state, opp_player, my_player)
        return math.tanh((s_me - s_opp) * 1.15)

    def _run_simulation_with_greedy_policy(
        self,
        game_state: GameState,
        perspective_player: Player,
        root_turn: Optional[int] = None,
        tree_depth: int = 0
    ) -> float:
        """
        Full turn-boundary rollout: plays out `rollout_turns` COMPLETE half-turns (never stopping mid-turn
        before the opponent responds!) and discounts strictly from `root_turn` (not leaf turn!) so
        winning this turn cleanly dominates passing or delaying!
        """
        sim_game = game_state.clone()
        base_turn = root_turn if root_turn is not None else sim_game.turn_number
        rollout_turns = max(2, min(6, self.simulation_depth // 2))
        target_turn = sim_game.turn_number + rollout_turns

        actions_total = 0
        max_total_actions = rollout_turns * 24
        while not sim_game.game_over and sim_game.turn_number < target_turn and actions_total < max_total_actions:
            legal_moves = sim_game.get_legal_moves()
            if not legal_moves:
                break
            best_move = self._rollout_ai.choose_action(sim_game, legal_moves)
            turn_ended = sim_game.handle_action(best_move, verbose=False)
            actions_total += 1
            if turn_ended and not sim_game.game_over:
                sim_game.switch_turns(verbose=False)

        turns_elapsed = max(0, sim_game.turn_number - base_turn)
        rollout_eval = self._evaluate_state(sim_game, perspective_player)
        # Zero-sum preserving turn discount + tiny action-efficiency tiebreaker (prefers crisp lethal over pointless extra actions)
        turn_discount = 0.88 ** turns_elapsed
        step_discount = 0.985 ** (tree_depth + actions_total)
        return max(-1.0, min(1.0, rollout_eval * turn_discount * step_discount))

    def analyze_moves(self, game_state: GameState, legal_moves: Optional[list] = None) -> List[Dict]:
        """
        Runs unified Single-Observer ISMCTS (SO-ISMCTS) across `iteration_limit` determinized
        iterations and returns ranked move statistics plus tree telemetry in `self.last_search_stats`.
        """
        legal_moves = legal_moves if legal_moves is not None else game_state.get_legal_moves()
        if not legal_moves:
            self.last_search_stats = {}
            return []

        root_player = game_state.get_active_player()
        root_player_idx = game_state.active_player_index
        root_turn = game_state.turn_number
        root = MCTSNode(game_state=None, parent=None, acting_player_idx=root_player_idx)

        # Precompute root semantic key -> exact legal_move mapping
        root_key_to_move: Dict[tuple, tuple] = {}
        root_priors: Dict[tuple, float] = {}
        for m in legal_moves:
            k = self._action_key(game_state, m)
            if k not in root_key_to_move:
                root_key_to_move[k] = m
                root_priors[k] = self._move_prior(game_state, m)

        max_depth_reached = 0
        total_nodes = 1

        for _ in range(self.iteration_limit):
            # 1. Sample a fresh consistent imperfect-information world (BOTH players' hidden zones randomized!)
            state = self._determinize_state(game_state, root_player)
            node = root
            depth = 0

            # 2. Selection & Expansion down the unified Information-Set tree
            while not state.game_over:
                avail_moves = state.get_legal_moves()
                if not avail_moves:
                    break

                key_to_move = {}
                avail_keys = []
                for m in avail_moves:
                    k = self._action_key(state, m)
                    if k not in key_to_move:
                        key_to_move[k] = m
                        avail_keys.append(k)

                untried_keys = [k for k in avail_keys if k not in node.children_by_key]

                if untried_keys:
                    # Expand highest-prior untried available action (never wastes early expansions on Pass!)
                    best_k = max(
                        untried_keys,
                        key=lambda k: root_priors[k] if (node is root and k in root_priors) else self._move_prior(state, key_to_move[k])
                    )
                    chosen_m = key_to_move[best_k]
                    prior_val = root_priors[best_k] if (node is root and best_k in root_priors) else self._move_prior(state, chosen_m)

                    turn_ended = state.handle_action(chosen_m, verbose=False)
                    if turn_ended and not state.game_over:
                        state.switch_turns(verbose=False)

                    child = MCTSNode(
                        game_state=None,
                        parent=node,
                        move=chosen_m if node is root else None,
                        action_key=best_k,
                        acting_player_idx=state.active_player_index,
                        prior=prior_val
                    )
                    child.availability_count = 1
                    node.children.append(child)
                    node.children_by_key[best_k] = child
                    total_nodes += 1
                    node = child
                    depth += 1
                    break

                # All available moves expanded -> availability-aware ISMCTS-UCB selection
                selected = node.select_child_ismcts(
                    avail_keys,
                    exploration_constant=min(self.exploration_constant, 0.70),
                    prior_weight=0.55
                )
                if selected is None:
                    break

                chosen_m = key_to_move[selected.action_key]
                turn_ended = state.handle_action(chosen_m, verbose=False)
                if turn_ended and not state.game_over:
                    state.switch_turns(verbose=False)
                node = selected
                depth += 1

            if depth > max_depth_reached:
                max_depth_reached = depth

            # 3. Turn-boundary rollout from leaf (discounted cleanly from root_turn!)
            score = self._run_simulation_with_greedy_policy(state, root_player, root_turn=root_turn, tree_depth=depth)

            # 4. Zero-sum backpropagation
            node.backpropagate(score, root_player_idx)

        # Aggregate root statistics
        total_root_visits = max(1, sum(c.visits for c in root.children))
        results = []
        for k, m in root_key_to_move.items():
            child = root.children_by_key.get(k)
            if child and child.visits > 0:
                v = child.visits
                avg_q = child.effective_q()
            else:
                v = 0
                sim = self._determinize_state(game_state, root_player)
                te = sim.handle_action(m, verbose=False)
                if te and not sim.game_over:
                    sim.switch_turns(verbose=False)
                avg_q = self._run_simulation_with_greedy_policy(sim, root_player, root_turn=root_turn, tree_depth=1)
            win_prob = max(0.0, min(1.0, (avg_q + 1.0) / 2.0))
            results.append({
                "action": m,
                "action_key": k,
                "visits": v,
                "visit_share": round((v / total_root_visits) * 100.0, 1),
                "prior": round(root_priors.get(k, 0.5), 3),
                "score": avg_q,
                "win_prob": win_prob
            })

        # Rank by Q-value for coach/display (preferring visited lines over unvisited noise)
        results.sort(key=lambda r: (1 if r["visits"] > 0 else 0, r["score"], r["visits"]), reverse=True)

        self.last_search_stats = {
            "total_iterations": self.iteration_limit,
            "tree_nodes": total_nodes,
            "max_tree_depth": max_depth_reached,
            "legal_moves_count": len(legal_moves),
            "top_candidates": results[:5]
        }
        return results

    def choose_action(self, game_state: GameState, legal_moves: list) -> tuple:
        if len(legal_moves) == 1:
            self.last_search_stats = {"total_iterations": 0, "tree_nodes": 1, "max_tree_depth": 0, "legal_moves_count": 1, "top_candidates": []}
            return legal_moves[0]

        ranked = self.analyze_moves(game_state, legal_moves)
        if not ranked:
            return random.choice(legal_moves)

        # Robust child selection: prioritize top Q among heavily-visited children (robust to multi-action dilution)
        max_visits = max(r["visits"] for r in ranked)
        if max_visits > 0:
            near_best = [r for r in ranked if r["visits"] >= max(1, int(max_visits * 0.65))]
            best = max(near_best, key=lambda r: (r["score"], r["visits"]))
        else:
            best = ranked[0]

        if self.verbose:
            total_v = sum(r["visits"] for r in ranked)
            print(f"    L [SO-ISMCTS] Visits: {best['visits']}/{total_v} | Depth: {self.last_search_stats.get('max_tree_depth', 0)} | Q: {best['score']:+.3f}")
        return best["action"]


# ============================================================================
# 6. Simulation & Logging Harness
# ============================================================================

def run_simulation(
    controller1_type,
    controller2_type,
    num_games: int,
    card_factory: CardFactory,
    deck1_names: list,
    deck2_names: list,
    c1_kwargs: dict = None,
    c2_kwargs: dict = None,
    verbose_moves: bool = False
):
    c1_kwargs = c1_kwargs or {}
    c2_kwargs = c2_kwargs or {}
    c1_name = controller1_type.__name__
    c2_name = controller2_type.__name__

    print(f"\n================================================================================")
    print(f"  RUNNING BATCH SIMULATION: {c1_name} vs {c2_name} ({num_games} Games)")
    print(f"================================================================================\n")

    wins = {c1_name: 0, c2_name: 0, "Draw": 0}
    win_reasons = {c1_name: {}, c2_name: {}, "Draw": {}}
    start_time = time.time()

    for i in range(num_games):
        c1 = controller1_type(**c1_kwargs)
        c2 = controller2_type(**c2_kwargs)

        p1 = Player("P1", deck1_names, card_factory, controller=c1)
        p2 = Player("P2", deck2_names, card_factory, controller=c2)

        if i % 2 == 0:
            game = GameState(p1, p2)
        else:
            game = GameState(p2, p1)

        print(f"\n--- Starting Game {i + 1}/{num_games} (P1: {type(game.players[0].controller).__name__}, P2: {type(game.players[1].controller).__name__}) ---")
        winner, reason = game.run_game(verbose=verbose_moves)

        reason_cat = "Other"
        if "all prize cards" in reason:
            reason_cat = "All Prizes Taken"
        elif "bench wipe" in reason or "no Pokémon left" in reason:
            reason_cat = "Bench Wipe"
        elif "deck out" in reason:
            reason_cat = "Deck Out"
        elif "turn limit" in reason or "timed out" in reason:
            reason_cat = "Turn Limit / Prize Advantage"

        if winner and winner.controller is c1:
            wins[c1_name] += 1
            win_reasons[c1_name][reason_cat] = win_reasons[c1_name].get(reason_cat, 0) + 1
            outcome_str = f"Winner: {c1_name} ({p1.name})"
        elif winner and winner.controller is c2:
            wins[c2_name] += 1
            win_reasons[c2_name][reason_cat] = win_reasons[c2_name].get(reason_cat, 0) + 1
            outcome_str = f"Winner: {c2_name} ({p2.name})"
        else:
            wins["Draw"] += 1
            win_reasons["Draw"][reason_cat] = win_reasons["Draw"].get(reason_cat, 0) + 1
            outcome_str = "Draw"

        print(f"Game {i + 1}/{num_games} Result: {outcome_str} | Reason: {reason}")

    elapsed = time.time() - start_time
    print(f"\n================================================================================")
    print(f"  SIMULATION SUMMARY ({num_games} Games in {elapsed:.2f}s, {elapsed/num_games:.2f}s/game)")
    print(f"================================================================================")

    for name in [c1_name, c2_name, "Draw"]:
        count = wins[name]
        pct = (count / num_games) * 100
        print(f"\n* {name}: {count} wins ({pct:.1f}%)")
        if count > 0:
            for reason_name, r_count in win_reasons[name].items():
                print(f"    - {reason_name}: {r_count} ({r_count/count * 100:.1f}%)")

    print(f"\n================================================================================\n")
    return wins, win_reasons


# Legacy pre-April-2026 rotation (G-mark) decks kept for backward compatibility & comparison
LEGACY_ARCHETYPES = {"Charizard ex", "Gardevoir ex", "Miraidon ex", "Gholdengo ex"}

STANDARD_ARCHETYPES = {
    # === DECEMBER 2026 STANDARD FORMAT META (H/I/J — LAIC São Paulo, Stuttgart, Las Vegas) ===
    "Dragapult ex": (
        ["Dreepy"] * 4 +
        ["Drakloak"] * 4 +
        ["Dragapult ex"] * 3 +
        ["Duskull"] * 2 +
        ["Dusclops"] * 1 +
        ["Dusknoir"] * 1 +
        ["Budew"] * 1 +
        ["Fezandipiti ex"] * 1 +
        ["Buddy-Buddy Poffin"] * 4 +
        ["Ultra Ball"] * 4 +
        ["Poké Pad"] * 3 +
        ["Rare Candy"] * 3 +
        ["Night Stretcher"] * 2 +
        ["Switch"] * 1 +
        ["Counter Gain"] * 2 +
        ["Air Balloon"] * 1 +
        ["Battle Cage"] * 2 +
        ["Lillie's Determination"] * 4 +
        ["Dawn"] * 2 +
        ["Hilda"] * 2 +
        ["Boss's Orders"] * 2 +
        ["Fire Energy"] * 4 +
        ["Psychic Energy"] * 4 +
        ["Prism Energy"] * 2 +
        ["Neo Upper Energy"] * 1
    ),
    "Dragapult / Blaziken ex": (
        ["Dreepy"] * 4 +
        ["Drakloak"] * 4 +
        ["Dragapult ex"] * 3 +
        ["Torchic"] * 3 +
        ["Combusken"] * 1 +
        ["Blaziken ex"] * 2 +
        ["Budew"] * 1 +
        ["Munkidori"] * 1 +
        ["Fezandipiti ex"] * 1 +
        ["Sparkling Crystal"] * 1 +
        ["Buddy-Buddy Poffin"] * 4 +
        ["Ultra Ball"] * 4 +
        ["Poké Pad"] * 2 +
        ["Rare Candy"] * 4 +
        ["Night Stretcher"] * 2 +
        ["Air Balloon"] * 1 +
        ["Battle Cage"] * 1 +
        ["Lillie's Determination"] * 4 +
        ["Dawn"] * 2 +
        ["Judge"] * 2 +
        ["Boss's Orders"] * 2 +
        ["Fire Energy"] * 5 +
        ["Psychic Energy"] * 4 +
        ["Darkness Energy"] * 2
    ),
    "N's Zoroark ex": (
        ["N's Zorua"] * 4 +
        ["N's Zoroark ex"] * 4 +
        ["N's Darumaka"] * 2 +
        ["N's Darmanitan"] * 2 +
        ["N's Reshiram"] * 1 +
        ["N's Zekrom"] * 1 +
        ["Pecharunt ex"] * 1 +
        ["Munkidori"] * 1 +
        ["Fezandipiti ex"] * 1 +
        ["Unfair Stamp"] * 1 +
        ["Buddy-Buddy Poffin"] * 4 +
        ["Ultra Ball"] * 4 +
        ["Poké Pad"] * 3 +
        ["N's PP Up"] * 4 +
        ["Night Stretcher"] * 3 +
        ["Sacred Ash"] * 1 +
        ["Air Balloon"] * 1 +
        ["Battle Cage"] * 2 +
        ["Lillie's Determination"] * 4 +
        ["Judge"] * 3 +
        ["Boss's Orders"] * 2 +
        ["Kieran"] * 1 +
        ["Darkness Energy"] * 8 +
        ["Prism Energy"] * 2
    ),
    "Teal Mask / Lillie's Clefairy": (
        ["Teal Mask Ogerpon ex"] * 4 +
        ["Lillie's Clefairy ex"] * 3 +
        ["Mega Kangaskhan ex"] * 2 +
        ["Meowth ex"] * 2 +
        ["Bouffalant"] * 2 +
        ["Latias ex"] * 2 +
        ["Wellspring Mask Ogerpon ex"] * 1 +
        ["Fezandipiti ex"] * 1 +
        ["Prime Catcher"] * 1 +
        ["Area Zero Underdepths"] * 4 +
        ["Crispin"] * 4 +
        ["Lillie's Determination"] * 3 +
        ["Cyrano"] * 2 +
        ["Boss's Orders"] * 2 +
        ["Lillie's Pearl"] * 2 +
        ["Wondrous Patch"] * 3 +
        ["Ultra Ball"] * 4 +
        ["Energy Switch"] * 2 +
        ["Night Stretcher"] * 2 +
        ["Energy Retrieval"] * 1 +
        ["Grass Energy"] * 5 +
        ["Psychic Energy"] * 4 +
        ["Water Energy"] * 2 +
        ["Prism Energy"] * 2
    ),
    "Mega Lopunny ex / Dusknoir": (
        ["Buneary"] * 4 +
        ["Mega Lopunny ex"] * 3 +
        ["Duskull"] * 3 +
        ["Dusclops"] * 2 +
        ["Dusknoir"] * 2 +
        ["Meowth ex"] * 2 +
        ["Latias ex"] * 2 +
        ["Fezandipiti ex"] * 1 +
        ["Prime Catcher"] * 1 +
        ["Buddy-Buddy Poffin"] * 4 +
        ["Ultra Ball"] * 4 +
        ["Poké Pad"] * 3 +
        ["Mega Signal"] * 2 +
        ["Rare Candy"] * 3 +
        ["Switch"] * 2 +
        ["Air Balloon"] * 2 +
        ["Night Stretcher"] * 2 +
        ["Battle Cage"] * 2 +
        ["Lillie's Determination"] * 4 +
        ["Judge"] * 2 +
        ["Boss's Orders"] * 2 +
        ["Mist Energy"] * 4 +
        ["Darkness Energy"] * 4
    ),
    "Slowking": (
        ["Slowpoke"] * 4 +
        ["Slowking"] * 4 +
        ["Kyurem"] * 2 +
        ["Conkeldurr"] * 2 +
        ["Regigigas"] * 1 +
        ["Latias ex"] * 2 +
        ["Meowth ex"] * 2 +
        ["Fezandipiti ex"] * 1 +
        ["Secret Box"] * 1 +
        ["Academy at Night"] * 4 +
        ["Buddy-Buddy Poffin"] * 4 +
        ["Ultra Ball"] * 4 +
        ["Poké Pad"] * 4 +
        ["Night Stretcher"] * 3 +
        ["Air Balloon"] * 1 +
        ["Lana's Aid"] * 2 +
        ["Ciphermaniac's Codebreaking"] * 4 +
        ["Lillie's Determination"] * 3 +
        ["Boss's Orders"] * 2 +
        ["Psychic Energy"] * 7 +
        ["Mist Energy"] * 3
    ),
    "Alakazam / Dudunsparce": (
        ["Abra"] * 4 +
        ["Kadabra"] * 3 +
        ["Alakazam"] * 4 +
        ["Dunsparce"] * 4 +
        ["Dudunsparce"] * 4 +
        ["Fezandipiti ex"] * 1 +
        ["Buddy-Buddy Poffin"] * 4 +
        ["Ultra Ball"] * 4 +
        ["Poké Pad"] * 4 +
        ["Rare Candy"] * 3 +
        ["Night Stretcher"] * 3 +
        ["Sacred Ash"] * 1 +
        ["Air Balloon"] * 2 +
        ["Battle Cage"] * 2 +
        ["Lillie's Determination"] * 4 +
        ["Dawn"] * 3 +
        ["Boss's Orders"] * 2 +
        ["Enriching Energy"] * 1 +
        ["Psychic Energy"] * 7
    ),
    "Teal Mask / Hydrapple ex": (
        ["Applin"] * 4 +
        ["Dipplin"] * 3 +
        ["Hydrapple ex"] * 3 +
        ["Teal Mask Ogerpon ex"] * 4 +
        ["Latias ex"] * 2 +
        ["Meowth ex"] * 1 +
        ["Fezandipiti ex"] * 1 +
        ["Psyduck"] * 1 +
        ["Prime Catcher"] * 1 +
        ["Bug Catching Set"] * 4 +
        ["Buddy-Buddy Poffin"] * 4 +
        ["Ultra Ball"] * 4 +
        ["Rare Candy"] * 2 +
        ["Night Stretcher"] * 2 +
        ["Air Balloon"] * 1 +
        ["Area Zero Underdepths"] * 2 +
        ["Lillie's Determination"] * 4 +
        ["Dawn"] * 2 +
        ["Boss's Orders"] * 2 +
        ["Grass Energy"] * 13
    ),
    "Mega Rayquaza ex": (
        ["Mega Rayquaza ex"] * 4 +
        ["Azurill"] * 3 +
        ["Teal Mask Ogerpon ex"] * 2 +
        ["Latias ex"] * 2 +
        ["Meowth ex"] * 2 +
        ["Bouffalant"] * 2 +
        ["Fezandipiti ex"] * 1 +
        ["Prime Catcher"] * 1 +
        ["Ultra Ball"] * 4 +
        ["Mega Signal"] * 3 +
        ["Energy Switch"] * 2 +
        ["Night Stretcher"] * 2 +
        ["Energy Retrieval"] * 2 +
        ["Air Balloon"] * 1 +
        ["Area Zero Underdepths"] * 3 +
        ["Crispin"] * 4 +
        ["Lillie's Determination"] * 3 +
        ["Carmine"] * 2 +
        ["Colress's Tenacity"] * 1 +
        ["Boss's Orders"] * 2 +
        ["Fire Energy"] * 5 +
        ["Lightning Energy"] * 5 +
        ["Grass Energy"] * 2 +
        ["Prism Energy"] * 2
    ),
    "Mega Excadrill ex / Metang": (
        ["Drilbur"] * 4 +
        ["Mega Excadrill ex"] * 3 +
        ["Beldum"] * 4 +
        ["Metang"] * 4 +
        ["Fezandipiti ex"] * 1 +
        ["Latias ex"] * 1 +
        ["Meowth ex"] * 1 +
        ["Precious Trolley"] * 1 +
        ["Buddy-Buddy Poffin"] * 4 +
        ["Ultra Ball"] * 4 +
        ["Poké Pad"] * 3 +
        ["Mega Signal"] * 2 +
        ["Night Stretcher"] * 2 +
        ["Air Balloon"] * 2 +
        ["Switch"] * 1 +
        ["Lillie's Determination"] * 4 +
        ["Judge"] * 3 +
        ["Boss's Orders"] * 2 +
        ["Metal Energy"] * 14
    ),
    "Crustle": (
        ["Dwebble"] * 4 +
        ["Crustle"] * 4 +
        ["Teal Mask Ogerpon ex"] * 2 +
        ["Munkidori"] * 2 +
        ["Psyduck"] * 1 +
        ["Fezandipiti ex"] * 1 +
        ["Hero's Cape"] * 1 +
        ["Bug Catching Set"] * 4 +
        ["Buddy-Buddy Poffin"] * 4 +
        ["Ultra Ball"] * 4 +
        ["Poké Pad"] * 3 +
        ["Night Stretcher"] * 2 +
        ["Switch"] * 2 +
        ["Air Balloon"] * 2 +
        ["Battle Cage"] * 2 +
        ["Lillie's Determination"] * 4 +
        ["Judge"] * 3 +
        ["Boss's Orders"] * 2 +
        ["Colress's Tenacity"] * 1 +
        ["Grass Energy"] * 7 +
        ["Darkness Energy"] * 2 +
        ["Prism Energy"] * 3
    ),
    "Dipplin / Thwackey (Festival Lead)": (
        ["Applin"] * 4 +
        ["Dipplin"] * 4 +
        ["Grookey"] * 4 +
        ["Thwackey"] * 4 +
        ["Munkidori"] * 2 +
        ["Psyduck"] * 1 +
        ["Budew"] * 1 +
        ["Neutralization Zone"] * 1 +
        ["Festival Grounds"] * 4 +
        ["Bug Catching Set"] * 4 +
        ["Buddy-Buddy Poffin"] * 4 +
        ["Poké Pad"] * 4 +
        ["Ultra Ball"] * 2 +
        ["Night Stretcher"] * 3 +
        ["Sacred Ash"] * 1 +
        ["Air Balloon"] * 2 +
        ["Lillie's Determination"] * 4 +
        ["Lana's Aid"] * 1 +
        ["Boss's Orders"] * 2 +
        ["Grass Energy"] * 6 +
        ["Darkness Energy"] * 2
    ),
    "Raging Bolt ex": (
        ["Raging Bolt ex"] * 4 +
        ["Teal Mask Ogerpon ex"] * 4 +
        ["Latias ex"] * 2 +
        ["Meowth ex"] * 2 +
        ["Fezandipiti ex"] * 1 +
        ["Prime Catcher"] * 1 +
        ["Ultra Ball"] * 4 +
        ["Energy Retrieval"] * 3 +
        ["Night Stretcher"] * 3 +
        ["Energy Switch"] * 2 +
        ["Pokégear 3.0"] * 2 +
        ["Switch"] * 2 +
        ["Area Zero Underdepths"] * 3 +
        ["Crispin"] * 4 +
        ["Lillie's Determination"] * 4 +
        ["Carmine"] * 2 +
        ["Judge"] * 2 +
        ["Boss's Orders"] * 2 +
        ["Grass Energy"] * 6 +
        ["Lightning Energy"] * 3 +
        ["Fighting Energy"] * 3 +
        ["Prism Energy"] * 1
    ),
    "Ceruledge ex": (
        ["Charcadet"] * 4 +
        ["Ceruledge ex"] * 4 +
        ["Meowth ex"] * 2 +
        ["Latias ex"] * 2 +
        ["Fezandipiti ex"] * 1 +
        ["Munkidori"] * 1 +
        ["Brilliant Blender"] * 1 +
        ["Buddy-Buddy Poffin"] * 4 +
        ["Ultra Ball"] * 4 +
        ["Poké Pad"] * 3 +
        ["Night Stretcher"] * 3 +
        ["Sacred Ash"] * 1 +
        ["Air Balloon"] * 2 +
        ["Carmine"] * 4 +
        ["Lillie's Determination"] * 3 +
        ["Judge"] * 2 +
        ["Boss's Orders"] * 2 +
        ["Fire Energy"] * 15 +
        ["Darkness Energy"] * 2
    ),
    "Terapagos ex": (
        ["Terapagos ex"] * 4 +
        ["Hoothoot"] * 4 +
        ["Noctowl"] * 4 +
        ["Bouffalant"] * 3 +
        ["Fan Rotom"] * 2 +
        ["Latias ex"] * 1 +
        ["Fezandipiti ex"] * 1 +
        ["Prime Catcher"] * 1 +
        ["Area Zero Underdepths"] * 4 +
        ["Buddy-Buddy Poffin"] * 4 +
        ["Ultra Ball"] * 4 +
        ["Poké Pad"] * 3 +
        ["Night Stretcher"] * 2 +
        ["Switch"] * 1 +
        ["Air Balloon"] * 2 +
        ["Lillie's Determination"] * 4 +
        ["Dawn"] * 2 +
        ["Judge"] * 2 +
        ["Boss's Orders"] * 2 +
        ["Prism Energy"] * 4 +
        ["Grass Energy"] * 2 +
        ["Water Energy"] * 2 +
        ["Lightning Energy"] * 2
    ),
    # === LEGACY PRE-ROTATION (G-MARK) ARCHETYPES (Kept for comparison & regression tests) ===
    "Gardevoir ex": (
        ["Ralts"] * 4 +
        ["Kirlia"] * 4 +
        ["Gardevoir ex"] * 3 +
        ["Drifloon"] * 2 +
        ["Scream Tail"] * 2 +
        ["Munkidori"] * 2 +
        ["Fezandipiti ex"] * 1 +
        ["Hero's Cape"] * 1 +
        ["Buddy-Buddy Poffin"] * 4 +
        ["Ultra Ball"] * 4 +
        ["Nest Ball"] * 2 +
        ["Rare Candy"] * 2 +
        ["Super Rod"] * 2 +
        ["Night Stretcher"] * 2 +
        ["Counter Catcher"] * 2 +
        ["Earthen Vessel"] * 2 +
        ["Bravery Charm"] * 2 +
        ["Professor's Research"] * 3 +
        ["Iono"] * 3 +
        ["Arven"] * 1 +
        ["Boss's Orders"] * 1 +
        ["Psychic Energy"] * 8 +
        ["Darkness Energy"] * 3
    ),
    "Charizard ex": (
        ["Charmander"] * 4 +
        ["Charmeleon"] * 2 +
        ["Charizard ex"] * 3 +
        ["Pidgey"] * 3 +
        ["Pidgeotto"] * 1 +
        ["Pidgeot ex"] * 2 +
        ["Duskull"] * 2 +
        ["Dusclops"] * 1 +
        ["Dusknoir"] * 1 +
        ["Fezandipiti ex"] * 1 +
        ["Unfair Stamp"] * 1 +
        ["Rare Candy"] * 4 +
        ["Buddy-Buddy Poffin"] * 4 +
        ["Ultra Ball"] * 4 +
        ["Nest Ball"] * 1 +
        ["Super Rod"] * 2 +
        ["Night Stretcher"] * 1 +
        ["Counter Catcher"] * 2 +
        ["Arven"] * 4 +
        ["Iono"] * 3 +
        ["Boss's Orders"] * 2 +
        ["Professor's Research"] * 2 +
        ["Artazon"] * 1 +
        ["Fire Energy"] * 9
    ),
    "Miraidon ex": (
        ["Miraidon ex"] * 3 +
        ["Iron Hands ex"] * 3 +
        ["Pikachu ex"] * 2 +
        ["Latias ex"] * 1 +
        ["Fezandipiti ex"] * 1 +
        ["Squawkabilly ex"] * 1 +
        ["Prime Catcher"] * 1 +
        ["Electric Generator"] * 4 +
        ["Nest Ball"] * 4 +
        ["Ultra Ball"] * 4 +
        ["Super Rod"] * 2 +
        ["Night Stretcher"] * 2 +
        ["Switch"] * 1 +
        ["Bravery Charm"] * 2 +
        ["Area Zero Underdepths"] * 2 +
        ["Arven"] * 3 +
        ["Professor's Research"] * 4 +
        ["Iono"] * 2 +
        ["Boss's Orders"] * 2 +
        ["Lightning Energy"] * 14 +
        ["Double Turbo Energy"] * 2
    ),
    "Gholdengo ex": (
        ["Gimmighoul"] * 4 +
        ["Gholdengo ex"] * 4 +
        ["Fezandipiti ex"] * 1 +
        ["Munkidori"] * 1 +
        ["Latias ex"] * 1 +
        ["Prime Catcher"] * 1 +
        ["Buddy-Buddy Poffin"] * 4 +
        ["Ultra Ball"] * 4 +
        ["Nest Ball"] * 3 +
        ["Earthen Vessel"] * 4 +
        ["Night Stretcher"] * 3 +
        ["Super Rod"] * 3 +
        ["Switch"] * 1 +
        ["Arven"] * 3 +
        ["Professor's Research"] * 4 +
        ["Iono"] * 2 +
        ["Boss's Orders"] * 2 +
        ["Metal Energy"] * 13 +
        ["Darkness Energy"] * 2
    ),
}


class TournamentMatrixRunner:
    """
    Automated Round-Robin Tournament Simulator across N Standard Format Archetypes.
    Uses equal-strength controllers on both sides (alternating first/second player) for unbiased win-rate math.
    """
    def __init__(
        self,
        archetypes: dict = None,
        card_factory: CardFactory = None,
        games_per_matchup: int = 4,
        controller1_type=MCTSController,
        controller2_type=None,
        c1_kwargs: dict = None,
        c2_kwargs: dict = None
    ):
        self.factory = card_factory or CardFactory('cards.json')
        self.archetypes = archetypes or STANDARD_ARCHETYPES
        self.games_per_matchup = games_per_matchup
        self.c1_type = controller1_type
        self.c2_type = controller2_type or controller1_type
        self.c1_kwargs = c1_kwargs if c1_kwargs is not None else {"iteration_limit": 80, "simulation_depth": 8}
        self.c2_kwargs = c2_kwargs if c2_kwargs is not None else (dict(self.c1_kwargs) if self.c2_type is self.c1_type else {})

    def run_round_robin(self, verbose: bool = False) -> dict:
        names = list(self.archetypes.keys())
        n = len(names)
        results_matrix = {d1: {d2: {"wins": 0, "losses": 0, "draws": 0, "total": 0} for d2 in names} for d1 in names}
        overall_stats = {d: {"wins": 0, "losses": 0, "draws": 0, "total": 0, "prizes_taken": 0, "prizes_lost": 0} for d in names}

        print(f"\n{'='*85}")
        print(f"  STANDARD FORMAT TOURNAMENT MATRIX: {n} Archetypes ({self.games_per_matchup} Games/Matchup)")
        print(f"{'='*85}\n")

        start_time = time.time()
        total_matches = (n * (n - 1)) // 2
        match_idx = 0

        for i in range(n):
            for j in range(i + 1, n):
                d1_name, d2_name = names[i], names[j]
                match_idx += 1
                print(f"[{match_idx}/{total_matches}] Simulating: {d1_name} vs {d2_name}...")

                d1_list = self.archetypes[d1_name]
                d2_list = self.archetypes[d2_name]

                for g in range(self.games_per_matchup):
                    c1 = self.c1_type(**self.c1_kwargs)
                    c2 = self.c2_type(**self.c2_kwargs)

                    p1 = Player(d1_name, d1_list, self.factory, controller=c1)
                    p2 = Player(d2_name, d2_list, self.factory, controller=c2)
                    game = GameState(p1, p2) if (g % 2 == 0) else GameState(p2, p1)
                    winner, reason = game.run_game(verbose=verbose)

                    p1_prizes = 6 - len(p1.prize_cards)
                    p2_prizes = 6 - len(p2.prize_cards)
                    overall_stats[d1_name]["prizes_taken"] += p1_prizes
                    overall_stats[d1_name]["prizes_lost"] += p2_prizes
                    overall_stats[d2_name]["prizes_taken"] += p2_prizes
                    overall_stats[d2_name]["prizes_lost"] += p1_prizes

                    if winner is p1:
                        results_matrix[d1_name][d2_name]["wins"] += 1
                        results_matrix[d2_name][d1_name]["losses"] += 1
                        overall_stats[d1_name]["wins"] += 1
                        overall_stats[d2_name]["losses"] += 1
                    elif winner is p2:
                        results_matrix[d1_name][d2_name]["losses"] += 1
                        results_matrix[d2_name][d1_name]["wins"] += 1
                        overall_stats[d1_name]["losses"] += 1
                        overall_stats[d2_name]["wins"] += 1
                    else:
                        results_matrix[d1_name][d2_name]["draws"] += 1
                        results_matrix[d2_name][d1_name]["draws"] += 1
                        overall_stats[d1_name]["draws"] += 1
                        overall_stats[d2_name]["draws"] += 1

                    results_matrix[d1_name][d2_name]["total"] += 1
                    results_matrix[d2_name][d1_name]["total"] += 1
                    overall_stats[d1_name]["total"] += 1
                    overall_stats[d2_name]["total"] += 1

        elapsed = time.time() - start_time
        print(f"\n{'='*85}")
        print(f"  TOURNAMENT MATRIX RESULTS ({total_matches * self.games_per_matchup} Total Games in {elapsed:.2f}s)")
        print(f"{'='*85}\n")

        ranked_decks = sorted(
            names,
            key=lambda d: (overall_stats[d]["wins"] / max(1, overall_stats[d]["total"]), overall_stats[d]["prizes_taken"] - overall_stats[d]["prizes_lost"]),
            reverse=True
        )

        print(f"{'Rank':<5} | {'Archetype':<28} | {'Tier':<6} | {'Record (W-L-D)':<16} | {'Win Rate':<10} | {'Prize Diff'}")
        print(f"{'-'*5}-+-{'-'*28}-+-{'-'*6}-+-{'-'*16}-+-{'-'*10}-+-{'-'*10}")

        for rank, d in enumerate(ranked_decks, 1):
            s = overall_stats[d]
            total = max(1, s["total"])
            wr = (s["wins"] / total) * 100
            diff = s["prizes_taken"] - s["prizes_lost"]
            tier = "Tier S" if wr >= 60.0 else ("Tier 1" if wr >= 50.0 else "Tier 2")
            record_str = f"{s['wins']}-{s['losses']}-{s['draws']}"
            print(f"{rank:<5} | {d:<28} | {tier:<6} | {record_str:<16} | {wr:>6.1f}%    | {diff:+d}")

        print(f"\n{'='*85}\n")
        return {
            "ranked_decks": ranked_decks,
            "overall_stats": overall_stats,
            "results_matrix": results_matrix,
            "elapsed_seconds": elapsed
        }


# ============================================================================
# 7. Main Execution Block
# ============================================================================

if __name__ == '__main__':
    factory = CardFactory('cards.json')
    runner = TournamentMatrixRunner(
        card_factory=factory,
        games_per_matchup=2,
        c1_kwargs={"iteration_limit": 100, "simulation_depth": 8}
    )
    runner.run_round_robin(verbose=False)