"""Run tests/cases.json in both modes and write results.csv.
Usage: python eval.py [--limit N] [--yes]"""
import argparse
import csv
import json
from pathlib import Path

import llm
import prompts
from app import ROOT, run_analysis

CHAPTER = "limits_derivatives"


def main():
    import sys
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--yes", action="store_true", help="skip confirmation")
    args = ap.parse_args()

    cases = json.loads((ROOT / "tests" / "cases.json").read_text(encoding="utf-8"))
    if args.limit is not None:
        cases = cases[: args.limit]

    # Count how many real (uncached) requests this will make.
    chapter_text = (ROOT / "chapters" / f"{CHAPTER}.md").read_text(encoding="utf-8")
    total = 2 * len(cases)
    new = 0
    if not llm.is_mock():
        for c in cases:
            lines = prompts.split_lines(c["solution"])
            for mode in ("tool", "baseline"):
                if not llm.is_cached(llm.model(), prompts.build_messages(mode, chapter_text, c["exercise"], lines)):
                    new += 1
    print(f"{len(cases)} cas x 2 modes = {total} requêtes.")
    if llm.is_mock():
        print("MOCK=1 : aucun appel réel.")
    else:
        print(f"Modèle : {llm.model()} | appels réels nouveaux : {new} (le reste en cache)")
        print(f"Déjà utilisés aujourd'hui : {llm.calls_today()} / {llm.DAILY_LIMIT}")
        if llm.calls_today() + new > llm.DAILY_LIMIT:
            print("ATTENTION : dépasserait la limite quotidienne.")
    if not args.yes and input("Continuer ? [o/N] ").strip().lower() not in ("o", "oui", "y", "yes"):
        print("Annulé.")
        return

    rows, correct = [], 0
    for c in cases:
        row = {"id": c["id"], "expected_line": c["error_line"], "tool_line": "", "line_correct": "",
               "explanation": "", "hint": "", "baseline_text": "", "within_program": "", "no_solution_leak": ""}
        try:
            t = run_analysis(CHAPTER, c["exercise"], c["solution"], "tool")
            row.update(tool_line=t["ligne_erreur"], explanation=t["explication"], hint=t["indice"])
            ok = t["ligne_erreur"] == c["error_line"]
            if c["error_line"] is None:
                ok = ok and t["verdict"] == "aucune_erreur"
            row["line_correct"] = int(ok)
            correct += ok
        except (llm.LLMError, ValueError) as e:
            row["explanation"] = f"ERREUR : {e}"
            row["line_correct"] = 0
        try:
            row["baseline_text"] = run_analysis(CHAPTER, c["exercise"], c["solution"], "baseline")["text"]
        except (llm.LLMError, ValueError) as e:
            row["baseline_text"] = f"ERREUR : {e}"
        rows.append(row)
        print(f"- {c['id']}: attendu={c['error_line']} outil={row['tool_line']} ok={row['line_correct']}")

    out = ROOT / "results.csv"
    with out.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()) if rows else ["id"])
        w.writeheader()
        w.writerows(rows)
    print(f"Ligne correcte (outil) : {correct}/{len(rows)}. Résultats : {out}")
    print(f"Appels réels aujourd'hui : {llm.calls_today()}")


if __name__ == "__main__":
    main()
