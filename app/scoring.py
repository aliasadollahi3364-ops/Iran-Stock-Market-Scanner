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


def combine_partial_scores(technical: dict, flow: dict) -> dict:
    """Combine validated OHLCV and investor-flow subscores without fabricating OB points."""
    if technical.get("status") != "partial_technical_analysis":
        return {
            "status": "insufficient_data",
            "partial_points": None,
            "maximum_available_points": 90,
            "final_score": None,
            "ranking_enabled": False,
            "reason": "validated technical analysis is unavailable",
        }
    if flow.get("status") != "analyzed":
        return {
            "status": "insufficient_data",
            "partial_points": None,
            "maximum_available_points": 90,
            "final_score": None,
            "ranking_enabled": False,
            "reason": "validated multi-session investor-flow analysis is unavailable",
        }

    technical_components = technical.get("components")
    if not isinstance(technical_components, dict):
        return {"status": "insufficient_data", "partial_points": None,
                "maximum_available_points": 90, "final_score": None,
                "ranking_enabled": False, "reason": "technical components are missing"}

    values = {
        "trend": (technical_components.get("trend"), 20),
        "breakout_pullback": (technical_components.get("breakout_pullback"), 20),
        "relative_volume": (technical_components.get("relative_volume"), 15),
        "rsi_confirmation": (technical_components.get("rsi_confirmation"), 10),
        "real_money_flow": (flow.get("real_money_flow_score"), 15),
        "buyer_strength": (flow.get("buyer_strength_score"), 10),
    }
    components: dict[str, int] = {}
    for key, (value, maximum) in values.items():
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return {"status": "insufficient_data", "partial_points": None,
                    "maximum_available_points": 90, "final_score": None,
                    "ranking_enabled": False,
                    "reason": f"component {key} is missing or invalid"}
        if value < 0 or value > maximum:
            return {"status": "insufficient_data", "partial_points": None,
                    "maximum_available_points": 90, "final_score": None,
                    "ranking_enabled": False,
                    "reason": f"component {key} is outside its allowed range"}
        components[key] = int(value)

    return {
        "status": "partial_score_only",
        "partial_points": sum(components.values()),
        "maximum_available_points": 90,
        "components": components,
        "missing_components": ["order_block"],
        "unavailable_points": 10,
        "final_score": None,
        "ranking_enabled": False,
        "signals_created": 0,
        "trading_enabled": False,
        "note": "This partial 90-point diagnostic is not a normalized 100-point rating; order-block points are not guessed.",
    }
