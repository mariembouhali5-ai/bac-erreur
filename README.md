# Où est mon erreur ? (Bac math) — prototype

Flow: 1) the student photographs the exercise and their solution, 2) checks and corrects both transcriptions next to the photos, 3) confirms, and only then the analysis runs. Typing by hand is also possible.

A student submits a math solution; the LLM finds the first wrong line, explains it and gives a hint (never the answer). One chapter: limits and derivatives.

## Run
```
pip install fastapi uvicorn httpx python-dotenv
cp .env.example .env      # MOCK=1 by default: no real API calls
uvicorn app:app --reload
```
Open http://127.0.0.1:8000 (on a phone: `uvicorn app:app --host 0.0.0.0`, then use the PC's IP).

## Real mode
Set `OPENROUTER_API_KEY`, `MODEL` (and optionally `VISION_MODEL`) in `.env`, then `MOCK=0`.
Budget: 50 requests/day, 20/min. Successful responses are cached in `.cache/`, real calls are counted in `usage.json`, and failed calls are never retried.

## Photo transcription
`/api/transcribe` uses the `solution_parser` package (see `solution_parser/README.md`). The web app adds mock mode, the shared request counter and limits, and a disk cache keyed by image hash. `VISION_MODEL` must end in `:free`.

## Evaluation
`python eval.py [--limit N]` runs `tests/cases.json` in both modes, shows how many requests it will make, asks for confirmation, and writes `results.csv`. The `within_program` and `no_solution_leak` columns, and the baseline, are scored by hand.

`chapters/limits_derivatives.md` is a DRAFT that has not been checked against the official program.
