import base64
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

import llm
import prompts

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
    if not body.image.startswith("data:image/"):
        raise HTTPException(400, "Image invalide.")
    try:
        base64.b64decode(body.image.split(",", 1)[1], validate=True)
    except Exception:
        raise HTTPException(400, "Image invalide.")
    if llm.is_mock():
        return {"text": MOCK_TRANSCRIPTS.get(body.kind, MOCK_TRANSCRIPTS["solution"]),
                "calls_today": llm.calls_today()}
    vm = llm.vision_model()
    if not vm:
        raise HTTPException(400, "Transcription désactivée (VISION_MODEL vide dans .env).")
    messages = [{"role": "user", "content": [
        {"type": "text", "text": prompts.TRANSCRIBE},
        {"type": "image_url", "image_url": {"url": body.image}},
    ]}]
    try:
        res = llm.chat(messages, model_id=vm)
    except llm.LLMError as e:
        raise HTTPException(502, str(e))
    return {"text": res["text"], "calls_today": llm.calls_today()}
