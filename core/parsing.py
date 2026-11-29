"""Robust JSON extraction from model output."""
import json
import re

FENCE_RE = re.compile(r"^\s*```(?:json)?\s*|\s*```\s*$", re.IGNORECASE)


def strip_fences(text: str) -> str:
    return FENCE_RE.sub("", text.strip()).strip()


def parse_json(text: str) -> dict | None:
    """Return the first JSON object found in text, or None."""
    text = strip_fences(text)
    try:
        obj = json.loads(text)
        return obj if isinstance(obj, dict) else None
    except json.JSONDecodeError:
        pass
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        try:
            obj = json.loads(text[start:end + 1])
            return obj if isinstance(obj, dict) else None
        except json.JSONDecodeError:
            return None
    return None


RETRY_SUFFIX = "\n\nIMPORTANT: your previous answer was not valid JSON. Reply with the JSON object only."


def call_json(call, system: str, user: str, image_path: str | None = None,
              step: str | None = None) -> tuple[dict | None, str]:
    """Call the LLM, parse JSON, retry once with a stricter message. Returns (obj, last_raw)."""
    raw = call(system, user, image_path, step=step)
    obj = parse_json(raw)
    if obj is None:
        raw = call(system, user + RETRY_SUFFIX, image_path, step=step)
        obj = parse_json(raw)
    return obj, raw
