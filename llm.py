"""OpenRouter call with disk cache, daily counter, rate guard and mock mode. No retries."""
import hashlib
import json
import os
import time
from datetime import date
from pathlib import Path

import httpx
from dotenv import load_dotenv

ROOT = Path(__file__).parent
load_dotenv(ROOT / ".env")

API_URL = "https://openrouter.ai/api/v1/chat/completions"
CACHE_DIR = ROOT / ".cache"
USAGE_FILE = ROOT / "usage.json"
DAILY_LIMIT = 50
MINUTE_LIMIT = 20
_recent_calls: list[float] = []


class LLMError(Exception):
    pass


def is_mock() -> bool:
    return os.getenv("MOCK", "1").strip() == "1"


def model() -> str:
    return os.getenv("MODEL", "").strip()


def vision_model() -> str:
    return os.getenv("VISION_MODEL", "").strip()


# ---------- daily counter ----------
def calls_today() -> int:
    try:
        data = json.loads(USAGE_FILE.read_text(encoding="utf-8"))
        return data["count"] if data.get("date") == date.today().isoformat() else 0
    except Exception:
        return 0


def _increment():
    USAGE_FILE.write_text(
        json.dumps({"date": date.today().isoformat(), "count": calls_today() + 1}),
        encoding="utf-8",
    )


# ---------- cache ----------
def _key(model_id: str, messages: list) -> str:
    raw = json.dumps({"model": model_id, "messages": messages}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def is_cached(model_id: str, messages: list) -> bool:
    return (CACHE_DIR / f"{_key(model_id, messages)}.json").exists()


def cache_get(model_id: str, payload) -> dict | None:
    path = CACHE_DIR / f"{_key(model_id, payload)}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def cache_put(model_id: str, payload, value: dict):
    CACHE_DIR.mkdir(exist_ok=True)
    (CACHE_DIR / f"{_key(model_id, payload)}.json").write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


def reserve_call():
    """Check the daily/minute budget and count one real call. Used by every real request,
    including the teammate's solution_parser. Failed calls may count too, so count before sending."""
    if calls_today() >= DAILY_LIMIT:
        raise LLMError(f"Limite quotidienne atteinte ({DAILY_LIMIT} appels). Réessaie demain.")
    now = time.time()
    _recent_calls[:] = [t for t in _recent_calls if now - t < 60]
    if len(_recent_calls) >= MINUTE_LIMIT:
        raise LLMError("Trop d'appels cette minute. Attends un peu avant de réessayer.")
    _recent_calls.append(now)
    _increment()


# ---------- mock ----------
def _mock(messages: list) -> str:
    has_system = any(m["role"] == "system" for m in messages)
    if not has_system:
        return "[MOCK baseline] Ton erreur semble être à la ligne 2. Voici la solution corrigée complète : ..."
    user = messages[-1]["content"]
    n = sum(1 for line in user.splitlines() if line.startswith("L") and ":" in line[:5])
    ligne = min(2, n) if n else None
    return "```json\n" + json.dumps({
        "verifications": [{"ligne": 1, "correcte": True, "raison": "mock"}],
        "verdict": "erreur" if ligne else "incertain",
        "ligne_erreur": ligne,
        "explication": "[MOCK] Réponse factice. Le passage de la ligne précédente à cette ligne ne conserve pas l'égalité.",
        "indice": "[MOCK] Refais ce passage en développant les deux membres séparément.",
        "avertissement": None,
    }, ensure_ascii=False) + "\n```"


# ---------- main call ----------
def chat(messages: list, model_id: str | None = None) -> dict:
    """Return {"text", "cached", "mock"}. Raises LLMError with a French message."""
    if is_mock():
        return {"text": _mock(messages), "cached": False, "mock": True}

    model_id = model_id or model()
    if not model_id:
        raise LLMError("Aucun modèle configuré (MODEL dans .env).")
    key = os.getenv("OPENROUTER_API_KEY", "").strip()
    if not key:
        raise LLMError("Clé API manquante (OPENROUTER_API_KEY dans .env).")

    path = CACHE_DIR / f"{_key(model_id, messages)}.json"
    if path.exists():
        return {"text": json.loads(path.read_text(encoding="utf-8"))["text"], "cached": True, "mock": False}

    reserve_call()
    try:
        r = httpx.post(
            API_URL,
            headers={"Authorization": f"Bearer {key}"},
            json={"model": model_id, "messages": messages, "temperature": 0},
            timeout=90,
        )
    except httpx.HTTPError as e:
        raise LLMError(f"Erreur réseau : {type(e).__name__}. Aucun nouvel essai automatique.")
    if r.status_code != 200:
        msg = "Limite de requêtes atteinte côté API." if r.status_code == 429 else r.text[:200]
        raise LLMError(f"Erreur API ({r.status_code}) : {msg}")
    try:
        text = r.json()["choices"][0]["message"]["content"] or ""
    except Exception:
        raise LLMError("Réponse de l'API illisible.")
    if not text.strip():
        raise LLMError("Réponse vide du modèle.")

    CACHE_DIR.mkdir(exist_ok=True)
    path.write_text(json.dumps({"model": model_id, "text": text}, ensure_ascii=False), encoding="utf-8")
    return {"text": text, "cached": False, "mock": False}


def extract_json(text: str) -> dict:
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        raise LLMError("Le modèle n'a pas renvoyé de JSON.")
    try:
        return json.loads(text[start:end + 1])
    except json.JSONDecodeError:
        raise LLMError("JSON du modèle invalide.")
