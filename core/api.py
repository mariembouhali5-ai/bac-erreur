"""FastAPI routes. Teammates can mount `router` in their own app, or run this app directly:
    uvicorn core.api:app --reload --port 8000
"""
import os
import shutil
import tempfile
from pathlib import Path

from fastapi import APIRouter, FastAPI, File, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from core.analyze import analyze
from core.transcribe import transcribe

router = APIRouter()


class AnalyzeRequest(BaseModel):
    chapter: str | None = None
    lines: list[str]
    exercise: str | None = None


@router.post("/transcribe")
def transcribe_endpoint(image: UploadFile = File(...)):
    suffix = Path(image.filename or "img.jpg").suffix or ".jpg"
    fd, tmp = tempfile.mkstemp(suffix=suffix)
    try:
        with os.fdopen(fd, "wb") as f:
            shutil.copyfileobj(image.file, f)
        return transcribe(tmp)
    finally:
        os.remove(tmp)


@router.post("/analyze")
def analyze_endpoint(req: AnalyzeRequest):
    return analyze(req.chapter, req.lines, req.exercise)


app = FastAPI(title="Where did I go wrong?")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
app.include_router(router)
