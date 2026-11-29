"""Transcribe every image in a folder so you can compare with the handwriting by eye.

    python scripts/photo_test.py photos/            # uses TRANSCRIBE_PROVIDER (fallback LLM_PROVIDER)
    python scripts/photo_test.py photos/ --out my_output.json

Makes one real LLM call per new image (cached afterwards).
"""
import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import llm  # noqa: E402
from core.transcribe import transcribe  # noqa: E402

IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp"}
# Words a pure transcription should never contain: they suggest the model commented or corrected.
COMMENT_RE = re.compile(r"\b(corrig|erreur|error|mistake|should be|devrait|correct|faux|wrong)\w*",
                        re.IGNORECASE)


def warnings_for(result: dict) -> list[str]:
    w = []
    if result.get("error"):
        return [f"ERROR: {result['error']}"]
    lines = result["lines"]
    if not lines:
        w.append("no lines returned")
    text = "\n".join(lines)
    if "[?]" not in text:
        w.append("no [?] at all. If the photo has ANY blurry or unreadable part, the model probably "
                 "guessed or cleaned up. Check carefully.")
    if COMMENT_RE.search(text):
        w.append(f"contains comment-like words ({COMMENT_RE.search(text).group()!r}). The model may have "
                 "corrected or annotated the student's work.")
    if any(len(ln) > 200 for ln in lines):
        w.append("a very long line. Lines may have been merged.")
    return w


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("--out", default=str(ROOT / "photo_test_output.json"))
    args = ap.parse_args()

    images = sorted(p for p in Path(args.folder).iterdir() if p.suffix.lower() in IMAGE_EXT)
    if not images:
        sys.exit(f"No images ({', '.join(sorted(IMAGE_EXT))}) in {args.folder}")
    print(f"Provider: {llm.provider_for('transcribe')} {llm.model_for('transcribe')} | {len(images)} images\n")

    output = {}
    for img in images:
        result = transcribe(str(img))
        warns = warnings_for(result)
        output[img.name] = {**result, "warnings": warns}
        print(f"=== {img.name} ===")
        for i, line in enumerate(result.get("lines", []), 1):
            print(f"  {i:>2}: {line}")
        for w in warns:
            print(f"  WARNING: {w}")
        print()

    Path(args.out).write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Saved {args.out}")
    print(f"Real (non-cached) LLM calls: {llm.REAL_CALLS}")


if __name__ == "__main__":
    main()
