from __future__ import annotations
from dataclasses import dataclass
import math


@dataclass(frozen=True)
class CandidateScore:
    face_id: str
    score: float


@dataclass(frozen=True)
class MatchDecision:
    decision: str
    reason_code: str
    face_id: str | None
    score: float | None


def cosine_similarity(a: list[float], b: list[float]) -> float:
    if len(a) != len(b) or not a:
        return -1.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return -1.0
    return dot / (na * nb)


def evaluate_match(
    candidates: list[CandidateScore],
    accept_threshold: float = 0.72,
    gray_zone_low: float = 0.58,
    margin_threshold: float = 0.06,
) -> MatchDecision:
    if not candidates:
        return MatchDecision("REJECTED", "NO_CANDIDATES", None, None)

    ranked = sorted(candidates, key=lambda c: c.score, reverse=True)
    top1 = ranked[0]
    top2_score = ranked[1].score if len(ranked) > 1 else -1.0
    margin = top1.score - top2_score

    if top1.score >= accept_threshold and margin >= margin_threshold:
        return MatchDecision("MATCH_ACCEPTED", "OK", top1.face_id, top1.score)

    if top1.score >= gray_zone_low:
        return MatchDecision("GRAY_ZONE_CHALLENGE", "MARGIN_OR_SCORE_AMBIGUOUS", top1.face_id, top1.score)

    return MatchDecision("REJECTED", "BELOW_THRESHOLD", None, top1.score)
