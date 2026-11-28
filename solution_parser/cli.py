"""Command-line entry point for checking OpenRouter and transcribing one page."""
import argparse
import json
import sys
from pathlib import Path

if __package__:
    from . import parser
else:
    import parser


def _report_time(seconds):
    print(f"OpenRouter round trip: {seconds:.3f} s", file=sys.stderr)


def main(argv=None):
    command = argparse.ArgumentParser(description=__doc__)
    mode = command.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check-model", action="store_true", help="fetch model metadata only")
    mode.add_argument("image", nargs="?", type=Path, help="JPEG, PNG or WebP image")
    command.add_argument("--free-tier-confirmed", action="store_true",
                         help="confirm sending this image to the configured free model")
    args = command.parse_args(argv)
    if args.check_model:
        try:
            model_id = parser._model_id()
            catalog = parser._request(on_elapsed=_report_time)
            entries = catalog.get("data") if isinstance(catalog, dict) else None
            if not isinstance(entries, list):
                raise ValueError("Invalid OpenRouter model catalog.")
            for model in entries:
                if not isinstance(model, dict) or model.get("id") != model_id:
                    continue
                architecture = model.get("architecture") or {}
                if "image" not in architecture.get("input_modalities", []):
                    raise ValueError(f"{model_id} does not advertise image input.")
                if "structured_outputs" not in model.get("supported_parameters", []):
                    raise ValueError(f"{model_id} does not advertise structured outputs.")
                break
            else:
                raise ValueError(f"{model_id} is unavailable in this key's model catalog.")
            print(f"Listed: {model_id} (supports images and structured outputs).")
            return 0
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 1

    if not args.free_tier_confirmed:
        result = parser._failure("Pass --free-tier-confirmed to send the image to the configured free model.")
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
