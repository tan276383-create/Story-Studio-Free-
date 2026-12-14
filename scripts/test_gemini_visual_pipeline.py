from __future__ import annotations

import base64
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import gemini_visual_pipeline as gp


class GeminiVisualPipelineTests(unittest.TestCase):
    def test_extracts_json_from_markdown_fence(self):
        value = gp._json_object('```json\n{"scenes":[{"scene_id":"S01"}]}\n```')
        self.assertEqual(value["scenes"][0]["scene_id"], "S01")

    def test_rejects_non_json_visual_plan(self):
        with self.assertRaises(gp.GeminiPaused):
            gp._json_object("Không có JSON.")

    def test_reads_actual_inline_image_part(self):
        encoded = base64.b64encode(b"image-bytes").decode("ascii")
        result = {"candidates": [{"content": {"parts": [
            {"text": "ảnh đã tạo"},
            {"inlineData": {"mimeType": "image/png", "data": encoded}},
        ]}}]}
        self.assertEqual(gp._image_part(result), (b"image-bytes", "image/png"))

    def test_config_uses_existing_gemini_key_without_artificial_paid_gate(self):
        with patch.dict("os.environ", {
            "GEMINI_API_KEY": "user-key",
            "GEMINI_TEXT_MODEL": "gemini-3.5-flash-lite",
            "GEMINI_IMAGE_MODEL": "gemini-3.1-flash-lite-image",
        }, clear=True):
            key, text_model, image_model = gp._config()
        self.assertEqual(key, "user-key")
        self.assertEqual(text_model, "gemini-3.5-flash-lite")
        self.assertEqual(image_model, "gemini-3.1-flash-lite-image")

    def test_completed_image_is_reused_without_another_api_call(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "reference.png"
            path.write_bytes(b"x" * 2048)
            with patch.object(gp, "_request") as request:
                result = gp._make_image("key", "model", "prompt", [], path)
            self.assertTrue(result["reused"])
            request.assert_not_called()

    def test_scene_pipeline_never_uses_stock_fallback(self):
        source = Path(gp.__file__).read_text(encoding="utf-8")
        self.assertIn("Create visual bible -> reference sheets -> scene images", source)
        self.assertNotIn("openverse", source.lower())
        self.assertNotIn("wikimedia", source.lower())


if __name__ == "__main__":
    unittest.main()
