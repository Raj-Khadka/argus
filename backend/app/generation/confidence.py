from __future__ import annotations

from dataclasses import dataclass

from app.config import FAITHFULNESS_HIGH_CUT, FAITHFULNESS_THRESHOLD, NOT_ENOUGH_INFO
from app.models import CellConfidence

# ── Confidence scoring rule ───────────────────────────────────────────────────
# This rule is intentionally simple and legible (per Phase 3 requirement 6)
# so it can be reported in eval and is not a black box.
#
# Inputs: top_score (RRF fused top, None if no retrieval), faithfulness_score (0-1 or None),
#         faithfulness_passed (bool or None), answer_text (for NOT_ENOUGH_INFO detection)
#
# Rule:
#   1. If answer == NOT_ENOUGH_INFO                    => blocked
#   2. If top_score is None or top_score < 0.02        => blocked  (guardrail, no LLM)
#   3. If faithfulness check failed:
#        - faithfulness_score < 0.5 if score available  => blocked
#        - otherwise                                    => low
#   4. If faithfulness passed:
#        - score >= 0.85 and top_score >= 0.03         => high
#        - score >= 0.70                               => medium
#        - otherwise                                   => low
#   5. If faithfulness not run / no score (defensive)  => medium if top_score >=0.03 else low
#
# This matches AGENTS.md constraint: local vs deployed share same rule; no
# hardcoded vector dims or collection names here.


@dataclass(frozen=True)
class ConfidenceRule:
    """Documents the exact rule — returned alongside the score for auditability."""

    rule_version: str = "v1-phase3-simple"
    description: str = (
        "blocked if not_enough_information or top_score<0.02; "
        "faithfulness fail -> blocked (<0.5) or low; "
        "pass -> high (>=0.85 and top_score>=0.03), medium (>=0.70), else low"
    )
    faithfulness_threshold: float = FAITHFULNESS_THRESHOLD
    faithfulness_high_cut: float = FAITHFULNESS_HIGH_CUT
    low_score_threshold: float = 0.02  # mirrors RETRIEVAL_LOW_SCORE_THRESHOLD


DEFAULT_RULE = ConfidenceRule()


def compute_confidence(
    top_score: float | None,
    faithfulness_score: float | None,
    faithfulness_passed: bool | None,
    answer: str,
    rule: ConfidenceRule = DEFAULT_RULE,
) -> CellConfidence:
    """Derive confidence from faithfulness + retrieval signal per documented rule."""
    from app.observability.tracer import trace_span

    with trace_span(
        "generation.confidence",
        {
            "top_score": top_score,
            "faithfulness_score": faithfulness_score,
            "faithfulness_passed": faithfulness_passed,
            "rule_version": rule.rule_version,
        },
    ) as span_meta:
        # 1. Fixed fallback always blocked (not an error — insufficient context)
        if answer.strip().lower() == NOT_ENOUGH_INFO.lower():
            span_meta["confidence"] = CellConfidence.BLOCKED.value
            return CellConfidence.BLOCKED

        # 2. Guardrail — also catches None top_score (no retrieval)
        if top_score is None or top_score < rule.low_score_threshold:
            span_meta["confidence"] = CellConfidence.BLOCKED.value
            return CellConfidence.BLOCKED

        # 3. Faithfulness failure path
        if faithfulness_passed is False:
            # Use 0.5 cut for blocked vs low per spec: "downgrade to low or blocked"
            if faithfulness_score is not None and faithfulness_score < 0.5:
                span_meta["confidence"] = CellConfidence.BLOCKED.value
                return CellConfidence.BLOCKED
            span_meta["confidence"] = CellConfidence.LOW.value
            return CellConfidence.LOW

        # 4. Faithfulness passed
        if faithfulness_passed is True and faithfulness_score is not None:
            if faithfulness_score >= rule.faithfulness_high_cut and top_score >= 0.03:
                span_meta["confidence"] = CellConfidence.HIGH.value
                return CellConfidence.HIGH
            if faithfulness_score >= rule.faithfulness_threshold:
                span_meta["confidence"] = CellConfidence.MEDIUM.value
                return CellConfidence.MEDIUM
            span_meta["confidence"] = CellConfidence.LOW.value
            return CellConfidence.LOW

        # 5. Defensive: faithfulness not run or score missing
        # If we got here we have a valid top_score and an answer that isn't fallback.
        if top_score >= 0.03:
            span_meta["confidence"] = CellConfidence.MEDIUM.value
            return CellConfidence.MEDIUM
        span_meta["confidence"] = CellConfidence.LOW.value
        return CellConfidence.LOW
