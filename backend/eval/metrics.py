"""Scoring helpers for Phase 7 eval — pure functions, no network, no side effects.

Covers: numeric_exact correctness, qualitative 70% token-overlap semantic,
context precision/recall, citation accuracy, and faithfulness aggregation.

All LLM / Ragas outputs are treated as untrusted data: never eval/exec,
only parsed via json/regex with size caps.
"""

from __future__ import annotations

import re
import string
from difflib import SequenceMatcher

# ── numeric extraction ───────────────────────────────────────────────────────

# Regex must handle both comma-grouped financials (72,589.42) and plain decimals (19.2).
# Previous pattern split 4-digit years (2027 -> 202,7); fixed to capture full digit runs.
_NUM_RE = re.compile(
    r"-?\d{1,3}(?:,\d{3})+(?:\.\d+)?%?"  # comma-grouped: 72,589.42, 1,234, 12,456.78
    r"|-?\d+(?:\.\d+)?%?"  # plain: 19.2%, 42,345.67 already caught above, but also 14.62, 2027, 30
)


def _normalize_text_for_numeric(text: str) -> str:
    """Lowercase, strip 'percent' suffix handling, keep numbers with commas."""
    # Keep commas for extraction, normalize percent wording
    t = text.lower()
    # "19.2 percent" -> "19.2%" so regex captures correctly; but we also want raw numbers
    t = re.sub(r"\bpercent\b", "%", t)
    return t


def extract_numbers(text: str) -> list[str]:
    """Extract normalized numeric strings from text.

    Returns numbers stripped of commas and lowercased, e.g. '72,589.42' -> '72589.42',
    '19.2%' -> '19.2%'. Percent sign retained so 19.2 vs 19.2% can still match when
    expected contains '%'. Caller decides strictness.

    Financial-figure filter: keep only numbers that look like figures
    (contain ',' or '.' or '%') — plain integers like Q1's '1', years
    '2027', or dates '30' are *not* financial figures per FR-23 and are
    ignored. This prevents stray query-metadata numbers from polluting
    numeric_exact checks.
    """
    norm = _normalize_text_for_numeric(text or "")
    raws = _NUM_RE.findall(norm)
    # Filter: discard lone '%' or empty
    out: list[str] = []
    for r in raws:
        if not r or r == "%":
            continue
        # Financial-figure filter — see docstring
        if "," not in r and "." not in r and "%" not in r:
            continue
        # Strip commas, keep % suffix
        has_pct = r.endswith("%")
        core = r[:-1] if has_pct else r
        core = core.replace(",", "")
        # Validate core is numeric
        try:
            float(core)
        except ValueError:
            continue
        out.append(core + ("%" if has_pct else ""))
    return out


def _numbers_match(expected: str, generated: str) -> bool:
    """True if every expected number appears in generated (order-insensitive, exact).

    For numeric_exact, all numbers in expected must appear in generated.
    Extra numbers in generated are allowed (answer may contain context numbers),
    but missing any expected number => fail. Comparison is string-exact on
    normalized form (so 72589.42 != 72589.4).
    """
    exp_nums = extract_numbers(expected)
    gen_nums = extract_numbers(generated)
    if not exp_nums:
        # No numbers in expected — fall back to token overlap (should not happen for numeric_exact)
        return False
    gen_set = set(gen_nums)
    for n in exp_nums:
        if n not in gen_set:
            # Also try matching without % (19.2% vs 19.2 considered match)
            if n.endswith("%") and n[:-1] in gen_set:
                continue
            if not n.endswith("%") and (n + "%") in gen_set:
                continue
            return False
    return True


# ── qualitative semantic (70% token overlap) ─────────────────────────────────

def _tokenize(text: str) -> list[str]:
    """Lowercase, strip punctuation, split on whitespace, drop empty."""
    if not text:
        return []
    # Replace punctuation with space except keep alphanum
    t = text.lower()
    # keep % as token char? strip punctuation then
    t = t.translate(str.maketrans(string.punctuation, " " * len(string.punctuation)))
    toks = [tok for tok in t.split() if tok]
    return toks


