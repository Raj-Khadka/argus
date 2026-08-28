"""Grounded generation & hallucination mitigation (Phase 3).

Public API:
- generate(...): orchestrator (guardrail → prompt → LLM → citations → faithfulness → confidence)
- build_prompt, extract_citations, compute_confidence, check_faithfulness (independently callable)

Follows the provider-access pattern from AGENTS.md:
- Groq model selected via app.config.GROQ_MODEL (never hardcoded)
- No direct import of embedder/Qdrant specifics — this layer only consumes RetrievalResult
"""

from app.generation.citations import extract_citations
from app.generation.confidence import ConfidenceRule, compute_confidence
from app.generation.faithfulness import FaithfulnessResult, check_faithfulness
from app.generation.llm import call_groq, get_groq_client
from app.generation.prompt import build_prompt
from app.generation.service import GenerationResult, generate

__all__ = [
    "generate",
    "GenerationResult",
    "build_prompt",
    "extract_citations",
    "compute_confidence",
    "ConfidenceRule",
    "check_faithfulness",
    "FaithfulnessResult",
    "call_groq",
    "get_groq_client",
]
