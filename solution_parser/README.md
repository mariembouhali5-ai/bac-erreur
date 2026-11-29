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

Typed mode preserves each nonblank line verbatim and works offline. Image mode uploads one JPEG, PNG or WebP (up to 10 MiB) to Google Gemini. The prompt asks for literal transcription and marks unreadable spans with `\text{[unreadable]}`. Validation checks step IDs, order and field types. Recognition can still misread a symbol or silently correct a mistake. Review warnings before passing steps to analysis. The existing analyzer accepts a solution string, so a caller can join the reviewed steps with `"\n".join(step["latex"] for step in result["steps"])`.

## CLI

Run from the repository root with Python 3.10+. Use your existing environment or copy the parser template once:

```sh
(umask 077 && cp -n solution_parser/.env.example solution_parser/.env)
# Open solution_parser/.env in a local editor and fill in GEMINI_API_KEY.
# Verify the key's project is on the Free tier in Google AI Studio.
set -a
. ./solution_parser/.env
set +a
python3 -m solution_parser.cli --check-model
python3 -m solution_parser.cli --free-tier-confirmed solution.jpg > parsed.json
python3 -m unittest discover -v
```

Keep the key in the ignored local file or your deployment's secret store. Keep billing disabled on the project. The metadata check can confirm model access, but only the project's billing settings establish its tier. [Google AI Studio projects](https://aistudio.google.com/projects)

The default is `gemini-3.6-flash`. Set `GEMINI_MODEL=gemini-3.5-flash-lite` to select Flash Lite. The team reports free quotas of 20 and 500 requests/day respectively. The parser accepts these two model IDs, performs one request per image with a 60-second socket timeout, and reports quota errors as warnings without retrying or switching models. With `MOCK=1`, image uploads are disabled. The CLI prints timing and diagnostics to stderr and the parser JSON to stdout. Empty transcriptions exit with status 1.

## Web app integration

The parser reads the process environment. Export the Gemini settings before starting the app or provide them using its existing environment loader. The current web route in `app.py` still gates transcription on an OpenRouter-style `VISION_MODEL` ending in `:free` and uses that value in its cache key. For end-to-end Gemini support, the route owner needs to update this check, cache identity and vision status to use the effective Gemini model. Use the module or CLI directly to validate the parser in the meantime.
