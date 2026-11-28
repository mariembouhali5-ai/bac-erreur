"""Framework-independent transcription of handwritten images or typed LaTeX."""
import base64
import json
import os
from http.client import HTTPException
from time import perf_counter
from urllib.error import HTTPError
from urllib.request import Request, urlopen

if __package__:
    from .prompts import TRANSCRIPTION_PROMPT
else:
    from prompts import TRANSCRIPTION_PROMPT

_DEFAULT_MODEL = "gemini-3.6-flash"
_FREE_QUOTA_MODELS = {_DEFAULT_MODEL, "gemini-3.5-flash-lite"}
_MAX_BYTES = 10 * 1024 * 1024
_SCHEMA = {
    "type": "object",
    "properties": {
        "steps": {"type": "array", "items": {
            "type": "object",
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
    candidate = response["candidates"][0]
    if candidate["finishReason"] != "STOP":
        return _failure("Gemini did not complete the transcription. Retry or use typed input.")
    parts = candidate["content"]["parts"]
    output = "".join(part["text"] for part in parts if not part.get("thought"))
    return _validate(json.loads(output))


def parse_image(image_bytes: bytes, mime_type: str) -> dict:
    """Send one PNG, JPEG or WebP to Gemini. Failures return empty steps and a warning."""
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

    payload = {
        "systemInstruction": {"parts": [{"text": TRANSCRIPTION_PROMPT}]},
        "contents": [{"role": "user", "parts": [{"inlineData": {
            "mimeType": mime_type, "data": base64.b64encode(image_bytes).decode("ascii"),
        }}]}],
        "generationConfig": {"responseMimeType": "application/json", "responseJsonSchema": _SCHEMA},
    }
    try:
        response = _request(payload, on_elapsed)
    except ValueError as exc:
        return _failure(str(exc))
    try:
        return _decode(response)
    except (ValueError, KeyError, TypeError, IndexError, AttributeError, RecursionError):
        return _failure("Invalid Gemini response. Retry or use typed input.")


def _request(payload=None, on_elapsed=None):
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    model = os.environ.get("GEMINI_MODEL", _DEFAULT_MODEL).strip()
    if not key or not key.isascii() or any(ord(c) < 33 or ord(c) == 127 for c in key):
        raise ValueError("Configure GEMINI_API_KEY to access Gemini.")
    if model not in _FREE_QUOTA_MODELS:
        raise ValueError("Set GEMINI_MODEL to gemini-3.6-flash or gemini-3.5-flash-lite.")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}"
    headers = {"x-goog-api-key": key}
    data = None
    if payload is not None:
        url += ":generateContent"
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload).encode()
    request = Request(url, data=data, headers=headers)
    start = perf_counter()
    try:
        with urlopen(request, timeout=60) as response:
            raw = response.read()
    except HTTPError as exc:
        exc.close()
        messages = {
            400: "Gemini rejected the request. Check the API key, model and input.",
            401: "Gemini denied access. Check the API key.",
            403: "Gemini denied access. Check the key and model permissions.",
            404: f"Model {model} is unavailable for this key or API version. Check GEMINI_MODEL.",
            429: "Gemini rate limit or quota reached. Retry later or check the project's quota.",
            503: f"Model {model} is temporarily unavailable. Retry later.",
        }
        raise ValueError(messages.get(exc.code, f"Gemini request failed (HTTP {exc.code}).")) from exc
    except (OSError, HTTPException) as exc:
        raise ValueError("Could not reach Gemini or the connection timed out. Retry later.") from exc
    finally:
        if on_elapsed is not None:
            on_elapsed(perf_counter() - start)
    try:
        return json.loads(raw)
    except (ValueError, RecursionError) as exc:
        raise ValueError("Invalid Gemini response. Retry or use typed input.") from exc
