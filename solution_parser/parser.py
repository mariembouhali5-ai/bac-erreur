"""Framework-independent transcription of handwritten images or typed LaTeX."""
import base64
import json
import os
import re
from http.client import HTTPException
from time import perf_counter
from urllib.error import HTTPError
from urllib.request import Request, urlopen

if __package__:
    from .prompts import TRANSCRIPTION_PROMPT
else:
    from prompts import TRANSCRIPTION_PROMPT

_DEFAULT_MODEL = "nvidia/nemotron-3.5-super-vl:free"
_MAX_BYTES = 10 * 1024 * 1024
_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "steps": {"type": "array", "items": {
            "type": "object",
            "additionalProperties": False,
            "properties": {"id": {"type": "integer"}, "latex": {"type": "string"}},
            "required": ["id", "latex"],
        }},
        "warnings": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["steps", "warnings"],
}


def _failure(message):
    return {"steps": [], "warnings": [message]}


def parse_text(text: str) -> dict:
    """Treat each nonblank input line as literal LaTeX, preserving its spacing."""
    if not isinstance(text, str):
        return _failure("Expected typed LaTeX as a string.")
    lines = (line for line in text.splitlines() if line.strip())
    steps = [{"id": i, "latex": line} for i, line in enumerate(lines, 1)]
    if not steps:
        return _failure("No typed steps were supplied.")
    warnings = [f"Unreadable content in step {s['id']}." for s in steps
                if r"\text{[unreadable]}" in s["latex"]]
    return {"steps": steps, "warnings": warnings}


def _validate(result):
    if not isinstance(result, dict) or set(result) != {"steps", "warnings"}:
        raise ValueError("Invalid top-level fields")
    steps, warnings = result["steps"], result["warnings"]
    if not isinstance(steps, list) or not isinstance(warnings, list):
        raise ValueError("Expected arrays")
    if not all(isinstance(w, str) and w.strip() for w in warnings):
        raise ValueError("Invalid warning")
    for i, step in enumerate(steps, 1):
        if not isinstance(step, dict) or set(step) != {"id", "latex"}:
            raise ValueError("Invalid step fields")
        if type(step["id"]) is not int or step["id"] != i:
            raise ValueError("Invalid step ID")
        latex = step["latex"]
        if not isinstance(latex, str) or not latex.strip() or any(ord(c) < 32 for c in latex):
            raise ValueError("Invalid or incorrectly escaped LaTeX")
    return result if steps or warnings else _failure("No visible steps were returned.")


def _decode(response):
    if "error" in response:
        return _failure(_api_error(response["error"]["code"]))
    choice = response["choices"][0]
    if choice["finish_reason"] != "stop":
        return _failure("OpenRouter did not complete the transcription. Retry or use typed input.")
    return _validate(json.loads(choice["message"]["content"]))


def parse_image(image_bytes: bytes, mime_type: str) -> dict:
    """Send one PNG, JPEG or WebP to OpenRouter. Failures return empty steps and a warning."""
    return _parse_image(image_bytes, mime_type)


def _parse_image(image_bytes, mime_type, on_elapsed=None):
    if not isinstance(image_bytes, bytes) or not image_bytes or len(image_bytes) > _MAX_BYTES:
        return _failure("Expected a nonempty image of at most 10 MiB.")
    signatures = {"image/jpeg": b"\xff\xd8\xff", "image/png": b"\x89PNG\r\n\x1a\n",
                  "image/webp": b"RIFF"}
    if not isinstance(mime_type, str) or mime_type not in signatures:
        return _failure("Supported image types are image/jpeg, image/png and image/webp.")
    if not image_bytes.startswith(signatures[mime_type]) or (
        mime_type == "image/webp" and image_bytes[8:12] != b"WEBP"
    ):
        return _failure("Image header does not match its MIME type.")

    if os.environ.get("MOCK", "").strip() == "1":
        return _failure("Image transcription is disabled in mock mode. Use typed input.")

    encoded = base64.b64encode(image_bytes).decode("ascii")
    payload = {
        "messages": [
            {"role": "system", "content": TRANSCRIPTION_PROMPT},
            {"role": "user", "content": [
                {"type": "text", "text": "Transcribe this page in reading order."},
                {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{encoded}"}},
            ]},
        ],
        "response_format": {"type": "json_schema", "json_schema": {
            "name": "transcription", "strict": True, "schema": _SCHEMA,
        }},
        "provider": {"require_parameters": True, "max_price": {"prompt": 0, "completion": 0}},
    }
    try:
        response = _request(payload, on_elapsed)
    except ValueError as exc:
        return _failure(str(exc))
    try:
        return _decode(response)
    except (ValueError, KeyError, TypeError, IndexError, AttributeError, RecursionError):
        return _failure("Invalid OpenRouter response. Retry or use typed input.")


def _request(payload=None, on_elapsed=None):
    key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    model = _model_id()
    if not key or not key.isascii() or any(ord(c) < 33 or ord(c) == 127 for c in key):
        raise ValueError("Configure OPENROUTER_API_KEY to access OpenRouter.")
    url = "https://openrouter.ai/api/v1/models/user"
    headers = {"Authorization": f"Bearer {key}"}
    data = None
    if payload is not None:
        url = "https://openrouter.ai/api/v1/chat/completions"
        headers["Content-Type"] = "application/json"
        data = json.dumps({**payload, "model": model}).encode()
    request = Request(url, data=data, headers=headers)
    start = perf_counter()
    try:
        with urlopen(request, timeout=60) as response:
            raw = response.read()
    except HTTPError as exc:
        exc.close()
        raise ValueError(_api_error(exc.code)) from exc
    except (OSError, HTTPException) as exc:
        raise ValueError("Could not reach OpenRouter or the connection timed out. Retry later.") from exc
    finally:
        if on_elapsed is not None:
            on_elapsed(perf_counter() - start)
    try:
        return json.loads(raw)
    except (ValueError, RecursionError) as exc:
        raise ValueError("Invalid OpenRouter response. Retry or use typed input.") from exc


def _model_id():
    model = os.environ.get("VISION_MODEL", "").strip() or _DEFAULT_MODEL
    if not re.fullmatch(r"[A-Za-z0-9._-]+/[A-Za-z0-9._-]+:free", model):
        raise ValueError("VISION_MODEL must be a free vision model ID ending in :free.")
    return model


def _api_error(code):
    return {
        400: "OpenRouter rejected the request. Check the model and image.",
        401: "OpenRouter denied access. Check OPENROUTER_API_KEY.",
        402: "OpenRouter denied the request due to an account or credit limit.",
        403: "OpenRouter denied access. Check the key and model permissions.",
        404: "The model or a compatible free endpoint is unavailable. Check VISION_MODEL.",
        429: "OpenRouter rate limit or quota reached. Retry later or use typed input.",
        502: "The model provider is temporarily unavailable. Retry later.",
        503: "No model provider is available. Retry later.",
    }.get(code, f"OpenRouter request failed (code {code}).")
