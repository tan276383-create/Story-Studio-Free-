"""Gemini visual bible, reference-sheet and scene-illustration pipeline.

The module deliberately refuses to use web-stock images. It saves each successful
stage so a later run can resume without regenerating completed reference assets.
"""
from __future__ import annotations

import base64
import json
import mimetypes
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path


class GeminiPaused(RuntimeError):
    """A quota or API condition requires the user to resume later."""


def _config() -> tuple[str, str, str]:
    key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not key:
        raise GeminiPaused("Thiếu GEMINI_API_KEY. Hãy thêm key dưới dạng Codespaces Secret; không gửi key trong chat.")
    # Use only the user's explicitly configured Gemini API project/key and model.
    # No paid-provider fallback is permitted. Gemini quota/rate-limit responses are
    # handled by _request() and pause the resumable pipeline without losing assets.
    text_model = os.environ.get("GEMINI_TEXT_MODEL", "gemini-3.5-flash-lite")
    image_model = os.environ.get("GEMINI_IMAGE_MODEL", "gemini-3.1-flash-lite-image")
    return key, text_model, image_model


def _request(model: str, key: str, parts: list[dict], modalities: list[str],
             timeout: int = 180) -> dict:
    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        + urllib.parse.quote(model, safe="-._")
        + ":generateContent?key=" + urllib.parse.quote(key, safe="")
    )
    generation = {"responseModalities": modalities}
    if "IMAGE" in modalities:
        generation["imageConfig"] = {"aspectRatio": "9:16"}
    body = {
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": generation,
    }
    request = urllib.request.Request(
        url, data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            error = json.loads(raw).get("error", {})
        except json.JSONDecodeError:
            error = {}
        message = str(error.get("message") or raw)[:900]
        if exc.code == 429:
            # A zero Free Tier quota is a model-access restriction, not a transient burst.
            if "generate_content_free_tier_" in message and re.search(r"limit:\s*0", message, flags=re.I):
                raise GeminiPaused(
                    "Model Gemini tạo ảnh hiện có quota Free Tier bằng 0 cho project/API key này. "
                    "Đây không phải lỗi hết lượt tạm thời nên chờ hoặc chạy lại sẽ không khắc phục. "
                    "Không gửi thêm yêu cầu tạo ảnh; các ảnh đã tạo vẫn được giữ. "
                    "Muốn tiếp tục miễn phí cần dùng dịch vụ/model tạo ảnh có quota miễn phí thực sự. Chi tiết: " + message
                ) from exc
            retry = None
            for detail in error.get("details", []):
                if str(detail.get("@type", "")).endswith("RetryInfo"):
                    match = re.fullmatch(r"([0-9.]+)s", str(detail.get("retryDelay", "")))
                    if match:
                        retry = float(match.group(1))
            if retry is not None and retry <= 3600:
                raise GeminiPaused(f"Gemini hết quota/tốc độ tạm thời. Hãy đợi khoảng {int(retry)} giây rồi chạy lại. {message}") from exc
            raise GeminiPaused(
                "Gemini trả về 429 nhưng không cung cấp thời điểm hồi quota. "
                "Đã lưu các ảnh hoàn thành; hãy chạy lại sau khi quota được cấp lại. " + message
            ) from exc
        if exc.code in (401, 403):
            raise GeminiPaused(f"Gemini từ chối key/quyền truy cập (HTTP {exc.code}). {message}") from exc
        raise GeminiPaused(f"Gemini API lỗi HTTP {exc.code}. {message}") from exc


def _parts_text(data: dict) -> str:
    values = []
    for candidate in data.get("candidates", []):
        for part in candidate.get("content", {}).get("parts", []):
            if isinstance(part.get("text"), str):
                values.append(part["text"])
    return "\n".join(values).strip()


def _image_part(data: dict) -> tuple[bytes, str] | None:
    for candidate in data.get("candidates", []):
        for part in candidate.get("content", {}).get("parts", []):
            inline = part.get("inlineData") or part.get("inline_data") or {}
            encoded = inline.get("data")
            if encoded:
                try:
                    raw = base64.b64decode(encoded, validate=True)
                except Exception:
                    continue
                if raw:
                    return raw, str(inline.get("mimeType") or inline.get("mime_type") or "image/png")
    return None


def _json_object(text: str) -> dict:
    cleaned = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", text, flags=re.I)
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start < 0 or end <= start:
        raise GeminiPaused("Gemini không trả về Visual Bible dạng JSON hợp lệ; chưa tạo ảnh để tránh dùng kế hoạch sai.")
    try:
        result = json.loads(cleaned[start:end + 1])
    except json.JSONDecodeError as exc:
        raise GeminiPaused(f"Visual Bible JSON không hợp lệ: {exc}") from exc
    if not isinstance(result, dict):
        raise GeminiPaused("Visual Bible không phải một đối tượng JSON.")
    return result


def _save_image(data: dict, path: Path) -> dict:
    image = _image_part(data)
    if not image:
        message = _parts_text(data)[:500]
        raise GeminiPaused("Gemini không trả về dữ liệu ảnh thực tế. " + message)
    raw, mime = image
    suffix = mimetypes.guess_extension(mime.split(";")[0]) or ".png"
    if suffix == ".jpe":
        suffix = ".jpg"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    return {"file": str(path), "mime_type": mime, "bytes": len(raw)}


def _reference_inputs(reference_files: list[Path]) -> list[dict]:
    parts = []
    # Image models support multiple references; cap the request conservatively.
    for path in reference_files[:14]:
        if not path.is_file():
            continue
        mime = mimetypes.guess_type(path.name)[0] or "image/png"
        parts.append({"inlineData": {
            "mimeType": mime,
            "data": base64.b64encode(path.read_bytes()).decode("ascii"),
        }})
    return parts


def _make_image(key: str, model: str, prompt: str,
                references: list[Path], output: Path) -> dict:
    if output.is_file() and output.stat().st_size > 1024:
        return {"file": str(output), "reused": True, "bytes": output.stat().st_size}
    parts = [{"text": prompt}] + _reference_inputs(references)
    result = _request(model, key, parts, ["TEXT", "IMAGE"])
    saved = _save_image(result, output)
    saved["reused"] = False
    return saved


def _build_visual_bible(key: str, text_model: str, script: dict,
                        project_dir: Path) -> dict:
    target = project_dir / "visual_bible.json"
    if target.is_file():
        cached = json.loads(target.read_text(encoding="utf-8"))
        if cached.get("script_sha256") == script.get("script_sha256"):
            return cached
    brief = {
        "title": script.get("title"),
        "primary_person": script.get("primary_person"),
        "era": script.get("era"),
        "conflict": script.get("conflict"),
        "full_script": script.get("script"),
        "sources": script.get("sources", []),
        "verification_status": script.get("confirmed"),
        "scenes": script.get("scenes", []),
    }
    prompt = (
        "Bạn là đạo diễn mỹ thuật và biên tập viên kiểm chứng lịch sử. Đọc TOÀN BỘ dữ liệu "
        "kịch bản sau. Đối chiếu tính nhất quán nội bộ và những gì nguồn được cung cấp có thể "
        "xác nhận; không bịa dữ kiện. Nếu nguồn chưa đủ, ghi rõ điểm chưa xác minh và thiết kế "
        "hình ảnh không khẳng định chi tiết gây tranh cãi. Hãy lập visual bible cho một phim "
        "hoạt hình lịch sử dọc 9:16. Chọn một phong cách xuyên suốt (ưu tiên hoạt hình 2D điện ảnh "
        "hoặc thủy mặc nếu hợp chủ đề), mô tả bảng màu, nét vẽ, ánh sáng, chất liệu, quy tắc máy quay. "
        "Tạo danh sách character_references và environment_references. Mỗi mục có id, name, "
        "description, image_prompt. Nhân vật cần diện mạo, độ tuổi ước lượng, khuôn mặt, tóc, "
        "trang phục, phụ kiện, đạo cụ/vũ khí và dấu hiệu nhận diện; ảnh tham chiếu là character "
        "sheet nhiều góc nhìn, toàn thân và biểu cảm, không chữ. Mỗi bối cảnh cần kiến trúc, "
        "địa hình, vật liệu, thời đại, ánh sáng và góc nhìn. Mỗi scene cần scene_id, action, "
        "location_id, character_ids, image_prompt; bám sát đúng đoạn lời dẫn. Không tạo chữ "
        "trong ảnh. Trả về CHỈ JSON hợp lệ với các khóa: historical_review, style_guide, "
        "character_references, environment_references, scenes. historical_review gồm confirmed, "
        "uncertain, corrections. Mỗi danh sách tối đa 5 nhân vật, 5 bối cảnh, số cảnh bằng storyboard. "
        "DỮ LIỆU KỊCH BẢN:\n" + json.dumps(brief, ensure_ascii=False)
    )
    response = _request(text_model, key, [{"text": prompt}], ["TEXT"])
    bible = _json_object(_parts_text(response))
    bible["script_sha256"] = script.get("script_sha256")
    bible["created_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    if not isinstance(bible.get("scenes"), list) or not bible["scenes"]:
        raise GeminiPaused("Visual Bible thiếu danh sách cảnh; dừng để không sinh ảnh sai.")
    bible.setdefault("character_references", [])
    bible.setdefault("environment_references", [])
    bible.setdefault("style_guide", {})
    bible.setdefault("historical_review", {})
    target.write_text(json.dumps(bible, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (project_dir / "VISUAL_BIBLE.md").write_text(
        "# Visual Bible\n\n"
        + json.dumps(bible, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return bible


def collect_images(storyboard: dict, script: dict, project_dir: Path) -> tuple[dict, list[dict]]:
    """Create visual bible -> reference sheets -> scene images, with resumable checkpoints."""
    key, text_model, image_model = _config()
    project_dir = Path(project_dir)
    assets = project_dir / "assets"
    refs_dir = assets / "references"
    scenes_dir = assets / "scenes"
    bible = _build_visual_bible(key, text_model, script, project_dir)
    style = json.dumps(bible.get("style_guide", {}), ensure_ascii=False)
    reference_paths: list[Path] = []
    reference_records = []

    for kind, entries in (
        ("character", bible.get("character_references", [])),
        ("environment", bible.get("environment_references", [])),
    ):
        for index, entry in enumerate(entries, 1):
            ident = re.sub(r"[^a-zA-Z0-9_-]+", "-", str(entry.get("id") or f"{kind}-{index}")).strip("-")
            destination = refs_dir / f"{kind}_{ident}.png"
            prompt = (
                "Tạo một ảnh tham chiếu thiết kế chuyên nghiệp cho phim hoạt hình lịch sử. "
                "Tuân thủ tuyệt đối style guide sau: " + style + "\n"
                + str(entry.get("image_prompt") or entry.get("description") or entry.get("name"))
                + "\nĐây là ảnh model sheet/production reference, nền sạch, bố cục rõ, "
                "không chữ, không watermark. Giữ chính xác nhận dạng thiết kế."
            )
            saved = _make_image(key, image_model, prompt, [], destination)
            reference_paths.append(destination)
            reference_records.append({"type": kind, "id": ident, "name": entry.get("name"), **saved})

    if not reference_records:
        raise GeminiPaused("Gemini không lập được ảnh tham chiếu nhân vật/bối cảnh; dừng trước khi tạo cảnh.")
    bible["generated_references"] = reference_records
    (project_dir / "visual_bible.json").write_text(json.dumps(bible, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    images: dict[str, str] = {}
    credits: list[dict] = []
    scene_plan = {str(item.get("scene_id")): item for item in bible["scenes"]}
    for index, shot in enumerate(storyboard.get("shots", []), 1):
        scene_id = str(shot.get("id"))
        plan = scene_plan.get(scene_id)
        if not plan:
            raise GeminiPaused(f"Visual Bible không có thiết kế tương ứng cảnh {scene_id}.")
        prompt = (
            "Tạo một khung hình hoàn chỉnh cho đúng cảnh phim này. Đây là ảnh minh họa hoạt hình, "
            "không phải ảnh chụp và không phải ảnh stock.\nSTYLE GUIDE: " + style
            + "\nSCENE DESIGN: " + json.dumps(plan, ensure_ascii=False)
            + "\nLỜI DẪN GỐC: " + str(shot.get("text", ""))
            + "\nDùng các ảnh tham chiếu đính kèm làm chuẩn bắt buộc cho khuôn mặt, trang phục, "
            "đạo cụ, kiến trúc, màu sắc và nét vẽ. Không tự ý thay đổi thiết kế giữa các cảnh. "
            "Thể hiện đúng hành động và bối cảnh của cảnh; bố cục điện ảnh dọc 9:16; không chữ, "
            "không phụ đề, không logo, không watermark."
        )
        destination = scenes_dir / f"{scene_id}.png"
        saved = _make_image(key, image_model, prompt, reference_paths, destination)
        images[scene_id] = str(destination)
        credits.append({
            "file": str(destination), "filename": destination.name,
            "title": f"Gemini scene illustration {scene_id}",
            "artist": "Generated with Gemini API", "license": "Generated content; review Google terms",
            "license_url": "https://ai.google.dev/gemini-api/terms",
            "description_url": "", "source": "Gemini API",
            "image_id": f"gemini:{scene_id}", **saved,
        })

    (project_dir / "IMAGE_CREDITS.md").write_text(
        "# Ảnh do Gemini tạo\n\n"
        "Ảnh tham chiếu và ảnh cảnh được sinh theo Visual Bible; không dùng ảnh stock thay thế. "
        "Kiểm tra lại lịch sử, nhân vật và quyền sử dụng trước khi xuất bản.\n\n"
        + "\n".join(f"- {item['filename']}: {item['file']}" for item in credits)
        + "\n",
        encoding="utf-8",
    )
    return images, credits
