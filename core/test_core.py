import io
import json
import os

os.environ["LLM_PROVIDER"] = "mock"

from fastapi.testclient import TestClient  # noqa: E402

from core.analyze import analyze  # noqa: E402
from core.api import app  # noqa: E402
from core.chapters import get_chapter, load_config  # noqa: E402
from core.parsing import parse_json, strip_fences  # noqa: E402
from core.transcribe import transcribe  # noqa: E402

ANALYSIS_KEYS = {"first_wrong_line", "explanation", "hint", "tools_used", "is_correct"}
client = TestClient(app)


def test_strip_fences():
    assert strip_fences('```json\n{"a": 1}\n```') == '{"a": 1}'
    assert strip_fences('```\n{"a": 1}```') == '{"a": 1}'


def test_parse_json():
    assert parse_json('{"lines": ["x"]}') == {"lines": ["x"]}
    assert parse_json('Sure! Here it is:\n```json\n{"a": 2}\n```') == {"a": 2}
    assert parse_json("Voici: {\"a\": 3} merci") == {"a": 3}
    assert parse_json("not json") is None


def test_chapter_config_loads():
    cfg = load_config()
    assert cfg["VERIFIED"] is False
    ch = get_chapter(cfg["default_chapter"])
    for key in ("allowed_tools", "not_yet_allowed", "common_mistakes"):
        assert isinstance(ch[key], list) and ch[key]
    assert get_chapter(None)["name"] == cfg["default_chapter"]


def test_analyze_mock_shape():
    out = analyze(None, ["a", "b", "c"])
    assert set(out) == ANALYSIS_KEYS


def test_analyze_errors_are_objects():
    assert "error" in analyze("nope", ["x"])
    assert "error" in analyze(None, [])


def test_bad_json_retry_then_error(monkeypatch):
    from core import llm
    calls = []
    monkeypatch.setattr(llm, "call_llm", lambda *a, **k: calls.append(1) or "garbage")
    out = analyze(None, ["x"])
    assert out["error"] == "invalid_model_output" and len(calls) == 2


def test_transcribe_mock(tmp_path):
    img = tmp_path / "a.jpg"
    img.write_bytes(b"fake")
    assert isinstance(transcribe(str(img))["lines"], list)


def test_endpoints_shape():
    r = client.post("/transcribe", files={"image": ("a.jpg", io.BytesIO(b"fake"), "image/jpeg")})
    assert r.status_code == 200 and isinstance(r.json()["lines"], list)
    r = client.post("/analyze", json={"chapter": "Limits and derivatives", "lines": ["x = 1"]})
    assert r.status_code == 200 and set(r.json()) == ANALYSIS_KEYS


def test_per_step_provider_fallback(monkeypatch):
    from core import llm
    for v in ("TRANSCRIBE_PROVIDER", "ANALYZE_PROVIDER", "ANALYZE_MODEL", "ANALYZE_OPENROUTER_API_KEY"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    monkeypatch.setenv("OPENROUTER_MODEL", "base/model:free")
    monkeypatch.setenv("OPENROUTER_API_KEY", "k-base")
    assert llm.provider_for("analyze") == "mock"
    monkeypatch.setenv("ANALYZE_PROVIDER", "openrouter")
    assert llm.provider_for("analyze") == "openrouter" and llm.provider_for("transcribe") == "mock"
    assert llm.provider_for(None) == "mock"
    assert llm.model_for("analyze") == "base/model:free"
    monkeypatch.setenv("ANALYZE_MODEL", "step/model:free")
    assert llm.model_for("analyze") == "step/model:free"
    assert llm._env("analyze", "OPENROUTER_API_KEY", "OPENROUTER_API_KEY") == "k-base"
    monkeypatch.setenv("ANALYZE_OPENROUTER_API_KEY", "k-step")
    assert llm._env("analyze", "OPENROUTER_API_KEY", "OPENROUTER_API_KEY") == "k-step"


def test_gemini_model_fallback(monkeypatch):
    from core import llm
    for v in ("ANALYZE_MODEL", "GEMINI_MODEL"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setenv("ANALYZE_PROVIDER", "gemini")
    assert llm.model_for("analyze") == llm.GEMINI_DEFAULT_MODEL
    monkeypatch.setenv("ANALYZE_MODEL", "gemini-x")
    assert llm.model_for("analyze") == "gemini-x"


def test_cache_only_never_calls(monkeypatch):
    from core import llm
    monkeypatch.setenv("LLM_PROVIDER", "claude_code")
    monkeypatch.setenv("CACHE_ONLY", "1")
    monkeypatch.delenv("ANALYZE_PROVIDER", raising=False)
    monkeypatch.setattr(llm, "_claude_code", lambda *a: (_ for _ in ()).throw(AssertionError("called")))
    out = analyze(None, ["unseen input 9f3a"])
    assert out["error"] == "not_cached" and "CACHE_ONLY" in out["message"]


def test_photo_test_warnings():
    from scripts.photo_test import warnings_for
    assert any("[?]" in w for w in warnings_for({"lines": ["x = 1"]}))
    assert warnings_for({"lines": ["x = [?]"]}) == []
    assert any("comment" in w for w in warnings_for({"lines": ["x = [?] (erreur ici)"]}))


def test_testcases_valid():
    path = os.path.join(os.path.dirname(__file__), "..", "eval", "testcases.json")
    cases = json.load(open(path, encoding="utf-8"))
    assert len(cases) == 10
    for c in cases:
        k = c["error_line"]
        assert c["wrong_solution"][:k - 1] == c["correct_solution"][:k - 1], c["id"]
        assert c["wrong_solution"][k - 1] != c["correct_solution"][k - 1], c["id"]
