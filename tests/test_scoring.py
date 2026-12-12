from app.scoring import ScoreBreakdown, classify_score


def test_score_caps_at_100():
    score = ScoreBreakdown(100, 100, 100, 100, 100, 100, 100)
    assert score.total == 100


def test_score_never_below_zero():
    score = ScoreBreakdown(-10, -10, -10, -10, -10, -10, -10)
    assert score.total == 0


def test_score_classification():
    assert classify_score(90) == "strong_candidate"
    assert classify_score(75) == "watchlist_candidate"
    assert classify_score(60) == "monitor"
    assert classify_score(20) == "discard"
