# API

Run: `uvicorn core.api:app --reload --port 8000` (set `LLM_PROVIDER=mock` to test with no LLM calls).
Both endpoints always return HTTP 200 JSON. On failure, the body has an `"error"` key instead of raising.

## Providers (env vars, see `.env.example`)

| step | provider | OpenRouter model | OpenRouter key |
| --- | --- | --- | --- |
| `/transcribe` | `TRANSCRIBE_PROVIDER` | `TRANSCRIBE_MODEL` | `TRANSCRIBE_OPENROUTER_API_KEY` |
| `/analyze` | `ANALYZE_PROVIDER` | `ANALYZE_MODEL` | `ANALYZE_OPENROUTER_API_KEY` |
| fallback when unset | `LLM_PROVIDER` | `OPENROUTER_MODEL` | `OPENROUTER_API_KEY` |

Providers: `claude_code`, `openrouter`, `gemini` or `mock`. Gemini uses `GEMINI_API_KEY` (per step: `TRANSCRIBE_GEMINI_API_KEY`, `ANALYZE_GEMINI_API_KEY`) and `GEMINI_MODEL` (default `gemini-3.8-flash`). The per-step `*_MODEL` variables apply to Gemini too. Example: `TRANSCRIBE_PROVIDER=openrouter` (vision model) with `ANALYZE_PROVIDER=claude_code`.

### Offline demo mode

Set `CACHE_ONLY=1`. Answers then come only from `.cache/`, no request is ever sent, and nothing can hang. Input that was never seen before returns:

```json
{"error": "not_cached", "message": "Pas de réponse en cache pour cette entrée (mode hors ligne CACHE_ONLY=1). Aucune requête envoyée."}
```

The UI should show `message` to the user. `/transcribe` returns the same thing, plus `"lines": []`. Each call times out after `LLM_TIMEOUT` seconds (default 90) and is not retried.

## POST /transcribe

Multipart form with one field, `image` (jpg/png).

```bash
curl -X POST http://localhost:8000/transcribe -F "image=@photo.jpg"
```

```json
{"lines": ["f(x) = x^2 + 3x", "f'(x) = 2x + 3", "f'(1) = 4"]}
```

Unreadable parts appear as `[?]`. Error example: `{"error": "invalid_model_output", "raw": "...", "lines": []}`

## POST /analyze

JSON body. `chapter` is optional (it defaults to the chapter set in `core/chapter_config.json`). `exercise` is optional too, but it improves accuracy.

```bash
curl -X POST http://localhost:8000/analyze -H "Content-Type: application/json" -d '{
  "chapter": "Limits and derivatives",
  "exercise": "Calculer la dérivée de f(x) = x^2 + 3x puis f'"'"'(1).",
  "lines": ["f(x) = x^2 + 3x", "f'"'"'(x) = 2x + 3", "f'"'"'(1) = 4"]
}'
```

```json
{
  "first_wrong_line": 3,
  "explanation": "Le calcul de f'(1) contient une erreur d'addition.",
  "hint": "Remplace x par 1 dans 2x + 3 et refais l'addition.",
  "tools_used": ["dérivée d'un polynôme"],
  "is_correct": false
}
```

- `first_wrong_line` is 1-based, and `null` when `is_correct` is `true`.
- The output language comes from the env var `OUTPUT_LANGUAGE` (default `French`).
- Error examples: `{"error": "Unknown chapter 'X'. Available: [...]"}`, `{"error": "no_lines"}`, `{"error": "llm_call_failed: ..."}`
