import base64
import io
import json
import os
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.error import HTTPError

from solution_parser import cli, parser

# Single-pixel PNG. Recognition is mocked; only transport and parsing are tested.
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAAAAAA6fptVAAAACklEQVR4nGP4DwAB"
    "AQEAsTj2FAAAAABJRU5ErkJggg=="
)
WRONG = "(x+2)^2=x^2+4"


def envelope(content, finish="STOP"):
    return {"candidates": [{"finishReason": finish, "content": {"parts": [{"text": content}]}}]}


@patch.dict(os.environ, {"MOCK": "0", "GEMINI_API_KEY": "mock-key", "GEMINI_MODEL": "gemini-3.5-flash-lite"})
class ParserTests(unittest.TestCase):
    def test_image_preserves_mistakes_and_unreadable_spans(self):
        expected = {"steps": [{"id": 1, "latex": WRONG},
                              {"id": 2, "latex": r"x^2+\text{[unreadable]}=0"}],
                    "warnings": ["Unreadable content in step 2."]}
        response = envelope(json.dumps(expected))
        with patch.object(parser, "urlopen", return_value=io.BytesIO(json.dumps(response).encode())) as send:
            self.assertEqual(parser.parse_image(PNG, "image/png"), expected)
        request = send.call_args.args[0]
        self.assertTrue(request.full_url.endswith("/gemini-3.5-flash-lite:generateContent"))
        image = json.loads(request.data)["contents"][0]["parts"][0]["inlineData"]
        self.assertEqual(base64.b64decode(image["data"]), PNG)
        self.assertEqual(image["mimeType"], "image/png")

    def test_repository_mock_mode_stays_offline(self):
        with patch.dict(os.environ, {"MOCK": "1"}), patch.object(parser, "urlopen") as send:
            self.assertEqual(parser.parse_image(PNG, "image/png")["steps"], [])
            send.assert_not_called()

    def test_unapproved_model_rejected_before_upload(self):
        with patch.dict(os.environ, {"GEMINI_MODEL": "another-model"}), patch.object(parser, "urlopen") as send:
            result = parser.parse_image(PNG, "image/png")
            self.assertEqual(result["steps"], [])
            self.assertIn("GEMINI_MODEL", result["warnings"][0])
            send.assert_not_called()

    def test_default_model(self):
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}, clear=True):
            with patch.object(parser, "urlopen", return_value=io.BytesIO(b"{}")) as send:
                parser.parse_image(PNG, "image/png")
        request = send.call_args.args[0]
        self.assertEqual(request.full_url, "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.6-flash:generateContent")
        self.assertEqual(request.get_header("X-goog-api-key"), "test-key")

    def test_bad_responses_never_reach_analysis(self):
        for response in [
            b"not JSON", b"{}", json.dumps(envelope("not JSON")).encode(),
            json.dumps(envelope('{"steps":[],"warnings":"oops"}')).encode(),
            json.dumps(envelope('{"steps":[{"id":true,"latex":"x"}],"warnings":[]}')).encode(),
            json.dumps(envelope('{"steps":[{"id":2,"latex":"x"}],"warnings":[]}')).encode(),
            json.dumps(envelope('{"steps":[],"warnings":[]}', "MAX_TOKENS")).encode(),
        ]:
            with self.subTest(response=response), patch.object(parser, "urlopen", return_value=io.BytesIO(response)):
                result = parser.parse_image(PNG, "image/png")
                self.assertEqual(result["steps"], [])
                self.assertTrue(result["warnings"])

    def test_typed_fallback_is_literal_and_offline(self):
        with patch.object(parser, "urlopen") as send:
            self.assertEqual(parser.parse_text(WRONG + "\r\n\r\n  x^2+4=0"), {
                "steps": [{"id": 1, "latex": WRONG}, {"id": 2, "latex": "  x^2+4=0"}],
                "warnings": [],
            })
            self.assertTrue(parser.parse_text("  \n")["warnings"])
            send.assert_not_called()

    def test_invalid_image_stays_local(self):
        with patch.object(parser, "urlopen") as send:
            result = parser.parse_image(b"not an image", "image/jpeg")
            self.assertEqual(result["steps"], [])
            self.assertTrue(result["warnings"])
            send.assert_not_called()

    def test_cli_metadata_uses_only_get_and_reports_time(self):
        response = {"name": "models/gemini-3.5-flash-lite", "supportedGenerationMethods": ["generateContent"]}
        out, err = io.StringIO(), io.StringIO()
        with patch.object(parser, "urlopen", return_value=io.BytesIO(json.dumps(response).encode())) as send:
            with redirect_stdout(out), redirect_stderr(err):
                self.assertEqual(cli.main(["--check-model"]), 0)
        send.assert_called_once()
        request = send.call_args.args[0]
        self.assertEqual(request.get_method(), "GET")
        self.assertIsNone(request.data)
        self.assertTrue(request.full_url.endswith("/models/gemini-3.5-flash-lite"))
        self.assertIn("models/gemini-3.5-flash-lite", out.getvalue())
        self.assertIn("round trip", err.getvalue())

    def test_cli_image_json_is_separate_from_diagnostics(self):
        with TemporaryDirectory() as folder:
            image = Path(folder) / "page.png"
            image.write_bytes(PNG)
            for status, message in [(404, "unavailable"), (429, "quota")]:
                error = HTTPError("mock", status, "", {}, None)
                out, err = io.StringIO(), io.StringIO()
                with patch.object(parser, "urlopen", side_effect=error), redirect_stdout(out), redirect_stderr(err):
                    self.assertEqual(cli.main(["--free-tier-confirmed", str(image)]), 1)
                self.assertEqual(json.loads(out.getvalue())["steps"], [])
                self.assertIn(message, err.getvalue())
                self.assertIn("round trip", err.getvalue())

    def test_cli_requires_free_tier_confirmation_before_upload(self):
        with patch.object(parser, "urlopen") as send, redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(cli.main(["page.png"]), 1)
            send.assert_not_called()

    def test_quota_error(self):
        error = HTTPError("mock", 429, "quota", {}, None)
        with patch.object(parser, "urlopen", side_effect=error):
            result = parser.parse_image(PNG, "image/png")
            self.assertEqual(result["steps"], [])
            self.assertIn("quota", result["warnings"][0])


if __name__ == "__main__":
    unittest.main()
