"""Command-line entry point for checking Gemini and transcribing one page."""
import argparse
import json
import sys
from pathlib import Path

if __package__:
    from . import parser
else:
    import parser


def _report_time(seconds):
    print(f"Gemini round trip: {seconds:.3f} s", file=sys.stderr)


def main(argv=None):
    command = argparse.ArgumentParser(description=__doc__)
    mode = command.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check-model", action="store_true", help="fetch model metadata only")
    mode.add_argument("image", nargs="?", type=Path, help="JPEG, PNG or WebP image")
    command.add_argument("--free-tier-confirmed", action="store_true",
                         help="confirm you checked the key's project is on the Free tier")
    args = command.parse_args(argv)
    if args.check_model:
        try:
            model = parser._request(on_elapsed=_report_time)
            if not isinstance(model, dict) or not isinstance(model.get("name"), str):
                raise ValueError("Invalid Gemini model metadata.")
            methods = model.get("supportedGenerationMethods")
            if not isinstance(methods, list) or "generateContent" not in methods:
                raise ValueError(f"{model['name']} does not advertise generateContent.")
            print(f"Accessible: {model['name']} (supports generateContent).")
            return 0
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 1

    if not args.free_tier_confirmed:
        result = parser._failure("Confirm the key's project is Free in AI Studio, then pass --free-tier-confirmed.")
    else:
        try:
            with args.image.open("rb") as stream:
                data = stream.read(parser._MAX_BYTES + 1)
            types = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}
            result = parser._parse_image(data, types.get(args.image.suffix.lower()), _report_time)
        except OSError as exc:
            result = parser._failure(f"Cannot read image: {exc}")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    for warning in result["warnings"]:
        print(warning, file=sys.stderr)
    return 0 if result["steps"] else 1


if __name__ == "__main__":
    sys.exit(main())
