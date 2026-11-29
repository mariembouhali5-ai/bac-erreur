import os

from core import llm
from core.chapters import get_chapter
from core.parsing import call_json
from core.prompts import ANALYZE_SYSTEM, analyze_user


def _language() -> str:
    return os.getenv("OUTPUT_LANGUAGE", "French")


def _normalize(obj: dict, n_lines: int) -> dict:
    line = obj.get("first_wrong_line")
    try:
        line = int(line) if line is not None else None
    except (TypeError, ValueError):
        line = None
    if line is not None and not 1 <= line <= n_lines:
        line = None
    is_correct = bool(obj.get("is_correct", line is None))
    tools = obj.get("tools_used") or []
    return {
        "first_wrong_line": None if is_correct else line,
        "explanation": str(obj.get("explanation", "")),
        "hint": str(obj.get("hint", "")),
        "tools_used": [str(t) for t in tools] if isinstance(tools, list) else [str(tools)],
        "is_correct": is_correct,
    }


def analyze(chapter: str | None, lines: list[str], exercise: str | None = None,
            step: str | None = "analyze") -> dict:
    """Find the first wrong line. Always returns a dict; on failure it has an 'error' key.
    step="analyze" uses ANALYZE_PROVIDER (falls back to LLM_PROVIDER); step=None forces LLM_PROVIDER."""
    try:
        cfg = get_chapter(chapter)
    except KeyError as e:
        return {"error": str(e)}
    if not lines:
        return {"error": "no_lines"}
    system = ANALYZE_SYSTEM(cfg, _language())
    try:
        obj, raw = call_json(llm.call_llm, system, analyze_user(lines, exercise), step=step)
    except llm.CacheMiss as e:
        return {"error": "not_cached", "message": str(e)}
    except Exception as e:
        return {"error": f"llm_call_failed: {e}"}
    if obj is None:
        return {"error": "invalid_model_output", "raw": raw[:1000]}
    return _normalize(obj, len(lines))
