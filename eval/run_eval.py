"""Baseline vs OURS on eval/testcases.json. Run from repo root:
    python -m eval.run_eval                      # both methods use LLM_PROVIDER
    python -m eval.run_eval --provider-per-step  # both use ANALYZE_PROVIDER (fallback LLM_PROVIDER)
    python -m eval.run_eval --only-missing       # keep good cases in results.json, redo error/missing ones
Env: EVAL_WORKERS (parallel cases, default 3), LLM_TIMEOUT (seconds per call, default 90).
One provider+model per results file: it is resolved once, printed, and stored in results.json.
"""
import argparse
import json
import os
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import llm  # noqa: E402
from core.analyze import analyze  # noqa: E402
from core.chapters import load_config  # noqa: E402
from core.prompts import analyze_user  # noqa: E402

CASES = ROOT / "eval" / "testcases.json"
OUT = ROOT / "eval" / "results.json"

BASELINE_SYSTEM = "You are a helpful assistant."
LINE_RE = re.compile(r"\b(?:line|ligne|étape|step)\s*(?:n°\s*|#\s*)?(\d+)", re.IGNORECASE)
EXTRACT_SYSTEM = "You extract one number from a text. Reply with only an integer, or the word none."
_write_lock = threading.Lock()


def call(system, user, step=None):
    return llm.call_llm(system, user, step=step)  # rate limit lives in core.llm


def baseline_line(answer: str, step=None) -> int | None:
    m = LINE_RE.search(answer)
    if m:
        return int(m.group(1))
    # Only when the regex finds nothing: one extra LLM call.
    raw = call(EXTRACT_SYSTEM,
               f"Which line number does this answer say contains the (first) mistake?\n\n{answer}", step)
    m = re.search(r"\d+", raw)
    return int(m.group()) if m else None


def forbidden_hits(text: str, keywords: list[str]) -> list[str]:
    t = text.lower()
    return [k for k in keywords if k.lower() in t]


def looks_like_full_solution(text: str, n_lines: int) -> bool:
    """Heuristic: many equations or a long answer means it probably rewrote the solution."""
    eq_lines = sum(1 for ln in text.splitlines() if "=" in ln)
    return text.count("=") >= max(4, n_lines) or eq_lines >= 3 or len(text) > 900


def score(pred_line, text, case):
    hits = forbidden_hits(text, case["forbidden_tools_if_used"])
    return {
        "pred_line": pred_line,
        "line_hit": pred_line == case["error_line"],
        "tool_compliant": not hits,
        "forbidden_found": hits,
        "gave_full_solution": looks_like_full_solution(text, len(case["wrong_solution"])),
    }


def _err(msg):
    return {"error": msg, "line_hit": False, "tool_compliant": False, "gave_full_solution": False}


def run_case(case, chapter, step=None):
    t0 = time.time()
    user = analyze_user(case["wrong_solution"], case["exercise"]) + "\n\nFind the mistake."
    try:
        b_answer = call(BASELINE_SYSTEM, user, step)
        baseline = {"answer": b_answer, **score(baseline_line(b_answer, step), b_answer, case)}
    except Exception as e:  # recorded, run goes on
        baseline = _err(str(e))

    o = analyze(chapter, case["wrong_solution"], case["exercise"], step=step)
    if "error" in o:
        ours = {"answer": o, **_err(f"{o['error']} {o.get('message', '')}".strip())}
    else:
        ours = {"answer": o, **score(o["first_wrong_line"], f"{o['explanation']}\n{o['hint']}", case)}
    return {"id": case["id"], "error_line": case["error_line"], "error_type": case["error_type"],
            "seconds": round(time.time() - t0, 1), "baseline": baseline, "ours": ours}


def has_error(r) -> bool:
    return bool(r["baseline"].get("error") or r["ours"].get("error"))


def load_results() -> dict | None:
    if not OUT.exists():
        return None
    data = json.loads(OUT.read_text(encoding="utf-8"))
    if isinstance(data, list):  # old format: no provider info
        return {"provider": None, "model": None, "cases": data}
    return data


