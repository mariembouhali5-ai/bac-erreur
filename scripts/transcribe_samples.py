"""Run the product's transcription prompt+provider on every image in photos/parse_samples/, then build an HTML report.

    python scripts/transcribe_samples.py run --label claude_code    # provider from TRANSCRIBE_PROVIDER / LLM_PROVIDER
    python scripts/transcribe_samples.py run --label gemini
    python scripts/transcribe_samples.py report

One call per image, no retries: the JSON re-ask of transcribe() is skipped and LLM_HTTP_RETRIES is forced to 0.
The raw model output is stored untouched in results_<label>.json. Nothing is post-processed.
"""
import argparse
import base64
import html
import json
import os
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["LLM_HTTP_RETRIES"] = "0"

from core import llm  # noqa: E402
from core.parsing import parse_json  # noqa: E402
from core.transcribe import TRANSCRIBE_SYSTEM, TRANSCRIBE_USER  # noqa: E402

DIR = ROOT / "photos" / "parse_samples"
IMAGES = sorted(p for p in DIR.iterdir() if p.suffix.lower() in (".png", ".jpg", ".jpeg"))


def run(label: str):
    meta = {"label": label, "provider": llm.provider_for("transcribe"), "model": llm.model_for("transcribe") or "default"}
    print(f"[{label}] provider: {meta['provider']}:{meta['model']} | {len(IMAGES)} images", flush=True)
    items = {}
    for img in IMAGES:
        before, t0, err, raw = llm.REAL_CALLS, time.time(), None, None
        try:
            raw = llm.call_llm(TRANSCRIBE_SYSTEM, TRANSCRIBE_USER, str(img), step="transcribe")
        except Exception as e:  # recorded, no retry
            err = str(e)
        dt = round(time.time() - t0, 1)
        obj = parse_json(raw) if raw is not None else None
        lines = obj.get("lines") if isinstance(obj, dict) and isinstance(obj.get("lines"), list) else None
        items[img.name] = {"raw": raw, "lines": lines, "valid_json_lines": lines is not None, "seconds": dt,
                           "cached": err is None and llm.REAL_CALLS == before, "error": err}
        print(f"[{label}] {img.name}: " + (f"ERROR {err[:150]}" if err else f"{len(lines) if lines is not None else 'no JSON'} lines, {dt}s"
              + (" (cache)" if items[img.name]["cached"] else "")), flush=True)
        (DIR / f"results_{label}.json").write_text(json.dumps({"meta": meta, "items": items}, ensure_ascii=False, indent=1),
                                                   encoding="utf-8")
    print(f"[{label}] real calls: {llm.REAL_CALLS}", flush=True)


CSS = """
:root{--bg:#fff;--fg:#1d1d1f;--mut:#666;--bd:#ddd;--empty:#fde2e2;--rep:#fff3c4;--long:#dbeafe}
body{background:var(--bg);color:var(--fg);font:14px/1.45 system-ui,sans-serif;margin:0;padding:16px 24px}
h1{font-size:20px} h2{font-size:17px;margin-top:40px;border-top:2px solid var(--bd);padding-top:16px}
.row{display:flex;gap:16px;align-items:flex-start;flex-wrap:wrap}
.img img{width:900px;max-width:100%;border:1px solid var(--bd)}
.col{flex:1 1 340px;min-width:300px;border:1px solid var(--bd);border-radius:6px;padding:8px;overflow-x:auto}
.col h3{margin:0 0 6px;font-size:14px}
table.lines{border-collapse:collapse;font:13px/1.4 ui-monospace,Consolas,monospace;width:100%}
table.lines td{border-bottom:1px solid #eee;padding:2px 4px;vertical-align:top;white-space:pre-wrap;word-break:break-word}
td.n{color:var(--mut);text-align:right;width:2.5em;user-select:none}
tr.empty td{background:var(--empty)} tr.rep td{background:var(--rep)} tr.long td{background:var(--long)}
.stats{color:var(--mut);margin-top:6px;font-size:12px} .err{color:#b00020;white-space:pre-wrap;font-size:12px}
.legend span{padding:1px 6px;margin-right:6px;border-radius:3px} details{margin-top:6px;font-size:12px}
details pre{white-space:pre-wrap;word-break:break-word;background:#f6f6f6;padding:6px}
"""


