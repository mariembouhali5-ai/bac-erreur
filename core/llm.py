"""One LLM client.

Provider per call: env <STEP>_PROVIDER (STEP = TRANSCRIBE | ANALYZE) if `step` is given and set,
else LLM_PROVIDER. Values: claude_code | openrouter | gemini | mock.
Model:  <STEP>_MODEL, else OPENROUTER_MODEL / GEMINI_MODEL (gemini default: gemini-2.5-flash).
Key:    <STEP>_OPENROUTER_API_KEY / <STEP>_GEMINI_API_KEY, else OPENROUTER_API_KEY / GEMINI_API_KEY.
"""
import base64
import hashlib
import json
import mimetypes
import os
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request
from collections import Counter
from pathlib import Path

CACHE_DIR = Path(__file__).resolve().parent.parent / ".cache"
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
GEMINI_DEFAULT_MODEL = "gemini-3.8-flash"  # vision-capable; check it's still on the free tier
MAX_PER_MIN = 20
RATE_LIMITS = {"openrouter": 20, "gemini": 10, "claude_code": 20}  # free-tier requests/min; override with LLM_MAX_PER_MIN


def _load_dotenv():
    """Tiny .env loader (no dependency). Real env vars win."""
    env = Path(__file__).resolve().parent.parent / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                if v.strip():
                    os.environ.setdefault(k.strip(), v.strip())


_load_dotenv()

REAL_CALLS = 0  # non-cached calls made by this process
REAL_CALLS_BY_PROVIDER: Counter = Counter()  # e.g. {"openrouter:some/model:free": 3}
_lock = threading.Lock()
_recent: dict[str, list[float]] = {}  # provider -> timestamps of recent calls

MOCK_TRANSCRIPTION = {"lines": ["f(x) = x^2 + 3x", "f'(x) = 2x + 3", "f'(1) = 4"]}
MOCK_ANALYSIS = {
    "first_wrong_line": 3,
    "explanation": "(mock) Le calcul de f'(1) contient une erreur d'addition.",
    "hint": "(mock) Remplace x par 1 dans 2x + 3 et refais l'addition.",
    "tools_used": ["dérivée d'un polynôme"],
    "is_correct": False,
}


def _env(step: str | None, name: str, fallback: str) -> str:
    """Return <STEP>_<name> if set, else the fallback var."""
    if step:
        v = os.getenv(f"{step.upper()}_{name}", "").strip()
        if v:
            return v
    return os.getenv(fallback, "").strip()


def provider_for(step: str | None = None) -> str:
    return (_env(step, "PROVIDER", "LLM_PROVIDER") or "mock").lower()


def model_for(step: str | None = None) -> str:
    p = provider_for(step)
    if p == "openrouter":
        return _env(step, "MODEL", "OPENROUTER_MODEL")
    if p == "gemini":
        return _env(step, "MODEL", "GEMINI_MODEL") or GEMINI_DEFAULT_MODEL
    if p == "claude_code":
        return os.getenv("CLAUDE_MODEL", "")
    return "mock"


def _cache_key(provider, model, system, user, image_path) -> str:
    h = hashlib.sha256()
    for part in (provider, model, system, user):
        h.update(part.encode("utf-8") + b"\x00")
    if image_path:
        h.update(Path(image_path).read_bytes())
    return h.hexdigest()


def _mock(system: str) -> str:
    is_transcribe = '{"lines"' in system  # only TRANSCRIBE_SYSTEM asks for this shape
    return json.dumps(MOCK_TRANSCRIPTION if is_transcribe else MOCK_ANALYSIS, ensure_ascii=False)


class CacheMiss(RuntimeError):
    """CACHE_ONLY=1 and this exact input has no cached answer. No request was sent."""


def _timeout() -> int:
    return int(os.getenv("LLM_TIMEOUT", "90"))


def _claude_code(system: str, user: str, image_path: str | None, step: str | None) -> str:
    """One-shot `claude -p`: no tools, 1 turn, run from an empty temp dir (no repo files/settings).
    Images are sent inline (stream-json input), so transcription needs no file tool either."""
    exe = os.getenv("CLAUDE_BIN") or shutil.which("claude") or str(Path.home() / ".local/bin/claude.exe")
    cmd = [exe, "-p", "--system-prompt", system, "--tools", "", "--max-turns", "1",
           "--setting-sources", "user", "--strict-mcp-config", "--no-session-persistence",
           "--disable-slash-commands"]
    if os.getenv("CLAUDE_MODEL"):
        cmd += ["--model", os.environ["CLAUDE_MODEL"]]
    if image_path:
        mime = mimetypes.guess_type(image_path)[0] or "image/jpeg"
        b64 = base64.b64encode(Path(image_path).read_bytes()).decode()
        msg = {"type": "user", "message": {"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": mime, "data": b64}},
            {"type": "text", "text": user}]}}
        cmd += ["--input-format", "stream-json", "--output-format", "stream-json", "--verbose"]
        stdin = json.dumps(msg) + "\n"
    else:
        cmd += ["--output-format", "json"]
        stdin = user  # prompt via stdin avoids Windows command-line quoting issues

    with tempfile.TemporaryDirectory(prefix="bac_llm_") as empty_dir:
        try:
            out = subprocess.run(cmd, input=stdin, capture_output=True, text=True, encoding="utf-8",
                                 timeout=_timeout(), cwd=empty_dir)
        except subprocess.TimeoutExpired:
            raise RuntimeError(f"claude -p timed out after {_timeout()}s (no retry)")
    # the last JSON line holding a "result" is the answer (json mode prints exactly one line)
    result = None
    for line in reversed(out.stdout.strip().splitlines()):
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict) and obj.get("type") == "result":
            result = obj
            break
    if result is None:
        raise RuntimeError(f"claude -p failed (exit {out.returncode}): {(out.stderr or out.stdout)[:500]}")
    if result.get("is_error") or result.get("subtype") != "success":
        raise RuntimeError(f"claude -p error ({result.get('subtype')}): {str(result.get('result'))[:500]}")
    return result["result"]


