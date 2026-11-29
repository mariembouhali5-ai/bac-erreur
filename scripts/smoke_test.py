"""One real call per step, timed. Ignores the cache for reading (NO_CACHE=1) but still saves the answer.

    python scripts/smoke_test.py                 # analyze only (eval test case 1)
    python scripts/smoke_test.py photo.jpg       # + transcribe that image
Uses ANALYZE_PROVIDER / TRANSCRIBE_PROVIDER (fallback LLM_PROVIDER), like the API.
"""
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["NO_CACHE"] = "1"
os.environ.pop("CACHE_ONLY", None)

from core import llm  # noqa: E402
from core.analyze import analyze  # noqa: E402
from core.transcribe import transcribe  # noqa: E402


def run(name, step, fn):
    print(f"{name}: {llm.provider_for(step)}:{llm.model_for(step) or 'default'} ...", flush=True)
    t = time.time()
    out = fn()
    dt = time.time() - t
    if "error" in out:
        print(f"  FAIL after {dt:.1f}s: {out['error']} {out.get('message', '')} {out.get('raw', '')[:300]}")
        return False
    print(f"  OK in {dt:.1f}s: {json.dumps(out, ensure_ascii=False)[:300]}")
    return True


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    case = json.loads((ROOT / "eval" / "testcases.json").read_text(encoding="utf-8"))[0]
    ok = run("analyze", "analyze", lambda: analyze(None, case["wrong_solution"], case["exercise"]))
    if ok:
        print(f"  expected first_wrong_line = {case['error_line']}")
    if len(sys.argv) > 1:
        ok = run("transcribe", "transcribe", lambda: transcribe(sys.argv[1])) and ok
    print(f"real calls: {llm.REAL_CALLS}")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