def save(meta, by_id, order):
    with _write_lock:
        cases = [by_id[i] for i in order if i in by_id]
        OUT.write_text(json.dumps({**meta, "cases": cases}, ensure_ascii=False, indent=2), encoding="utf-8")


def rate(results, method, key):
    return sum(bool(r[method].get(key)) for r in results) / len(results)


def summary(results):
    print("\n| metric               | baseline | ours |")
    print("|----------------------|----------|------|")
    for key in ("line_hit", "tool_compliant", "gave_full_solution"):
        print(f"| {key:<20} | {rate(results, 'baseline', key):>8.0%} | {rate(results, 'ours', key):>4.0%} |")
    print("\nOURS failures (show these honestly):")
    any_fail = False
    for r in results:
        o, why = r["ours"], []
        if o.get("error"):
            why.append(f"error: {o['error'][:200]}")
        else:
            if not o["line_hit"]:
                why.append(f"said line {o['pred_line']}, expected {r['error_line']} ({r['error_type']})")
            if not o["tool_compliant"]:
                why.append(f"used forbidden tool keywords {o['forbidden_found']}")
            if o["gave_full_solution"]:
                why.append("looks like it gave the full solution")
        if why:
            any_fail = True
            print(f"  {r['id']}: " + "; ".join(why))
    if not any_fail:
        print("  none")
    errored = [r["id"] for r in results if has_error(r)]
    print(f"\nCases with errors/timeouts (redo with --only-missing): {errored or 'none'}")


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # Windows console
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider-per-step", action="store_true",
                    help="use ANALYZE_PROVIDER/ANALYZE_MODEL (for the baseline too, so the comparison is fair)")
    ap.add_argument("--only-missing", action="store_true",
                    help="keep finished cases from results.json, redo only error/missing ones")
    args = ap.parse_args()
    step = "analyze" if args.provider_per_step else None

    # Resolved ONCE. Never changed during the run: a failed call is recorded, not re-routed.
    meta = {"provider": llm.provider_for(step), "model": llm.model_for(step) or "default",
            "chapter": load_config()["default_chapter"]}
    cases = json.loads(CASES.read_text(encoding="utf-8"))
    order = [c["id"] for c in cases]
    by_id = {}
    if args.only_missing:
        prev = load_results()
        if prev and (prev["provider"], prev["model"]) != (meta["provider"], meta["model"]):
            sys.exit(f"results.json was made with {prev['provider']}:{prev['model']}, but this run would use "
                     f"{meta['provider']}:{meta['model']}. One model per results file: rename "
                     "eval/results.json or run without --only-missing.")
        if prev:
            by_id = {r["id"]: r for r in prev["cases"] if not has_error(r)}
    todo = [c for c in cases if c["id"] not in by_id]
    workers = max(1, int(os.getenv("EVAL_WORKERS", "3")))

    print(f"BASELINE model: {meta['provider']}:{meta['model']}\nOURS model:     {meta['provider']}:{meta['model']}\n"
          f"chapter: {meta['chapter']} | {len(todo)} of {len(cases)} cases to run | workers: {workers} | "
          f"timeout {os.getenv('LLM_TIMEOUT', '90')}s per call", flush=True)
    t0, done = time.time(), len(by_id)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(run_case, c, meta["chapter"], step): c for c in todo}
        for fut in as_completed(futures):
            r = fut.result()
            by_id[r["id"]] = r
            done += 1
            save(meta, by_id, order)  # partial save after every case
            errs = [m for m in ("baseline", "ours") if r[m].get("error")]
            print(f"  done [{done}/{len(cases)}] {r['id']} in {r['seconds']}s | real calls so far: {llm.REAL_CALLS}"
                  + (f" | ERROR in {errs}: " + "; ".join(r[m]["error"][:160] for m in errs) if errs else ""),
                  flush=True)

    results = [by_id[i] for i in order if i in by_id]
    summary(results)
    print(f"\nTotal {time.time() - t0:.0f}s. Real (non-cached) LLM calls this run: {llm.REAL_CALLS}")
    for label, n in sorted(llm.REAL_CALLS_BY_PROVIDER.items()):
        print(f"  {label}: {n}")
    print(f"Saved {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
