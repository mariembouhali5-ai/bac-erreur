# Merge notes: `core/` work merged into `main`

The `core/` + `eval/` work (built in a separate folder) was merged into `main` with `--allow-unrelated-histories`.
Rule used: **where both sides had the same file, our version was kept.** Everything below was overwritten and needs a look.

## Conflicts (our version kept, theirs dropped)

### 1. `.gitignore`
Their version had these lines, which are **no longer ignored**:

```
usage.json
results.csv
```

**Risk:** `app.py` / `eval.py` runtime files `usage.json` and `results.csv` can now be committed by accident.
**Suggested fix:** add those two lines back to `.gitignore`.

### 2. `.env.example`
Their version had:

```
OPENROUTER_API_KEY=
MODEL=
VISION_MODEL=
MOCK=1
```

Ours lists `LLM_PROVIDER`, `GEMINI_*`, `OPENROUTER_*`, `CLAUDE_*`, `LLM_TIMEOUT`, `CACHE_ONLY` and others for `core/`.
**Risk:** `MODEL`, `VISION_MODEL` and `MOCK` (read by the root `app.py` / `llm.py`) are no longer documented there. `OPENROUTER_API_KEY` is still listed.
**Suggested fix:** add those three back to `.env.example`. They don't clash with ours.

## Not conflicts, but worth knowing

- **Two parallel implementations now exist side by side:**
  - the root `app.py`, `llm.py`, `prompts.py` and `eval.py`;
  - ours, `core/` and `eval/run_eval.py`.

  No paths collide, so nothing is broken, and they aren't wired together. Pick one to keep for `/api/analyze`.
- **`chapters/limits_derivatives.md` vs `core/chapter_config.json`:** two separate chapter configs. Ours is marked `"VERIFIED": false`.
- **`photos/parse_samples/report.html`:** the "gemini" column came from `core/`'s Gemini provider (`gemini-3.5-flash-lite`), **not** from `solution_parser/`, because `solution_parser` wasn't available when that ran.
- **Tests after the merge:** `core/test_core.py` 13 passed, `solution_parser/test_parser.py` 11 passed.
- **Left out on purpose (ignored):**
  - `.env` (API keys), `.venv/` and `.cache/`;
  - `docs/*.pdf`, the teacher's worksheet.
- **Included with the owner's consent:**
  - the two student photos in `docs/`;
  - the sample images in `photos/parse_samples/`.
