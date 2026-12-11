"""
Pokémon TCG Interactive AI Coach & Real-Time Blunder Analysis Engine
Features:
1. Real-Time Move Recommendations (Ranks Top 3 Actions by ISMCTS win expectancy).
2. Blunder & Inaccuracy Detection (Flags drops in win probability > 0.15 with explanations).
3. Plain-English Tactical Explanations (Thinning deck, energy milestones, prize mapping).
4. Live PTCGL Board State Ingestion Adapter.
"""

from typing import List, Dict, Tuple, Optional, Any

# Import live game engine
game_engine = __import__("Game Engine")
CardFactory = game_engine.CardFactory
Player = game_engine.Player
GameState = game_engine.GameState
PokemonCard = game_engine.PokemonCard
EnergyCard = game_engine.EnergyCard
TrainerCard = game_engine.TrainerCard
MCTSController = game_engine.MCTSController


class AICoach:
    """
    Real-time interactive coaching advisor and blunder analysis engine.
    Uses genuine Multi-Determinization ISMCTS lookahead to rank legal moves,
    compute exact dynamic KO damage, and grade player moves for blunders.
    """
    def __init__(
        self,
        card_factory: Optional[CardFactory] = None,
        coach_iterations: int = 120,
        coach_depth: int = 10
    ):
        self.factory = card_factory or CardFactory('cards.json')
        self.mcts = MCTSController(
            iteration_limit=coach_iterations,
            simulation_depth=coach_depth,
            determinizations=4,
            verbose=False
        )

    def get_action_description(self, game_state: GameState, action: Tuple) -> str:
        """Converts an action tuple into human-readable tactical text with real dynamic damage math."""
        action_type = action[0]
        player = game_state.get_active_player()
        opp = game_state.players[1 - game_state.active_player_index]

        if action_type == 'play_pokemon':
            card = player.hand[action[1]]
            if card.name == "Meowth ex":
                extra = " (Triggers Last-Ditch Catch Supporter search!)"
            elif card.name == "Mega Rayquaza ex":
                extra = " (Triggers Ruler's Roar top-4 Energy acceleration!)"
            else:
                extra = " (Expands board presence & prepares evolution)."
            return f"Play {card.name} to Bench{extra}"
        elif action_type == 'evolve':
            card = player.hand[action[1]]
            target = player.active_pokemon if action[2] == 0 else player.bench[action[2] - 1]
            return f"Evolve {target.name} into {card.name} (HP -> {card.max_hp}, unlocks attacks/abilities)."
        elif action_type == 'use_pokemon_ability':
            ability_name = action[2]
            src = player.active_pokemon if action[1] == 0 else player.bench[action[1] - 1]
            if ability_name == "Psychic Embrace" and len(action) > 3:
                tgt = player.active_pokemon if action[3] == 0 else player.bench[action[3] - 1]
                return f"Activate {src.name}'s Psychic Embrace -> attach Psychic Energy to {tgt.name} (+20 dmg)."
            if ability_name == "Cursed Blast" and len(action) > 3:
                ot = action[3]
                tgt_o = opp.active_pokemon if ot == 0 else (opp.bench[ot - 1] if (ot - 1) < len(opp.bench) else None)
                blast_d = 130 if src.name == "Dusknoir" else 50
                tgt_str = f" -> {blast_d} dmg on {tgt_o.name}" if tgt_o else ""
                return f"Activate {src.name}'s Cursed Blast{tgt_str} (Self-KO: opp takes 1 Prize)."
            return f"Activate {src.name}'s Ability '{ability_name}' (Free resource / tempo advantage)."
        elif action_type == 'play_item':
            card = player.hand[action[1]]
            ace_str = " [ACE SPEC]" if card.is_ace_spec else ""
            item_hints = {
                "Buddy-Buddy Poffin": "Thins up to 2 <=70 HP Basics from deck onto bench.",
                "Ultra Ball": "Searches key evolution or Rule Box attacker from deck.",
                "Prime Catcher": "Gusts high-value opponent bench target & switches Active.",
                "Unfair Stamp": "Disrupts opponent down to 2 cards while drawing 5.",
                "Rare Candy": "Skips Stage 1 to accelerate Stage 2 evolution.",
                "Earthen Vessel": "Finds 2 Basic Energies & fuels discard synergies.",
                "Night Stretcher": "Recovers key Pokémon or Basic Energy from discard.",
                "Wondrous Patch": "Accelerates Psychic Energy from discard to Benched Psychic Pokémon.",
                "Counter Catcher": "Gusts high-value target while trailing in Prizes.",
                "Poké Pad": "Searches any non-Rule Box Pokémon from deck to hand.",
                "Mega Signal": "Searches any Mega Evolution Pokémon ex from deck to hand.",
                "N's PP Up": "Accelerates Basic Energy from discard to a Benched N's Pokémon.",
                "Brilliant Blender": "Discards up to 5 cards from deck to fuel Energy/discard synergies.",
                "Pokégear 3.0": "Looks at top 7 cards to find a Supporter."
            }
            hint = item_hints.get(card.name, "Generates item tempo advantage.")
            if card.name == "Switch" and len(action) >= 3 and action[2] < len(player.bench):
                return f"Play Item: Switch -> promote {player.bench[action[2]].name} (Bench #{action[2] + 1})"
            if card.name == "Counter Catcher" and len(action) >= 3 and action[2] < len(opp.bench):
                return f"Play Item: Counter Catcher -> gust {opp.bench[action[2]].name} (Opp Bench #{action[2] + 1})"
            if card.name == "Prime Catcher" and len(action) >= 4 and action[2] < len(opp.bench) and action[3] < len(player.bench):
                return f"Play Item [ACE SPEC]: Prime Catcher -> gust {opp.bench[action[2]].name} & promote {player.bench[action[3]].name}"
            return f"Play Item{ace_str}: {card.name} ({hint})"
        elif action_type == 'attach_tool':
            card = player.hand[action[1]]
            tgt = player.active_pokemon if action[2] == 0 else player.bench[action[2] - 1]
            return f"Attach Tool {card.name} to {tgt.name}"
        elif action_type == 'play_stadium':
            card = player.hand[action[1]]
            return f"Play Stadium: {card.name}"
        elif action_type == 'use_stadium_ability':
            stadium_name = game_state.active_stadium.name if game_state.active_stadium else "Stadium"
            return f"Use Stadium Ability: {stadium_name}"
        elif action_type == 'attach_energy':
            card = player.hand[action[1]]
            tgt = player.active_pokemon if action[2] == 0 else player.bench[action[2] - 1]
            loc = "Active" if action[2] == 0 else f"Bench #{action[2]}"
            return f"Attach {card.name} to {tgt.name} ({loc})"
        elif action_type == 'play_supporter':
            card = player.hand[action[1]]
            supp_hints = {
                "Professor's Research": "Discards hand and draws 7 fresh cards.",
                "Lillie's Determination": f"Shuffles hand and draws {8 if len(player.prize_cards) == 6 else 6} cards.",
                "Iono": f"Disrupts opponent to {len(opp.prize_cards)} and draws {len(player.prize_cards)}.",
                "Boss's Orders": "Gusts opponent's vulnerable bench target into Active.",
                "Crispin": "Accelerates 1 Basic Energy onto board & 1 of another type to hand.",
                "Arven": "Searches 1 Item and 1 Tool card from deck.",
                "Ciphermaniac's Codebreaking": "Stacks 2 key cards on top of deck.",
                "Dawn": "Searches 1 Basic, 1 Stage 1, and 1 Stage 2 Pokémon from deck.",
                "Hilda": "Searches 1 Evolution Pokémon and 1 Energy card from deck.",
                "Judge": "Both players shuffle hands and draw 4 cards.",
                "Carmine": "Discards hand and draws 5 cards (playable going 1st!).",
                "Kieran": "Boosts attacks by +30 vs Pokémon ex or switches Active."
            }
            hint = supp_hints.get(card.name, "Supporter utility.")
            if card.name == "Boss's Orders" and len(action) >= 3 and action[2] < len(opp.bench):
                return f"Play Supporter: Boss's Orders -> gust {opp.bench[action[2]].name} (Opp Bench #{action[2] + 1})"
            return f"Play Supporter: {card.name} ({hint})"
        elif action_type == 'attack':
            atk = player.active_pokemon.attacks[action[1]]
            opp_active = opp.active_pokemon
            dmg = game_state.estimate_attack_damage(player.active_pokemon, opp_active, atk, player, opp) if opp_active else atk.get('damage', 0)
            opp_hp = (opp_active.get_effective_max_hp() - opp_active.damage_counters) if opp_active else 0
            bench_str = f" + {atk['bench_damage']} bench" if atk.get('bench_damage', 0) > 0 else ""
            if opp_active and dmg >= opp_hp and dmg > 0:
                ko_str = f" -> KNOCK OUT ({opp_active.prize_yield + atk.get('extra_prizes', 0)} Prize(s))!"
            elif opp_active and dmg == 0 and atk.get('damage', 0) > 0:
                ko_str = " (BLOCKED by opponent defense/wall!)"
            else:
                ko_str = ""
            return f"Attack with '{atk['name']}' ({dmg} Damage{bench_str}{ko_str})"
        elif action_type == 'retreat':
            tgt = player.bench[action[1]]
            return f"Retreat {player.active_pokemon.name} -> promote {tgt.name} (Bench #{action[1] + 1})"
        elif action_type == 'pass':
            return "Pass the turn (Ends your turn)."
        return str(action)

    def evaluate_turn(
        self,
        game_state: GameState,
        top_n: int = 3
    ) -> Dict:
        """
        Evaluates the current board using multi-determinization ISMCTS lookahead
        and returns top recommended moves with win probabilities & tactical reasoning.
        """
        legal_moves = game_state.get_legal_moves()
        if not legal_moves:
            return {
                "recommended_moves": [],
                "all_move_evals": [],
                "current_eval": 0.0,
                "win_probability": 50.0,
                "tactical_advice": "No legal moves available."
            }

        active_player = game_state.get_active_player()
        base_eval = self.mcts._evaluate_state(game_state, active_player)

        # Run genuine ISMCTS multi-step lookahead across legal actions
        mcts_ranked = self.mcts.analyze_moves(game_state, legal_moves)

        action_scores = []
        for entry in mcts_ranked:
            move = entry["action"]
            action_scores.append({
                "action": move,
                "score": round(entry["score"], 4),
                "win_prob": round(entry["win_prob"] * 100.0, 1),
                "visits": entry["visits"],
                "description": self.get_action_description(game_state, move)
            })

        top_recommendations = action_scores[:top_n]
        best_move = top_recommendations[0]

        if best_move["action"][0] == 'attack':
            advice = f"Strike now: {best_move['description']} (ISMCTS Win Prob: {best_move['win_prob']}%)."
        elif best_move["action"][0] in ('play_pokemon', 'evolve'):
            advice = f"Prioritize board development first: {best_move['description']}."
        elif best_move["action"][0] in ('play_item', 'use_pokemon_ability', 'use_stadium_ability'):
            advice = f"Sequence search/ability advantage before committing: {best_move['description']}."
        elif best_move["action"][0] == 'attach_energy':
            advice = f"Build attack thresholds: {best_move['description']}."
        elif best_move["action"][0] == 'retreat':
            advice = f"Reposition your Active: {best_move['description']}."
        else:
            advice = f"Optimal line: {best_move['description']}."

        return {
            "current_eval": round(base_eval, 4),
            "win_probability": round(((base_eval + 1.0) / 2.0) * 100.0, 1),
            "recommended_moves": top_recommendations,
            "all_move_evals": action_scores,
            "tactical_advice": advice
        }

    def analyze_player_move(
        self,
        game_state: GameState,
        chosen_move: Tuple,
        blunder_threshold: float = 0.15
    ) -> Dict:
        """
        Checks if the player's chosen move was a Best Move, Good Move, Inaccuracy, or Blunder.
        """
        evaluation = self.evaluate_turn(game_state)
        top_recs = evaluation["recommended_moves"]
        if not top_recs:
            return {"grade": "Normal", "explanation": "No alternatives."}

        best_score = top_recs[0]["score"]
        chosen_score = None

        for item in evaluation["all_move_evals"]:
            if item["action"] == chosen_move:
                chosen_score = item["score"]
                break

        if chosen_score is None:
            chosen_score = evaluation["current_eval"]

        delta = max(0.0, best_score - chosen_score)

        # Passing the turn when a positive-damage or KO attack is immediately available is always a tactical error
        if chosen_move == ('pass',):
            has_ko_attack = any(
                item["action"][0] == 'attack' and "KNOCK OUT" in item["description"]
                for item in evaluation["all_move_evals"]
            )
            has_any_attack = any(item["action"][0] == 'attack' for item in evaluation["all_move_evals"])
            if has_ko_attack:
                delta = max(delta, blunder_threshold + 0.05)
            elif has_any_attack:
                delta = max(delta, 0.10)

        if delta <= 0.03:
            grade = "Best Move"
            comment = "Excellent play! This line maximizes your ISMCTS expected win probability."
        elif delta <= 0.08:
            grade = "Good Move"
            comment = "Solid play, closely aligned with top tournament sequencing."
        elif delta <= blunder_threshold:
            grade = "Inaccuracy"
            comment = f"Suboptimal sequencing. Stronger alternative: {top_recs[0]['description']} (+{delta*50:.1f}% win prob)."
        else:
            grade = "Blunder"
            comment = f"Critical Blunder! Missed {top_recs[0]['description']}. This gave up {delta*50:.1f}% win probability."

        return {
            "grade": grade,
            "delta": round(delta, 4),
            "chosen_score": round(chosen_score, 4),
            "best_score": round(best_score, 4),
            "best_action": top_recs[0]["action"],
            "best_action_desc": top_recs[0]["description"],
            "comment": comment
        }

    def ingest_live_board_state(
        self,
        p1_active_name: str,
        p1_active_hp: int,
        p1_active_energy: List[str],
        p1_bench_names: List[str],
        p1_hand_names: List[str],
        p1_prizes_remaining: int,
        p2_active_name: str,
        p2_active_hp: int,
        p2_bench_names: List[str],
        p2_prizes_remaining: int,
        stadium_name: Optional[str] = None,
        p1_active_tool: Optional[str] = None,
        p2_active_tool: Optional[str] = None,
        p2_active_energy: Optional[List[str]] = None,
        p1_discard_names: Optional[List[str]] = None,
        p1_ko_last_turn: bool = False,
        p1_deck_names: Optional[List[str]] = None,
        p2_deck_names: Optional[List[str]] = None
    ) -> GameState:
        """
        Ingestion Adapter: Converts live PTCGL / manual board state into an active GameState for ISMCTS coaching.
        """
        # Use realistic remaining deck filler rather than 60 Pikachus
        default_p1_deck = p1_deck_names or (
            ["Ultra Ball"] * 4 + ["Nest Ball"] * 4 + ["Professor's Research"] * 4 +
            ["Iono"] * 3 + ["Boss's Orders"] * 2 + ["Night Stretcher"] * 2 +
            ["Psychic Energy"] * 5 + ["Fire Energy"] * 5 + ["Grass Energy"] * 5 +
            ["Darkness Energy"] * 3 + ["Metal Energy"] * 3
        )
        default_p2_deck = p2_deck_names or (
            ["Ultra Ball"] * 4 + ["Nest Ball"] * 4 + ["Professor's Research"] * 4 +
            ["Iono"] * 3 + ["Boss's Orders"] * 2 + ["Fire Energy"] * 8 + ["Psychic Energy"] * 5
        )

        p1 = Player("You (Live)", default_p1_deck, self.factory)
        p2 = Player("Opponent (Live)", default_p2_deck, self.factory)
        game = GameState(p1, p2)

        # Build P1 Active
        p1_active = self.factory.create_card(p1_active_name)
        if p1_active_tool and p1_active_tool in self.factory.cards_by_name:
            p1_active.attached_tool = self.factory.create_card(p1_active_tool)
        p1_active.damage_counters = max(0, p1_active.get_effective_max_hp() - p1_active_hp)
        p1_active.attached_energy = [self.factory.create_card(e) for e in p1_active_energy if e in self.factory.cards_by_name]
        p1_active.turn_played = 0
        p1.active_pokemon = p1_active

        # Build P1 Bench, Hand, Discard & Prizes
        p1.bench = []
        for name in p1_bench_names:
            if name in self.factory.cards_by_name:
                b = self.factory.create_card(name)
                b.turn_played = 0
                p1.bench.append(b)
        p1.hand = [self.factory.create_card(name) for name in p1_hand_names if name in self.factory.cards_by_name]
        if p1_discard_names:
            p1.discard_pile = [self.factory.create_card(name) for name in p1_discard_names if name in self.factory.cards_by_name]
        p1.prize_cards = [self.factory.create_card("Psychic Energy") for _ in range(max(1, p1_prizes_remaining))]
        p1.pokemon_ko_last_turn = p1_ko_last_turn

        # Build P2 Active & Bench
        p2_active = self.factory.create_card(p2_active_name)
        if p2_active_tool and p2_active_tool in self.factory.cards_by_name:
            p2_active.attached_tool = self.factory.create_card(p2_active_tool)
        p2_active.damage_counters = max(0, p2_active.get_effective_max_hp() - p2_active_hp)
        if p2_active_energy:
            p2_active.attached_energy = [self.factory.create_card(e) for e in p2_active_energy if e in self.factory.cards_by_name]
        p2_active.turn_played = 0
        p2.active_pokemon = p2_active
        p2.bench = [self.factory.create_card(name) for name in p2_bench_names if name in self.factory.cards_by_name]
        p2.prize_cards = [self.factory.create_card("Fire Energy") for _ in range(max(1, p2_prizes_remaining))]
        p2.hand = p2.draw_cards(4)

        if stadium_name and stadium_name in self.factory.cards_by_name:
            game.active_stadium = self.factory.create_card(stadium_name)

        return game
