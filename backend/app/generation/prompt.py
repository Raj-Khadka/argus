from __future__ import annotations

from app.config import NOT_ENOUGH_INFO
from app.models import Chunk

# Strict context-only prompt. Must force:
# - top-5 only, no outside knowledge
# - inline citation markers [1]..[5] mapping to chunk order
# - numeric precision preserved exactly
# - standalone vs consolidated vs unspecified basis attribution
# - fallback to fixed "not enough information" string

SYSTEM_INSTRUCTION = f"""You are Argus, a financial analyst assistant. You answer ONLY from the CONTEXT provided.

RULES — follow strictly:
1. Use ONLY information that is explicitly in CONTEXT. Do NOT use outside knowledge.
2. Every factual claim MUST include an inline citation using EXACTLY ASCII square brackets and digit, e.g. [1] or [2], where n is the chunk number (1..5) shown in CONTEXT. Do NOT use any other bracket style such as 【1】, （1）, (1) or HTML. Example: "Net profit was 11,093.59 on consolidated basis [1]."
3. Preserve numbers EXACTLY as written in CONTEXT (e.g. 19,059.72, 11,093.59, 1.24 percent). Do not round, reformat, or invent numbers. Keep commas, decimals, and percent formatting identical.
4. For any financial figure you MUST state its basis: "standalone", "consolidated", or "unspecified basis".
   - If the chunk's basis tag is "consolidated" → say "consolidated"
   - If "standalone" → say "standalone"
   - If "unspecified" or you cannot confidently determine the basis → you MUST say "unspecified basis" — never guess silently.
   - Mention the basis in the same sentence as the figure, e.g. "Retail revenue was 42,345.67 on unspecified basis [3]."
5. If the answer is not found in CONTEXT, respond with EXACTLY: "{NOT_ENOUGH_INFO}"
   Do not add any other text in that case.
6. Be concise. Do not add preamble or hedging beyond what the citations require."""

CONTEXT_HEADER = "CONTEXT (top-5 retrieved chunks — these are your ONLY sources):"
QUESTION_HEADER = "QUESTION:"
ANSWER_HEADER = "ANSWER (with [n] citations):"


def _format_chunk(chunk: Chunk, idx: int) -> str:
    """Format one chunk for the prompt preamble."""
    # Include metadata so the model can obey the attribution rule without hallucinating.
    # page_number and standalone_consolidated are visible to the model.
    basis = chunk.standalone_consolidated.value
    section = chunk.section_type.value
    # Preserve table_flag hint for the model
    table_hint = " [table]" if chunk.table_flag else ""
    return (
        f"[{idx}] (page {chunk.page_number}, section={section}, basis={basis}{table_hint})\n"
        f"{chunk.text}"
    )


def build_prompt(question: str, chunks: list[Chunk]) -> tuple[str, str]:
    """Build context-only prompt from top-5 chunks.

    Args:
        question: the user question (single-part for Phase 3)
        chunks: retrieved chunks from RetrievalResult — will be truncated to 5

    Returns:
        (system_prompt, user_prompt) — split for Groq chat `messages` param.
        System contains the fixed rules; user contains CONTEXT + QUESTION.
    """
    from app.observability.tracer import trace_span

    with trace_span("generation.build_prompt", {"chunk_count": len(chunks), "query_preview": question[:60]}) as span_meta:
        # Truncate to top-5 per requirement; preserve retrieval order (already reranked/RRF)
        top = chunks[:5]
        span_meta["top_used"] = len(top)

        system = SYSTEM_INSTRUCTION

        if not top:
            # Edge: no chunks but caller should have guardrailed before calling LLM.
            # Still produce a prompt that forces the fallback string.
            user = (
                f"{CONTEXT_HEADER}\n"
                "(no context provided — retrieval returned no chunks)\n\n"
                f"{QUESTION_HEADER} {question.strip()}\n\n"
                f"{ANSWER_HEADER}"
            )
            span_meta["prompt_chars"] = len(system) + len(user)
            span_meta["has_context"] = False
            return system, user

        context_blocks = "\n\n".join(_format_chunk(c, i + 1) for i, c in enumerate(top))

        user = (
            f"{CONTEXT_HEADER}\n"
            f"{context_blocks}\n\n"
            f"{QUESTION_HEADER} {question.strip()}\n\n"
            f"{ANSWER_HEADER}"
        )
        span_meta["prompt_chars"] = len(system) + len(user)
        span_meta["has_context"] = True
        return system, user


def build_prompt_single_string(question: str, chunks: list[Chunk]) -> str:
    """Convenience: single-string prompt for tests / non-chat models."""
    system, user = build_prompt(question, chunks)
    return f"{system}\n\n---\n\n{user}"