def _rate_limit(provider: str):
    """Block until we are under the per-minute limit for this provider in the last 60s (thread-safe)."""
    limit = int(os.getenv("LLM_MAX_PER_MIN") or RATE_LIMITS.get(provider, MAX_PER_MIN))
    while True:
        with _lock:
            now = time.time()
            recent = _recent.setdefault(provider, [])
            recent[:] = [t for t in recent if now - t < 60]
            if len(recent) < limit:
                recent.append(now)
                return
            wait = 60 - (now - recent[0]) + 0.5
        time.sleep(wait)


def _openrouter(system: str, user: str, image_path: str | None, step: str | None) -> str:
    key = _env(step, "OPENROUTER_API_KEY", "OPENROUTER_API_KEY")
    return _chat_api("openrouter", OPENROUTER_URL, key, model_for(step), system, user, image_path, step)


def _gemini(system: str, user: str, image_path: str | None, step: str | None) -> str:
    key = _env(step, "GEMINI_API_KEY", "GEMINI_API_KEY")
    return _chat_api("gemini", GEMINI_URL, key, model_for(step), system, user, image_path, step)


def _chat_api(provider, url, key, model, system, user, image_path, step) -> str:
    """OpenAI-compatible chat completions call (OpenRouter and Gemini both speak this)."""
    if not key or not model:
        p = provider.upper()
        alt = f"{step.upper()}_{p}_API_KEY or " if step else ""
        raise RuntimeError(f"Set {alt}{p}_API_KEY (in .env) and a model for {provider}")
    content: list | str = user
    if image_path:
        mime = mimetypes.guess_type(image_path)[0] or "image/jpeg"
        b64 = base64.b64encode(Path(image_path).read_bytes()).decode()
        content = [{"type": "text", "text": user},
                   {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}}]
    payload = {"model": model, "messages": [
        {"role": "system", "content": system}, {"role": "user", "content": content}]}
    effort = os.getenv("LLM_REASONING_EFFORT", "low" if provider == "gemini" else "")
    if effort:  # thinking models are slow; "low" keeps calls well under the timeout
        payload["reasoning_effort"] = effort
    body = json.dumps(payload).encode()
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}

    delay = 5
    retries = int(os.getenv("LLM_HTTP_RETRIES", "4"))  # 0 = exactly one request, no retry
    for attempt in range(retries + 1):
        _rate_limit(provider)
        req = urllib.request.Request(url, data=body, headers=headers)
        try:  # a timeout raises out of here: no retry
            with urllib.request.urlopen(req, timeout=_timeout()) as r:
                data = json.loads(r.read())
            return data["choices"][0]["message"]["content"]
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 503) and attempt < retries:
                print(f"[llm] HTTP {e.code} (rate limit / overloaded), retrying in {delay}s", flush=True)
                time.sleep(delay)
                delay *= 2
                continue
            raise RuntimeError(f"{provider} HTTP {e.code}: {e.read()[:500]!r}")
    raise RuntimeError(f"{provider}: too many retries")


def call_llm(system: str, user: str, image_path: str | None = None, step: str | None = None) -> str:
    """step: None (use LLM_PROVIDER), "transcribe" or "analyze" (use the per-step env vars).
    CACHE_ONLY=1: never send a request; raise CacheMiss if the answer is not cached.
    NO_CACHE=1: ignore existing cache entries (used by the smoke test to time a real call)."""
    global REAL_CALLS
    provider = provider_for(step)
    if provider == "mock":
        return _mock(system)
    model = model_for(step)

    key = _cache_key(provider, model, system, user, image_path)
    path = CACHE_DIR / f"{key}.json"
    if path.exists() and os.getenv("NO_CACHE") != "1":
        return json.loads(path.read_text(encoding="utf-8"))["response"]
    if os.getenv("CACHE_ONLY") == "1":
        raise CacheMiss("Pas de réponse en cache pour cette entrée (mode hors ligne CACHE_ONLY=1). "
                        "Aucune requête envoyée.")

    fn = {"claude_code": _claude_code, "openrouter": _openrouter, "gemini": _gemini}.get(provider)
    if fn is None:
        raise ValueError(f"Unknown provider: {provider}")
    label = f"{provider}:{model or 'default'}"
    if provider == "claude_code":
        _rate_limit(provider)  # HTTP providers rate-limit inside their retry loop
    print(f"[llm] REAL call ({label}, step={step or '-'})", flush=True)
    response = fn(system, user, image_path, step)
    with _lock:  # counted only once a call actually succeeded
        REAL_CALLS += 1
        REAL_CALLS_BY_PROVIDER[label] += 1

    CACHE_DIR.mkdir(exist_ok=True)
    path.write_text(json.dumps({"provider": provider, "model": model, "response": response},
                               ensure_ascii=False), encoding="utf-8")
    return response