def column(label, meta, item):
    head = f"<h3>{html.escape(label)}<br><small>{html.escape(meta['provider'])}:{html.escape(meta['model'])}</small></h3>"
    if item is None:
        return f"<div class='col'>{head}<div class='err'>not run</div></div>"
    lines = item["lines"]
    rows, counts = [], Counter(lines or [])
    for i, ln in enumerate(lines or [], 1):
        s = ln if isinstance(ln, str) else json.dumps(ln, ensure_ascii=False)
        cls = "empty" if not s.strip() else "rep" if counts[ln] > 1 else "long" if len(s) > 200 else ""
        rows.append(f"<tr class='{cls}'><td class='n'>{i}</td><td>{html.escape(s)}</td></tr>")
    body = f"<table class='lines'>{''.join(rows)}</table>" if lines is not None else \
        "<div class='err'>Output was not JSON with a \"lines\" list. Raw output below.</div>"
    raw = item["raw"] or ""
    unread = raw.count("[?]")
    stats = (f"<div class='stats'>lines: {len(lines) if lines is not None else '—'} · [?] markers: {unread} · "
             f"{item['seconds']} s{' (from cache)' if item['cached'] else ''}</div>")
    err = f"<div class='err'>error: {html.escape(item['error'])}</div>" if item["error"] else ""
    rawbox = f"<details><summary>raw model output ({len(raw)} chars)</summary><pre>{html.escape(raw)}</pre></details>" if raw else ""
    return f"<div class='col'>{head}{body}{stats}{err}{rawbox}</div>"


def report():
    results = {}
    for f in sorted(DIR.glob("results_*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        results[d["meta"]["label"]] = d
    labels = sorted(results)
    toc = "".join(f"<li><a href='#{html.escape(p.stem)}'>{html.escape(p.name)}</a></li>" for p in IMAGES)
    sections = []
    for p in IMAGES:
        mime = "image/png" if p.suffix.lower() == ".png" else "image/jpeg"
        b64 = base64.b64encode(p.read_bytes()).decode()
        cols = "".join(column(lb, results[lb]["meta"], results[lb]["items"].get(p.name)) for lb in labels)
        sections.append(f"<h2 id='{html.escape(p.stem)}'>{html.escape(p.name)}</h2><div class='row'>"
                        f"<div class='img'><img src='data:{mime};base64,{b64}' alt='{html.escape(p.name)}'></div>{cols}</div>")
    providers = " · ".join(f"<b>{html.escape(lb)}</b> = {html.escape(results[lb]['meta']['provider'])}:"
                           f"{html.escape(results[lb]['meta']['model'])}" for lb in labels)
    doc = (f"<!doctype html><html lang='fr'><head><meta charset='utf-8'><title>Transcription samples</title>"
           f"<style>{CSS}</style></head><body><h1>Transcription samples: raw output</h1>"
           f"<p>{providers}. Each column shows the model's <code>lines</code> exactly as returned (HTML-escaped only). "
           "One call per image, no retries.</p>"
           "<p class='legend'>Highlights (text unchanged): <span style='background:var(--empty)'>empty</span>"
           "<span style='background:var(--rep)'>repeated</span><span style='background:var(--long)'>&gt; 200 chars</span></p>"
           f"<h2 style='border:0;margin-top:16px'>Contents</h2><ol>{toc}</ol>{''.join(sections)}</body></html>")
    out = DIR / "report.html"
    out.write_text(doc, encoding="utf-8")
    print(f"report: {out}  ({out.stat().st_size / 1048576:.1f} MiB)")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["run", "report"])
    ap.add_argument("--label", default="run")
    a = ap.parse_args()
    run(a.label) if a.cmd == "run" else report()
