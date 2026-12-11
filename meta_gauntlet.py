"""
Pokémon TCG Meta Gauntlet & Tournament Testing Engine (Standard Format)
Evaluates any custom or synthesized decklist against all premier Standard Format meta decks.
Fixes & Upgrades:
1. Fair Equal-AI Evaluation (both sides pilot at the exact same AI tier, alternating going 1st/2nd).
2. True Mulligan Rate tracking via GameState.mulligans (no longer falsely stuck at 100%).
3. Supports Casual, Competitor, and Championship Master AI tiers.
4. Prize trade velocity, turn-to-win telemetry, and Meta Viability Tier classification.
"""

import time
from typing import List, Dict, Optional

game_engine = __import__("Game Engine")
CardFactory = game_engine.CardFactory
Player = game_engine.Player
GameState = game_engine.GameState
TurnBasedGreedyAI = game_engine.TurnBasedGreedyAI
MCTSController = game_engine.MCTSController
STANDARD_ARCHETYPES = game_engine.STANDARD_ARCHETYPES
LEGACY_ARCHETYPES = getattr(game_engine, "LEGACY_ARCHETYPES", set())

from deck_builder import DeckValidator, DeckBuilder
from ai_opponents import AIOpponentFactory


class MetaGauntlet:
    """
    Automated Testing Suite: Pits a candidate deck against the full Standard Format Meta Gauntlet.
    """
    def __init__(
        self,
        card_factory: Optional[CardFactory] = None,
        archetypes: Optional[Dict[str, List[str]]] = None
    ):
        self.factory = card_factory or CardFactory('cards.json')
        self.archetypes = archetypes or STANDARD_ARCHETYPES

    def _build_controller(self, ai_tier: str, mcts_iterations: int, mcts_depth: int):
        tier_low = (ai_tier or "Casual").lower()
        if "casual" in tier_low or "greedy" in tier_low or mcts_iterations <= 0:
            return AIOpponentFactory.create_opponent("Casual")
        elif "master" in tier_low or "championship" in tier_low:
            return AIOpponentFactory.create_opponent(
                "Championship Master",
                iteration_limit=max(mcts_iterations, 100),
                simulation_depth=max(mcts_depth, 8),
                determinizations=4
            )
        else:
            return AIOpponentFactory.create_opponent(
                "Competitor",
                iteration_limit=mcts_iterations,
                simulation_depth=mcts_depth,
                determinizations=2
            )

    def run_gauntlet(
        self,
        custom_deck: List[str],
        custom_deck_name: str = "Candidate Deck",
        games_per_matchup: int = 4,
        mcts_iterations: int = 40,
        mcts_depth: int = 6,
        ai_tier: str = "Competitor",
        opponent_subset: Optional[List[str]] = None,
        include_legacy: bool = False,
        verbose: bool = False
    ) -> Dict:
        """
        Runs a fair, equal-AI gauntlet across Standard Format archetypes.
        Both candidate and opponent decks use equal-strength AI controllers and alternate P1/P2.
        """
        is_valid, errors = DeckValidator.validate_deck(custom_deck, self.factory)
        if not is_valid:
            raise ValueError(f"Cannot run Gauntlet on invalid deck: {errors}")

        matchup_results = {}
        total_wins = 0
        total_losses = 0
        total_draws = 0
        total_prizes_taken = 0
        total_prizes_lost = 0
        total_turns_in_wins = []
        total_turns_in_losses = []
        mulligan_games = 0
        total_games_played = 0

        if opponent_subset is not None:
            target_names = [n for n in opponent_subset if n in self.archetypes]
        else:
            target_names = [
                n for n in self.archetypes.keys()
                if include_legacy or n not in LEGACY_ARCHETYPES
            ]
        start_time = time.time()

        for meta_name in target_names:
            meta_deck = self.archetypes[meta_name]
            m_wins = 0
            m_losses = 0
            m_draws = 0
            m_prizes_taken = 0
            m_prizes_lost = 0

            for g in range(games_per_matchup):
                total_games_played += 1
                c1 = self._build_controller(ai_tier, mcts_iterations, mcts_depth)
                c2 = self._build_controller(ai_tier, mcts_iterations, mcts_depth)

                p1 = Player(custom_deck_name, custom_deck, self.factory, controller=c1)
                p2 = Player(meta_name, meta_deck, self.factory, controller=c2)

                if g % 2 == 0:
                    game = GameState(p1, p2)
                    cand_idx = 0
                else:
                    game = GameState(p2, p1)
                    cand_idx = 1

                winner, _ = game.run_game(verbose=verbose, max_turns=70)

                # Authentic post-setup mulligan telemetry
                if game.mulligans[cand_idx] > 0:
                    mulligan_games += 1

                p1_prizes = 6 - len(p1.prize_cards)
                p2_prizes = 6 - len(p2.prize_cards)
                m_prizes_taken += p1_prizes
                m_prizes_lost += p2_prizes
                total_prizes_taken += p1_prizes
                total_prizes_lost += p2_prizes

                if winner is p1:
                    m_wins += 1
                    total_wins += 1
                    total_turns_in_wins.append(game.turn_number)
                elif winner is p2:
                    m_losses += 1
                    total_losses += 1
                    total_turns_in_losses.append(game.turn_number)
                else:
                    m_draws += 1
                    total_draws += 1

            m_total = max(1, games_per_matchup)
            m_wr = ((m_wins + 0.5 * m_draws) / m_total) * 100.0
            diff = m_prizes_taken - m_prizes_lost

            if m_wr >= 55.0:
                classification = "Favorable"
            elif m_wr >= 45.0:
                classification = "Even"
            else:
                classification = "Unfavorable"

            matchup_results[meta_name] = {
                "record": f"{m_wins}-{m_losses}-{m_draws}",
                "win_rate": round(m_wr, 1),
                "classification": classification,
                "prizes_taken": m_prizes_taken,
                "prizes_lost": m_prizes_lost,
                "prize_diff": diff
            }

        elapsed = time.time() - start_time
        denom = max(1, total_games_played)
        overall_wr = ((total_wins + 0.5 * total_draws) / denom) * 100.0
        net_prize_diff = total_prizes_taken - total_prizes_lost
        mulligan_rate = (mulligan_games / denom) * 100.0
        avg_turn_win = (sum(total_turns_in_wins) / len(total_turns_in_wins)) if total_turns_in_wins else 0.0
        avg_turn_loss = (sum(total_turns_in_losses) / len(total_turns_in_losses)) if total_turns_in_losses else 0.0

        if overall_wr >= 62.0:
            meta_tier = "Tier S (Dominant Meta Choice)"
        elif overall_wr >= 50.0:
            meta_tier = "Tier 1 (Competitive Tournament Pick)"
        elif overall_wr >= 38.0:
            meta_tier = "Tier 2 (Viable Rogue / Pocket Pick)"
        else:
            meta_tier = "Tier 3 / Casual (Needs Refinement)"

        return {
            "custom_deck_name": custom_deck_name,
            "ai_tier": ai_tier,
            "overall_record": f"{total_wins}-{total_losses}-{total_draws}",
            "overall_win_rate": round(overall_wr, 1),
            "meta_tier": meta_tier,
            "net_prize_diff": net_prize_diff,
            "mulligan_rate": round(mulligan_rate, 1),
            "avg_turn_to_win": round(avg_turn_win, 1),
            "avg_turn_to_loss": round(avg_turn_loss, 1),
            "matchup_breakdown": matchup_results,
            "elapsed_seconds": round(elapsed, 2)
        }


if __name__ == '__main__':
    factory = CardFactory('cards.json')
    builder = DeckBuilder(factory)
    deck = builder.generate_deck_from_scratch("Lillie's Clefairy ex", preferred_ace_spec="Prime Catcher")
    gauntlet = MetaGauntlet(factory)
    report = gauntlet.run_gauntlet(deck, custom_deck_name="Lillie's Clefairy ex", games_per_matchup=2, ai_tier="Casual")
    print(f"{report['custom_deck_name']}: {report['overall_record']} ({report['overall_win_rate']}%) | Mulligan: {report['mulligan_rate']}%")
