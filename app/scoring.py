from dataclasses import dataclass


@dataclass(frozen=True)
class ScoreBreakdown:
    trend: int = 0
    breakout_pullback: int = 0
    real_money_flow: int = 0
    relative_volume: int = 0
    buyer_strength: int = 0
    order_block: int = 0
    rsi_confirmation: int = 0

    @property
    def total(self) -> int:
        # Clamp each component to its documented maximum.
        limits = {
            "trend": 20,
            "breakout_pullback": 20,
            "real_money_flow": 15,
            "relative_volume": 15,
            "buyer_strength": 10,
            "order_block": 10,
            "rsi_confirmation": 10,
        }
        return sum(
            max(0, min(getattr(self, key), maximum))
            for key, maximum in limits.items()
        )


def classify_score(score: int) -> str:
    score = max(0, min(int(score), 100))
    if score >= 85:
        return "strong_candidate"
    if score >= 70:
        return "watchlist_candidate"
    if score >= 55:
        return "monitor"
    return "discard"