def token_overlap_score(expected: str, generated: str) -> float:
    """Jaccard-style token overlap: |tokens_exp ∩ tokens_gen| / |tokens_exp|.

    If expected is longer phrase, we measure recall of expected tokens in generated.
    This matches the PRD notion 'semantic match acceptable for qualitative' and the
    70% threshold approved for this phase.
    """
    exp_toks = set(_tokenize(expected))
    gen_toks = set(_tokenize(generated))
    if not exp_toks:
        return 0.0
    inter = len(exp_toks & gen_toks)
    return inter / len(exp_toks)


def semantic_similarity(expected: str, generated: str) -> float:
    """SequenceMatcher ratio on normalized strings (complementary signal)."""
    a = " ".join(_tokenize(expected))
    b = " ".join(_tokenize(generated))
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, a, b).ratio()


def qualitative_correct(
    expected: str,
    generated: str,
    threshold: float = 0.70,
) -> tuple[bool, float]:
    """Return (pass, score) for qualitative answer.

    Pass if token_overlap >= threshold OR SequenceMatcher >= threshold.
    Either signal suffices — token recall handles rephrasing, SequenceMatcher
    handles word-order variants.
    """
    overlap = token_overlap_score(expected, generated)
    seq = semantic_similarity(expected, generated)
    passed = overlap >= threshold or seq >= threshold
    # Report the stronger signal
    score = max(overlap, seq)
    return passed, score


# ── answer correctness dispatcher ────────────────────────────────────────────

def answer_correct(
    expected: str,
    generated: str,
    answer_type: str,
    threshold: float = 0.70,
) -> tuple[bool, str]:
    """Dispatch correctness by answer_type.

    Args:
        expected: golden expected_answer
        generated: LLM generated answer text
        answer_type: numeric_exact | qualitative_semantic | unanswerable
        threshold: semantic threshold for qualitative (default 0.70)

    Returns:
        (correct, reason) where reason is human-readable justification.
    """
    exp = (expected or "").strip()
    gen = (generated or "").strip()

    # Mixed "not enough information" handling: if expected *contains* that phrase
    # but is not exactly it (e.g. q17: "NIM 4.2%; dividend policy not enough information"),
    # require generated to contain the fallback phrase *and* satisfy numeric/semantic.
    exp_lower = exp.lower()
    gen_lower = gen.lower()
    exp_contains_fallback = "not enough information" in exp_lower
    gen_contains_fallback = "not enough information" in gen_lower

    if answer_type == "unanswerable":
        # Pure unanswerable: expected is exactly fallback
        if exp_lower == "not enough information":
            is_fallback = gen_lower == "not enough information"
            if is_fallback:
                return True, "Correctly returned 'not enough information'"
            return False, f"Expected 'not enough information' but got {gen[:200]!r}"
        # Mixed answerable+unanswerable (e.g. q17: "NIM 4.2%; dividend policy not enough information")
        # Require generated to contain fallback phrase AND satisfy numeric check if numbers present.
        if exp_contains_fallback:
            if not gen_contains_fallback:
                return False, f"Expected mixed answer with 'not enough information' but generated missing fallback — gen {gen[:200]!r}"
            # Check numbers if expected contains figures
            exp_nums = extract_numbers(exp)
            if exp_nums:
                ok = _numbers_match(exp, gen)
                if ok:
                    return True, f"Mixed: all expected numbers {exp_nums} found and fallback phrase present"
                return False, f"Mixed: missing expected numbers {exp_nums} — generated numbers {extract_numbers(gen)[:8]} — gen {gen[:200]!r}"
            # No numbers, just check fallback present + semantic for qualitative part
            passed, score = qualitative_correct(exp, gen, threshold=threshold)
            if passed:
                return True, f"Mixed qualitative {score:.2f} and fallback present"
            return False, f"Mixed qualitative {score:.2f} < {threshold:.2f} — gen {gen[:200]!r}"

    if answer_type == "numeric_exact":
        # First check fallback mis-classification: if gen is exactly fallback but expected has numbers => fail
        if gen_lower == "not enough information":
            return False, "Returned 'not enough information' but answer was answerable (expected numeric)"
        # If expected is mixed (contains fallback), require generated to also contain fallback
        if exp_contains_fallback and not gen_contains_fallback:
            return False, f"Expected mixed answer with 'not enough information' but generated missing fallback — gen {gen[:200]!r}"
        # For mixed, remove the fallback phrase before numeric check so only figures are verified
        exp_for_numbers = exp
        gen_for_numbers = gen
        # _numbers_match will ignore non-figure numbers now, but still check figures
        ok = _numbers_match(exp_for_numbers, gen_for_numbers)
        if ok:
            # If mixed, also verify qualitative fallback phrase already checked
            if exp_contains_fallback:
                return True, f"Mixed: all expected numbers {extract_numbers(exp)} found and fallback phrase present"
            return True, f"All expected numbers {extract_numbers(exp)} found in generated {extract_numbers(gen)[:8]}"
        return False, f"Missing expected numbers {extract_numbers(exp)} — generated numbers {extract_numbers(gen)[:8]} — gen preview {gen[:200]!r}"

    if answer_type == "qualitative_semantic":
        if gen.lower() == "not enough information":
            return False, "Returned 'not enough information' but expected qualitative answer"
        passed, score = qualitative_correct(exp, gen, threshold=threshold)
        if passed:
            return True, f"Qualitative overlap {score:.2f} >= {threshold:.2f} (token_overlap={token_overlap_score(exp, gen):.2f} seq={semantic_similarity(exp, gen):.2f})"
        return False, f"Qualitative overlap {score:.2f} < {threshold:.2f} — expected {exp[:120]!r} gen {gen[:200]!r}"

    # Unknown type — treat as qualitative fallback
    passed, score = qualitative_correct(exp, gen, threshold=threshold)
    return passed, f"Unknown answer_type {answer_type!r} — used qualitative threshold {score:.2f}"


