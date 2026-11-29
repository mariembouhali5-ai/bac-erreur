from core import llm
from core.parsing import call_json
from core.prompts import TRANSCRIBE_SYSTEM

TRANSCRIBE_USER = "Transcribe the handwritten maths solution in the image, line by line, exactly as written."


def transcribe(image_path: str) -> dict:
    try:
        obj, raw = call_json(llm.call_llm, TRANSCRIBE_SYSTEM, TRANSCRIBE_USER, image_path,
                             step="transcribe")
    except llm.CacheMiss as e:
        return {"error": "not_cached", "message": str(e), "lines": []}
    except Exception as e:  # network / subprocess errors -> error object
        return {"error": f"llm_call_failed: {e}", "lines": []}
    if obj is None or not isinstance(obj.get("lines"), list):
        return {"error": "invalid_model_output", "raw": raw[:1000], "lines": []}
    return {"lines": [str(x) for x in obj["lines"]]}
