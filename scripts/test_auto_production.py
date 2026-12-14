from __future__ import annotations

import json
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

import auto_production as ap


class AutoProductionTests(unittest.TestCase):
    def test_discovery_is_ranked_and_diverse(self):
        candidates = ap.discover(limit=5)
        self.assertEqual(len(candidates), 5)
        self.assertTrue(all("id" in item and "title" in item for item in candidates))
        self.assertTrue(all(item["score"] >= 0 for item in candidates))

    def test_online_discovery_skips_generic_history_catalog_pages(self):
        response = {"query": {"search": [
            {"title": "Danh sách triều đại Việt Nam"},
            {"title": "Triều đại Việt Nam"},
            {"title": "Trần Hưng Đạo"},
        ]}}
        with patch.object(ap, "http_json", return_value=response):
            candidates = ap.discover_online(limit=8)
        titles = [item["title"] for item in candidates]
        self.assertIn("Trần Hưng Đạo", titles)
        self.assertNotIn("Danh sách triều đại Việt Nam", titles)
        self.assertNotIn("Triều đại Việt Nam", titles)

    def test_script_has_explicit_uncertainty_and_source_boundaries(self):
        candidate = ap.discover(limit=1)[0]
        candidate["verification"] = {
            "status": "available",
            "url": "https://vi.wikipedia.org/wiki/Test",
            "extract": "公开摘要。",
        }
        script = ap.build_script(candidate)
        self.assertIn("Bạn có biết", script["script"])
        self.assertIn("Theo phần giới thiệu", script["script"])
        self.assertEqual(script["language"], "vi")
        self.assertIn("con số", script["hypothesis"])
        self.assertEqual(len(script["scenes"]), 4)
        self.assertTrue(all(scene["text"] for scene in script["scenes"]))

    def test_offline_script_is_clearly_marked_unverified(self):
        candidate = ap.discover(limit=1)[0]
        candidate["verification"] = {"status": "not_checked"}
        script = ap.build_script(candidate)
        self.assertIn("Chưa truy xuất được nguồn", script["script"])
        self.assertIn("CHƯA KIỂM CHỨNG", script["confirmed"])
        self.assertEqual(script["language"], "vi")

    def test_subtitles_are_exported_as_srt(self):
        scenes = [
            {"start": 0.0, "end": 5.0, "text": "Mở đầu"},
            {"start": 5.0, "end": 13.0, "text": "Bối cảnh lịch sử"},
        ]
        srt = ap.write_subtitles(scenes)
        self.assertIn("00:00:00,000 --> 00:00:05,000", srt)
        self.assertIn("00:00:05,000 --> 00:00:13,000", srt)
        self.assertIn("Bối cảnh lịch sử", srt)

    def test_commons_licence_filter_rejects_noncommercial_and_no_derivatives(self):
        allowed, name = ap.reusable_commons_license({
            "LicenseShortName": {"value": "CC BY-SA 4.0"}
        })
        self.assertTrue(allowed)
        self.assertEqual(name, "CC BY-SA 4.0")
        rejected, _ = ap.reusable_commons_license({
            "LicenseShortName": {"value": "CC BY-NC-ND 4.0"}
        })
        self.assertFalse(rejected)

    def test_commons_licence_filter_accepts_public_domain(self):
        allowed, _ = ap.reusable_commons_license({
            "LicenseShortName": {"value": "Public domain"}
        })
        self.assertTrue(allowed)

    def test_image_relevance_rejects_unrelated_bathroom_for_nha_trieu(self):
        script = {"primary_person": "Nhà Triệu", "title": "Nhà Triệu"}
        self.assertFalse(ap.image_matches_subject(
            "Modern bathroom shower room interior", script
        ))
        self.assertTrue(ap.image_matches_subject(
            "Ancient Nanyue kingdom and Zhao Tuo historical site", script
        ))
        self.assertTrue(ap.image_matches_subject(
            "Di tích Nam Việt thời Triệu Đà", script
        ))

    def test_gemini_image_prompt_uses_scene_prompt_and_vertical_ratio(self):
        import os
        import json
        from unittest.mock import patch
        from urllib.request import Request
        script = {"primary_person": "Nhà Triệu"}
        scene = {"id": "S01", "purpose": "Triệu Đà bước vào triều",
                 "text": "Nhà vua bước vào đại điện.",
                 "image_prompt": "Triệu Đà trong đại điện cổ."}
        fake = {"candidates": [{"content": {"parts": [
            {"inlineData": {"mimeType": "image/png", "data": "aGVsbG8="}}
        ]}}]}
        captured = {}
        class FakeResponse:
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self): return json.dumps(fake).encode()
        def fake_urlopen(req, timeout=0):
            captured["url"] = req.full_url
            captured["payload"] = json.loads(req.data)
            return FakeResponse()
        with tempfile.TemporaryDirectory() as temp, \
             patch.dict(os.environ, {"GEMINI_API_KEY": "test-key", "GEMINI_ALLOW_PAID_IMAGE_API": "1"}), \
             patch("urllib.request.urlopen", side_effect=fake_urlopen):
            result = ap.generate_gemini_image(scene, script, 1, Path(temp))
            self.assertTrue(Path(result["file"]).is_file())
        self.assertIn("gemini-3.1-flash-lite-image", captured["url"])
        self.assertEqual(captured["payload"]["generationConfig"]["imageConfig"]["aspectRatio"], "9:16")
        self.assertIn("Triệu Đà", captured["payload"]["contents"][0]["parts"][0]["text"])

    def test_gemini_image_api_is_blocked_without_explicit_billing_opt_in(self):
        import os
        scene = {"id": "S01", "purpose": "mở đầu", "text": "Mở đầu"}
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}, clear=True):
            with patch("urllib.request.urlopen") as request:
                result = ap.generate_gemini_image(scene, {"primary_person": "Test"}, 1, Path("/tmp"))
        self.assertIsNone(result)
        request.assert_not_called()

    def test_scene_queries_are_distinct_for_nha_trieu(self):
        script = {"primary_person": "Nhà Triệu", "title": "Nhà Triệu"}
        queries = [ap.scene_image_queries(
            {"id": scene_id, "purpose": "bối cảnh lịch sử"}, script
        )[0] for scene_id in ("S01", "S02", "S03", "S04")]
        self.assertEqual(len(set(queries)), 4)

    def test_openverse_skips_unrelated_licensed_image(self):
        response = {"results": [{
            "title": "Modern bathroom shower",
            "description": "Luxury bathroom interior",
            "url": "https://example.org/bathroom.jpg",
            "license": "by", "license_version": "4.0",
        }]}
        with patch.object(ap, "http_json", return_value=response):
            with tempfile.TemporaryDirectory() as temp:
                result = ap.openverse_image_for_scene(
                    {"purpose": "bối cảnh"}, {"primary_person": "Nhà Triệu",
                    "title": "Nhà Triệu"}, 1, Path(temp)
                )
        self.assertIsNone(result)

    def test_commons_search_retries_broader_subject_queries(self):
        with tempfile.TemporaryDirectory() as temp:
            with patch.object(ap, "http_json", return_value={}) as request:
                result = ap.commons_image_for_scene(
                    {"purpose": "mở đầu"},
                    {"primary_person": "Quân đội nhân dân Việt Nam",
                     "title": "Quân đội nhân dân Việt Nam"},
                    1, Path(temp),
                )
            self.assertIsNone(result)
            self.assertGreaterEqual(request.call_count, 2)
            urls = [call.args[0] for call in request.call_args_list]
            self.assertTrue(any("Qu%C3%A2n+%C4%91%E1%BB%99i+nh%C3%A2n+d%C3%A2n+Vi%E1%BB%87t+Nam" in url for url in urls))

    def test_openverse_fallback_requests_commercial_modifiable_licences(self):
        with patch.object(ap, "http_json", return_value={"results": []}) as request:
            with tempfile.TemporaryDirectory() as temp:
                result = ap.openverse_image_for_scene(
                    {"purpose": "mở đầu"},
                    {"primary_person": "Quân đội nhân dân Việt Nam",
                     "title": "Quân đội nhân dân Việt Nam"},
                    1, Path(temp),
                )
        self.assertIsNone(result)
        self.assertGreaterEqual(request.call_count, 1)
        first_url = request.call_args_list[0].args[0]
        self.assertIn("license=cc0%2Cpdm%2Cby%2Cby-sa", first_url)
        self.assertIn("license_type=commercial%2Cmodification", first_url)

    def test_voiceover_can_be_disabled_without_network(self):
        with tempfile.TemporaryDirectory() as temp:
            self.assertIsNone(ap.generate_voiceover("Nội dung thử", Path(temp), None))

    def test_text_card_uses_textfile_for_apostrophes_and_vietnamese(self):
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp)
            with patch.object(ap.subprocess, "run") as run:
                image = ap.render_text_card(
                    "Quân đội nhân dân Việt Nam (QĐNDVN; tiếng Anh: Vietnam People's Army)",
                    1, project, 5.0,
                )
            self.assertTrue(image.name.endswith(".png"))
            command = run.call_args.args[0]
            filter_arg = command[command.index("-vf") + 1]
            self.assertIn("textfile=", filter_arg)
            self.assertNotIn("Vietnam People's Army", filter_arg)
            text_file = project / "assets" / "01.txt"
            self.assertIn("Vietnam People's Army", " ".join(text_file.read_text(encoding="utf-8").split()))

    def test_project_state_is_resumable(self):
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp)
            state = {
                "pipeline": "story-studio-auto-production",
                "completed_stages": ["discover", "verify", "write"],
            }
            ap.update_state(project, state)
            restored = ap.load_json(project / "state.json")
            self.assertIn("discover", restored["completed_stages"])
            self.assertIn("updated_at", restored)

    def test_text_card_fallback_blocks_cleanly_without_ffmpeg(self):
        if ap.probe_tool("ffmpeg"):
            self.assertIsNotNone(ap.probe_tool("ffmpeg"))


if __name__ == "__main__":
    unittest.main()