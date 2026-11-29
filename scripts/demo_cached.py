"""Offline demo: show eval/results.json as a baseline-vs-ours table. Makes NO LLM calls.

    python scripts/demo_cached.py            # table + our hint for each case
    python scripts/demo_cached.py --short    # table only
"""
import argparse
import json
import sys
import textwrap
from pathlib import Path

RESULTS = Path(__file__).resolve().parent.parent / "eval" / "results.json"


def mark(ok) -> str:
    return "OK " if ok else "X  "


def cell(m: dict) -> str:
    if m.get("error"):
        return "ERROR".ljust(24)
    line = m.get("pred_line")
    full = " full-sol" if m.get("gave_full_solution") else ""
    return f"{mark(m['line_hit'])}L{line if line is not None else '-'} tools:{mark(m['tool_compliant'])}{full}".ljust(24)


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--short", action="store_true")
    args = ap.parse_args()
    if not RESULTS.exists():
        sys.exit("No eval/results.json yet. Run: python -m eval.run_eval")
    data = json.loads(RESULTS.read_text(encoding="utf-8"))
    if isinstance(data, list):  # old format
        data = {"provider": "?", "model": "?", "cases": data}
    results = data["cases"]
    if not results:
        sys.exit("eval/results.json has no finished cases yet.")
    print(f"Réponses en cache: {data['provider']}:{data['model']} (baseline and ours use the same model)\n")

    print(f"{'case':<28} {'err':<4} {'BASELINE':<24} {'OURS':<24}")
    print("-" * 82)
    for r in results:
        print(f"{r['id']:<28} L{r['error_line']:<3} {cell(r['baseline'])} {cell(r['ours'])}")
        o = r["ours"].get("answer")
        if not args.short and isinstance(o, dict) and "hint" in o:
            wrap = lambda t: textwrap.fill(t, 76, initial_indent="    ", subsequent_indent="    ")  # noqa: E731
            print(f"    [{r['error_type']}]")
            print(wrap("Explication : " + o["explanation"]))
            print(wrap("Indice : " + o["hint"]))
            print()

    n = len(results)
    print("-" * 82)
    for key, label in (("line_hit", "first wrong line found"), ("tool_compliant", "only allowed tools"),
                       ("gave_full_solution", "gave full solution (lower is better)")):
        b = sum(bool(r["baseline"].get(key)) for r in results)
        o = sum(bool(r["ours"].get(key)) for r in results)
        print(f"{label:<38} baseline {b}/{n}   ours {o}/{n}")


if __name__ == "__main__":
    main()
