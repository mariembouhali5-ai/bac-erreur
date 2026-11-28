# Handwritten solution parser

From the repository root, import the two standard-library functions:

```python
from solution_parser import parse_image, parse_text

typed = parse_text("(x+2)^2=x^2+4\nx^2+4=0")
# With the API key configured:
result = parse_image(upload_bytes, "image/jpeg")
```

Both functions return a JSON-serializable dictionary:

```json
{"steps":[{"id":1,"latex":"(x+2)^2=x^2+4"},{"id":2,"latex":"x^2+4=0"}],"warnings":[]}
```

Typed mode preserves each nonblank line verbatim and works offline. Image mode uploads one JPEG, PNG or WebP (up to 10 MiB) to OpenRouter. The prompt asks for literal transcription and marks unreadable spans with `\text{[unreadable]}`. Validation checks step IDs, order and field types. Recognition can still misread a symbol or silently correct a mistake. Review warnings before passing steps to analysis. The existing analyzer accepts a solution string, so a caller can join the reviewed steps with `"\n".join(step["latex"] for step in result["steps"])`.

## CLI

Run from the repository root with Python 3.10+. Use your existing environment or copy the parser template once:

```sh
cp -n solution_parser/.env.example solution_parser/.env
# Set OPENROUTER_API_KEY in the local file.
set -a
. ./solution_parser/.env
set +a
python3 -m solution_parser.cli --check-model
python3 -m solution_parser.cli --free-tier-confirmed solution.jpg > parsed.json
python3 -m unittest discover -v
```

The model check reads the authenticated catalog and checks for image input and structured output support. Set `VISION_MODEL` to select a different compatible `:free` variant. Requests cap input and output token prices at zero. Free endpoints can be unavailable or rate-limited. The default model is listed in the [OpenRouter catalog](https://openrouter.ai/api/v1/models).

The CLI prints JSON to stdout for image requests, and round-trip time and diagnostics to stderr. Empty results have a warning and exit status 1. The module makes one attempt with a 60-second socket timeout. An explicit `MOCK=1` disables image uploads. The parser operates independently of the web app's disk cache and usage counter.
