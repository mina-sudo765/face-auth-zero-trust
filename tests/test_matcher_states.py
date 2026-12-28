from backend.matcher import CandidateScore, evaluate_match


def test_match_accepted():
    res = evaluate_match([
        CandidateScore("FAC-A", 0.91),
        CandidateScore("FAC-B", 0.30),
    ])
    assert res.decision == "MATCH_ACCEPTED"
    assert res.face_id == "FAC-A"


def test_gray_zone_when_margin_too_small():
    res = evaluate_match([
        CandidateScore("FAC-A", 0.75),
        CandidateScore("FAC-B", 0.72),
    ])
    assert res.decision == "GRAY_ZONE_CHALLENGE"


def test_rejected_when_below_gray_zone():
    res = evaluate_match([
        CandidateScore("FAC-A", 0.25),
    ])
    assert res.decision == "REJECTED"
    assert res.face_id is None
