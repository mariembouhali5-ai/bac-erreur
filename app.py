import base64
import hashlib
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

import llm  # loads .env first, so solution_parser sees the same environment
import prompts
from solution_parser import parse_image

ROOT = Path(__file__).parent
CHAPTERS = {"limits_derivatives": "Limites et dérivées"}

app = FastAPI()


class AnalyzeIn(BaseModel):
    chapter: str
    exercise: str
    solution: str
    mode: str = "tool"


class TranscribeIn(BaseModel):
    image: str  # data URL "data:image/...;base64,..."
    kind: str = "solution"  # "exercise" | "solution"


MOCK_TRANSCRIPTS = {
    "exercise": "[MOCK] Calculer la limite de f(x) = (x² - 4)/(x - 2) quand x tend vers 2.",
    "solution": "Pour x ≠ 2, x² - 4 = (x - 2)(x + 2)\ndonc f(x) = (x - 2)(x + 2)/(x - 2)\ndonc f(x) = x - 2\ndonc lim f(x) = 2 - 2 = 0",
}


def run_analysis(chapter: str, exercise: str, solution: str, mode: str) -> dict:
    """Shared by the API and eval.py. Raises llm.LLMError or ValueError."""
    if chapter not in CHAPTERS:
        raise ValueError("Chapitre inconnu.")
    if mode not in ("tool", "baseline"):
        raise ValueError("Mode inconnu.")
    lines = prompts.split_lines(solution)
    if not exercise.strip() or not lines:
        raise ValueError("L'énoncé et la solution sont obligatoires.")
    chapter_text = (ROOT / "chapters" / f"{chapter}.md").read_text(encoding="utf-8")  # read every request
    messages = prompts.build_messages(mode, chapter_text, exercise, lines)
    res = llm.chat(messages)
    out = {"mode": mode, "lines": lines, "cached": res["cached"], "mock": res["mock"]}
    if mode == "baseline":
        out["text"] = res["text"]
        return out
    data = llm.extract_json(res["text"])
    ligne = data.get("ligne_erreur")
    if not isinstance(ligne, int) or not (1 <= ligne <= len(lines)):
        ligne = None
    out.update({  # "verifications" deliberately not forwarded
        "verdict": data.get("verdict"),
        "ligne_erreur": ligne,
        "explication": data.get("explication") or "",
        "indice": data.get("indice") or "",
        "avertissement": data.get("avertissement") or None,
    })
    return out


@app.get("/")
def index():
    return FileResponse(ROOT / "static" / "index.html")


@app.get("/api/chapters")
def chapters():
    return [{"id": k, "name": v} for k, v in CHAPTERS.items()]


@app.get("/api/status")
def status():
    return {"calls_today": llm.calls_today(), "limit": llm.DAILY_LIMIT,
            "mock": llm.is_mock(), "vision": llm.is_mock() or bool(llm.vision_model())}


@app.post("/api/analyze")
def analyze(body: AnalyzeIn):
    try:
        out = run_analysis(body.chapter, body.exercise, body.solution, body.mode)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except llm.LLMError as e:
        raise HTTPException(502, str(e))
    out["calls_today"] = llm.calls_today()
    return out


@app.post("/api/transcribe")
def transcribe(body: TranscribeIn):
    # Transcription itself is the teammate's solution_parser; this route only adds
    # mock mode, the shared request budget and the disk cache around it.
    try:
        header, b64 = body.image.split(",", 1)
        mime = header.removeprefix("data:").removesuffix(";base64")
        image_bytes = base64.b64decode(b64, validate=True)
    except Exception:
        raise HTTPException(400, "Image invalide.")
    if not mime.startswith("image/"):
        raise HTTPException(400, "Image invalide.")
    if llm.is_mock():
        return {"text": MOCK_TRANSCRIPTS.get(body.kind, MOCK_TRANSCRIPTS["solution"]),
                "warnings": [], "calls_today": llm.calls_today()}
    vm = llm.vision_model()
    if not vm:
        raise HTTPException(400, "Transcription désactivée (VISION_MODEL vide dans .env).")
    if not vm.endswith(":free"):  # solution_parser refuses other models; don't spend a call
        raise HTTPException(400, "VISION_MODEL doit être un modèle gratuit (se terminant par :free).")

    cache_payload = {"parser": "solution_parser", "image_sha256": hashlib.sha256(image_bytes).hexdigest()}
    result = llm.cache_get(vm, cache_payload)
    if result is None:
        try:
            llm.reserve_call()
        except llm.LLMError as e:
            raise HTTPException(429, str(e))
        result = parse_image(image_bytes, mime)
        if result["steps"]:  # cache successful transcriptions only
            llm.cache_put(vm, cache_payload, result)
    if not result["steps"]:
        raise HTTPException(502, "Lecture de la photo impossible : " + " ".join(result["warnings"]))
    return {"text": "\n".join(s["latex"] for s in result["steps"]),
            "warnings": result["warnings"], "calls_today": llm.calls_today()}