# ── retrieval / citation metrics ────────────────────────────────────────────

def context_precision(
    expected_citations: list[str],
    retrieved_citations: list[str],
) -> float:
    """Precision = |expected ∩ retrieved| / |retrieved|.

    expected_citations / retrieved_citations are chunk_id strings.
    Edge: both empty => 1.0 (no expectation, no retrieval — correct idle).
          expected empty but retrieved non-empty => handled by caller for
          unanswerable (should be 0.0 if not blocked — see retrieval_guardrail_precision).
          Here we return 0.0 when expected empty and retrieved non-empty.
    """
    if not expected_citations and not retrieved_citations:
        return 1.0
    if not retrieved_citations:
        return 0.0
    if not expected_citations:
        return 0.0
    exp_set = set(str(x) for x in expected_citations)
    ret_set = set(str(x) for x in retrieved_citations)
    tp = len(exp_set & ret_set)
    return tp / len(ret_set) if ret_set else 0.0


def context_recall(
    expected_citations: list[str],
    retrieved_citations: list[str],
) -> float:
    """Recall = |expected ∩ retrieved| / |expected|."""
    if not expected_citations and not retrieved_citations:
        return 1.0
    if not expected_citations:
        return 1.0  # no expectation to recall
    exp_set = set(str(x) for x in expected_citations)
    ret_set = set(str(x) for x in retrieved_citations)
    tp = len(exp_set & ret_set)
    return tp / len(exp_set)


def citation_accuracy(
    expected_citations: list[str],
    generated_citations: list[str],
) -> float:
    """Citation accuracy = |expected ∩ generated| / |generated|.

    For answerable questions where citations required.
    For unanswerable expected=[] + generated=[] => 1.0 (correctly no citation).
    For unanswerable expected=[] + generated non-empty => 0.0 (spurious citation).
    """
    if not expected_citations and not generated_citations:
        return 1.0
    if not generated_citations:
        return 0.0
    if not expected_citations:
        return 0.0
    exp_set = set(str(x) for x in expected_citations)
    gen_set = set(str(x) for x in generated_citations)
    tp = len(exp_set & gen_set)
    return tp / len(gen_set)


def retrieval_guardrail_precision(
    expected_citations: list[str],
    retrieved_citations: list[str],
    is_blocked: bool,
) -> float:
    """Wrapper that treats correctly-blocked unanswerable as precision 1.0.

    If expected empty (unanswerable) and response is blocked with no citations,
    that is correct behavior — do not penalize. Only penalize if unanswerable
    but retrieved non-empty AND not blocked.
    """
    if not expected_citations and is_blocked and not retrieved_citations:
        return 1.0
    return context_precision(expected_citations, retrieved_citations)
