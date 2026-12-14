#!/usr/bin/env python3
"""Free-first, resumable historical TikTok production pipeline."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import shutil
import subprocess
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL_ROOT = ROOT / ".agents/skills/story-studio"
CATALOG = SKILL_ROOT / "modules/history-writing/corpus/catalog.json"


def utc_stamp() -> str:
    import datetime

    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def safe_project_name(record_id: str) -> str:
    return "".join(c if c.isalnum() or c in "-_" else "-" for c in record_id)


def save_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def load_json(path: Path, default: dict | None = None) -> dict:
    if not path.is_file():
        return default.copy() if default else {}
    return json.loads(path.read_text(encoding="utf-8-sig"))


def http_json(url: str, timeout: int = 20) -> dict:
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "Story-Studio-Free-Auto-Production/1.0"},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        if response.status != 200:
            raise RuntimeError(f"HTTP {response.status}")
        return json.loads(response.read().decode("utf-8"))


def wikipedia_extract(title: str, language: str = "vi") -> dict:
    params = urllib.parse.urlencode({
        "action": "query",
        "prop": "extracts|pageimages",
        "exintro": "1",
        "explaintext": "1",
        "titles": title,
        "format": "json",
        "pithumbsize": "800",
        "redirects": "1",
    })
    base = f"https://{language}.wikipedia.org"
    data = http_json(base + "/w/api.php?" + params)
    pages = data.get("query", {}).get("pages", {})
    page = next(iter(pages.values()), {})
    if not page or page.get("missing"):
        return {"status": "missing", "title": title}
    return {
        "status": "available" if page.get("extract") else "empty",
        "title": page.get("title", title),
        "extract": page.get("extract", ""),
        "thumbnail": page.get("thumbnail", {}).get("source"),
        "url": f"{base}/wiki/{urllib.parse.quote(page.get('title', title), safe='')}",
    }


def discover_online(limit: int = 12) -> list[dict]:
    """Discover fresh Vietnamese-history candidates from Vietnamese Wikipedia search."""
    queries = [
        "nhân vật lịch sử Việt Nam",
        "lịch sử Việt Nam triều đại",
        "khởi nghĩa Việt Nam",
        "trận đánh lịch sử Việt Nam",
    ]
    found = {}
    for query in queries:
        params = urllib.parse.urlencode({
            "action": "query", "list": "search", "srsearch": query,
            "srnamespace": "0", "srlimit": str(max(limit, 5)), "format": "json",
        })
        data = http_json("https://vi.wikipedia.org/w/api.php?" + params)
        for item in data.get("query", {}).get("search", []):
            title = item.get("title")
            if not title or title in found:
                continue
            normalized_title = title.strip().casefold()
            # Avoid list/catalog pages: they produce generic scripts and poor image matches.
            broad_markers = ("danh sách", "triều đại", "danh sách các", "lịch sử việt nam",
                             "lịch sử", "việt nam", "các vua", "các đời vua")
            if normalized_title in {"lịch sử việt nam", "lịch sử", "việt nam"}:
                continue
            if any(marker in normalized_title for marker in broad_markers):
                continue
            if len(normalized_title.split()) < 2:
                continue
            found[title] = {
                "id": "viwiki-" + hashlib.sha1(title.encode("utf-8")).hexdigest()[:10],
                "title": title,
                "people": [title],
                "era": "Cần xác định và đối chiếu từ nguồn",
                "conflict": "Lựa chọn, bối cảnh và hệ quả lịch sử",
                "source_class": "bách khoa toàn thư trực tuyến",
                "fact_status": "chưa kiểm chứng độc lập",
                "risk": "Wikipedia là nguồn khởi đầu; cần đối chiếu tài liệu chuyên khảo",
                "metrics": {},
                "score": 50.0,
                "clean_path": None,
                "verification": {"status": "pending"},
            }
            if len(found) >= limit:
                return list(found.values())
    return list(found.values())


# Online discovery is combined with the curated corpus when network access is available.
def candidate_score(record: dict) -> float:
    metrics = record.get("metrics") or {}
    popularity = sum(
        float(metrics.get(key, 0) or 0) * weight
        for key, weight in (("likes", 1.0), ("saves", 1.8), ("comments", 1.2), ("shares", 2.0))
    )
    risk_penalty = 0.65 if record.get("fact_status") == "未整体核实" else 1.0
    source_penalty = 0.80 if "传说" in str(record.get("source_class", "")) else 1.0
    people_bonus = min(len(record.get("people") or []), 4) * 10
    return math.log10(popularity + 100) * risk_penalty * source_penalty + people_bonus


def discover(limit: int = 8, online: bool = False) -> list[dict]:
    records = []
    if CATALOG.is_file():
        records = json.loads(CATALOG.read_text(encoding="utf-8"))
    ranked = sorted(records, key=lambda r: (-candidate_score(r), r["id"]))
    curated = [
        {
            "id": r["id"], "title": r["title"], "people": r.get("people", []),
            "era": r.get("era"), "conflict": r.get("conflict"),
            "source_class": r.get("source_class"), "fact_status": r.get("fact_status"),
            "risk": r.get("risk"), "metrics": r.get("metrics"),
            "score": round(candidate_score(r), 3), "clean_path": r.get("clean_path"),
        }
        for r in ranked[:limit]
    ]
    if online:
        try:
            fresh = discover_online(limit)
            seen = {item["title"].casefold() for item in fresh}
            fresh.extend(item for item in curated if item["title"].casefold() not in seen)
            curated = fresh
        except Exception as exc:
            if not curated:
                raise RuntimeError(f"Không tìm được chủ đề trực tuyến và không có catalog dự phòng: {exc}") from exc
    if not curated:
        raise RuntimeError("Không có chủ đề. Hãy cài Story Studio hoặc bật kết nối mạng để tìm chủ đề.")
    return curated[:limit]

def verify_candidates(candidates: list[dict]) -> list[dict]:
    for candidate in candidates:
        people = candidate.get("people") or []
        primary = people[0] if people else candidate["title"]
        try:
            result = wikipedia_extract(primary, language="vi")
        except Exception as exc:
            result = {"status": "network-error", "title": primary, "error": str(exc)}
        candidate["verification"] = result
    return candidates


def choose_candidate(candidates: list[dict]) -> dict:
    verified = [
        candidate for candidate in candidates
        if candidate.get("verification", {}).get("status") == "available"
    ]
    pool = verified or candidates
    bonus = 1.0
    selected = max(
        pool,
        key=lambda c: (
            c["score"]
            + (0.75 if c.get("verification", {}).get("status") == "available" else 0)
            + (bonus if c.get("fact_status") != "未整体核实" else 0),
        ),
    )
    return selected


def build_script(record: dict) -> dict:
    people = record.get("people") or []
    primary = people[0] if people else record["title"]
    era = record.get("era") or "niên đại cần kiểm chứng"
    conflict = record.get("conflict") or "lựa chọn của nhân vật và hệ quả lịch sử"
    verification = record.get("verification") or {}
    extract = " ".join((verification.get("extract") or "").split())[:650]
    source_url = verification.get("url")
    verified = verification.get("status") == "available" and bool(extract)

    hook = f"Bạn có biết câu chuyện phía sau {primary}?"
    context = (
        f"{primary} thường được nhắc đến trong bối cảnh {era}. "
        f"Điều đáng tìm hiểu không chỉ là danh tiếng, mà là {conflict}."
    )
    facts = (
        f"Theo phần giới thiệu của Wikipedia tiếng Việt, {extract} "
        "Đây mới là nguồn khởi đầu để nghiên cứu, không phải kết luận cuối cùng."
        if verified else
        "Chưa truy xuất được nguồn trong lần chạy này. Phần nội dung dưới đây chỉ là dàn ý nghiên cứu, "
        "không phải lời khẳng định về sự kiện lịch sử."
    )
    analysis = (
        "Khi nhìn lại câu chuyện này, cần tách ba lớp: sự kiện có tài liệu ghi nhận, "
        "cách các sử gia diễn giải và những chi tiết chỉ xuất hiện trong truyền thuyết. "
        "Không nên biến suy đoán thành sự thật hoặc gán lời thoại không có nguồn."
    )
    ending = (
        f"Điều còn cần đối chiếu thêm về {primary} là những nguồn sử liệu độc lập. "
        "Theo bạn, chi tiết nào trong câu chuyện này đáng được tìm hiểu sâu hơn?"
    )
    script = "\n\n".join([hook, context, facts, analysis, ending])
    scenes = [
        {"id": "S01", "start": 0.0, "end": 5.0, "text": hook, "purpose": "mở đầu gây tò mò"},
        {"id": "S02", "start": 5.0, "end": 13.0, "text": context, "purpose": "bối cảnh lịch sử"},
        {"id": "S03", "start": 13.0, "end": 25.0, "text": facts + " " + analysis, "purpose": "dữ kiện và phân tích"},
        {"id": "S04", "start": 25.0, "end": 32.0, "text": ending, "purpose": "kết luận mở"},
    ]
    return {
        "title": record["title"], "primary_person": primary, "era": era,
        "conflict": conflict, "risk": record.get("risk"),
        "language": "vi", "script": script,
        "script_sha256": hashlib.sha256(script.encode("utf-8")).hexdigest(),
        "sources": [source_url] if source_url else [],
        "confirmed": (
            "Đã lấy được phần giới thiệu từ Wikipedia tiếng Việt; chưa đối chiếu độc lập với sử liệu chuyên khảo."
            if verified else "CHƯA KIỂM CHỨNG: chỉ là dàn ý, không được đăng như nội dung lịch sử đã xác nhận."
        ),
        "hypothesis": "Không thêm con số, lời dẫn trực tiếp hoặc tình tiết chưa được nguồn đáng tin cậy xác nhận.",
        "scenes": scenes,
    }

def srt_timestamp(seconds: float) -> str:
    milliseconds = round(seconds * 1000)
    hours, remainder = divmod(milliseconds, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    whole_seconds, millis = divmod(remainder, 1000)
    return f"{hours:02d}:{minutes:02d}:{whole_seconds:02d},{millis:03d}"


def write_subtitles(scenes: list[dict]) -> str:
    blocks = []
    for index, scene in enumerate(scenes, start=1):
        text = " ".join(str(scene.get("text", "")).split())
        blocks.append(
            f"{index}\n{srt_timestamp(float(scene['start']))} --> "
            f"{srt_timestamp(float(scene['end']))}\n{text}"
        )
    return "\n\n".join(blocks) + "\n"


def write_prompts(project: dict) -> dict:
    script = project["script"]
    result = []
    for scene in script["scenes"]:
        result.append({
            **scene,
            "image_prompt": (
                f"Minh họa lịch sử dọc 9:16, nhân vật/chủ đề: {script['primary_person']}, "
                f"thời kỳ: {script['era']}, cảnh: {scene['purpose']}. "
                "Phong cách tư liệu lịch sử chân thực, trang phục và khí cụ đúng thời đại, "
                "ánh sáng điện ảnh tiết chế, không chữ, không logo, không chi tiết hiện đại, "
                "không tự bịa sự kiện hoặc chân dung như ảnh chụp xác thực."
            ),
        })
    return {"title": script["title"], "style": "historical-realism", "shots": result}


def probe_tool(name: str) -> str | None:
    return shutil.which(name)


def ffmpeg_escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")


def render_text_card(text: str, index: int, project_dir: Path, duration: float) -> Path:
    font = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    image = project_dir / "assets" / f"{index:02d}.png"
    image.parent.mkdir(parents=True, exist_ok=True)
    # Keep user/history text out of the filter expression: apostrophes, colons,
    # commas and Vietnamese punctuation are data, not FFmpeg filter syntax.
    import textwrap
    text_path = project_dir / "assets" / f"{index:02d}.txt"
    clean_text = " ".join(str(text).split())
    wrapped = "\n".join(textwrap.wrap(clean_text[:420], width=28, break_long_words=True))
    text_path.write_text(wrapped, encoding="utf-8")
    safe_text_path = ffmpeg_escape(str(text_path.resolve()))
    command = [
        "ffmpeg", "-v", "error", "-y",
        "-f", "lavfi", "-i", "color=c=0x111827:s=1080x1920:d=1",
        "-vf", (
            f"drawbox=x=0:y=0:w=1080:h=1920:color=0x111827@1:t=fill,"
            f"drawbox=x=80:y=280:w=920:h=1360:color=0x1F2937@1:t=fill,"
            f"drawtext=fontfile={font}:textfile='{safe_text_path}':"
            "fontcolor=white:fontsize=52:x=(w-text_w)/2:y=(h-text_h)/2:"
            "line_spacing=18:borderw=2:bordercolor=0x000000@0.5"
        ),
        "-frames:v", "1", str(image),
    ]
    subprocess.run(command, check=True)
    return image



def clean_metadata(value: object) -> str:
    """Remove simple HTML wrappers from Commons metadata values."""
    import re
    from html import unescape
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", str(value or ""))).split())


def reusable_commons_license(metadata: dict) -> tuple[bool, str]:
    """Allow only clearly reusable, attribution-compatible, derivative-friendly licences."""
    short = clean_metadata((metadata.get("LicenseShortName") or {}).get("value"))
    terms = clean_metadata((metadata.get("UsageTerms") or {}).get("value"))
    label = short or terms
    upper = label.upper()
    if any(marker in upper for marker in ("-NC", "NONCOMMERCIAL", "-ND", "NO DERIVATIVES")):
        return False, label
    allowed = ("CC0", "PUBLIC DOMAIN", "PD-", "CC BY", "CC-BY", "CC BY-SA", "CC-BY-SA")
    return any(marker in upper for marker in allowed), label


def normalize_image_text(value: object) -> str:
    """Normalize accents and case so Vietnamese subject names match image metadata."""
    import unicodedata
    text = unicodedata.normalize("NFKD", str(value or "").casefold())
    return " ".join("".join(ch for ch in text if not unicodedata.combining(ch)).split())


def image_subject_terms(script: dict) -> list[str]:
    subject = str(script.get("primary_person") or script.get("title") or "").strip()
    terms = [subject]
    normalized = normalize_image_text(subject)
    aliases = {
        "nha trieu": [
            "Nhà Triệu", "Triệu Đà", "Triệu Vũ Đế", "Nam Việt", "Nam Viet",
            "Nanyue", "Zhao Tuo", "Trieu Da", "赵佗", "南越",
        ],
        "quan doi nhan dan viet nam": [
            "Quân đội nhân dân Việt Nam", "Vietnam People's Army",
            "Vietnamese People's Army", "Vietnam military",
        ],
    }
    terms.extend(aliases.get(normalized, []))
    return list(dict.fromkeys(term for term in terms if term))


def image_matches_subject(metadata_text: object, script: dict) -> bool:
    """Reject licensed images unless their own metadata identifies the requested subject."""
    haystack = normalize_image_text(metadata_text)
    if not haystack:
        return False
    return any(
        normalize_image_text(term) in haystack
        for term in image_subject_terms(script)
    )


def generate_gemini_image(scene: dict, script: dict, index: int, assets_dir: Path) -> dict | None:
    """Generate a scene illustration with the user's Gemini API key (Google AI Studio)."""
    import base64
    import os

    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        return None
    # Google currently lists Gemini image-generation API models without a
    # standard free tier. Require an explicit opt-in before any potentially
    # billable image request can leave this workspace.
    if os.environ.get("GEMINI_ALLOW_PAID_IMAGE_API") != "1":
        print(
            "Gemini image API is disabled to prevent unexpected charges. "
            "Set GEMINI_ALLOW_PAID_IMAGE_API=1 only after confirming billing and quota.",
            file=sys.stderr,
        )
        return None
    model = os.environ.get("GEMINI_IMAGE_MODEL", "gemini-3.1-flash-lite-image")
    prompt = str(scene.get("image_prompt") or "").strip()
    if not prompt:
        prompt = (
            f"Create a distinct illustrated scene for this story: {script.get('primary_person')}. "
            f"Scene action: {scene.get('purpose')}. Narration: {scene.get('text')}. "
            "Maintain the same character design, costume, props and historical art direction "
            "across all scenes. Vertical 9:16 cinematic 2D animation illustration, "
            "rich detailed background, expressive characters, no text, no watermark."
        )
    else:
        prompt += (
            "\nCreate this as a polished cinematic 2D animated-story illustration, "
            "not a photograph or stock image. Vertical 9:16 composition. "
            "Show a specific visual moment matching this scene's narration. "
            "Keep character appearance, costume, props and art direction consistent. "
            "No text, subtitles, logos or watermark."
        )
    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        + urllib.parse.quote(model, safe="-._")
        + ":generateContent?key=" + urllib.parse.quote(api_key, safe="")
    )
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "responseModalities": ["TEXT", "IMAGE"],
            "imageConfig": {"aspectRatio": "9:16"},
        },
    }
    request = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json",
                 "User-Agent": "Story-Studio-Free-Auto-Production/1.0"},
        method="POST",
    )
    import time
    import re
    from urllib.error import HTTPError

    # Respect Google's server-provided retry delay for temporary RPM/RPD limits.
    # A quota limit of zero means this model is not enabled on the project's
    # current tier; waiting cannot make that model available.
    attempts = 0
    while True:
        try:
            with urllib.request.urlopen(request, timeout=180) as response:
                data = json.loads(response.read().decode("utf-8"))
            break
        except HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            try:
                error_data = json.loads(body).get("error", {})
            except json.JSONDecodeError:
                error_data = {}
            message = str(error_data.get("message") or body)
            if exc.code == 429:
                if re.search(r"(?:limit|quota)[^\\n]{0,80}\\b0\\b", message, re.I):
                    raise RuntimeError(
                        f"Gemini model {model} has zero quota for this project/tier; "
                        "this is not a temporary exhausted quota, so automatic waiting will not help. "
                        f"Google response: {message[:500]}"
                    ) from exc
                retry_seconds = None
                for detail in error_data.get("details", []):
                    if detail.get("@type", "").endswith("RetryInfo"):
                        delay = str(detail.get("retryDelay", ""))
                        match = re.fullmatch(r"([0-9.]+)s", delay)
                        if match:
                            retry_seconds = float(match.group(1))
                if retry_seconds is None:
                    retry_seconds = min(60 * (2 ** attempts), 3600)
                attempts += 1
                print(
                    f"Gemini quota/rate limit for {scene.get('id')}; "
                    f"waiting {int(retry_seconds)} seconds before retry {attempts}.",
                    file=sys.stderr,
                )
                time.sleep(retry_seconds + 2)
                continue
            raise RuntimeError(f"Gemini HTTP {exc.code}: {message[:700]}") from exc
        except Exception as exc:
            raise RuntimeError(
                f"Gemini image generation failed for {scene.get('id')}: "
                f"{type(exc).__name__}: {exc}"
            ) from exc
    for candidate in data.get("candidates", []):
        for part in candidate.get("content", {}).get("parts", []):
            inline = part.get("inlineData") or part.get("inline_data") or {}
            encoded = inline.get("data")
            mime = inline.get("mimeType") or inline.get("mime_type") or "image/png"
            if not encoded:
                continue
            try:
                raw = base64.b64decode(encoded, validate=True)
            except Exception:
                continue
            if not raw:
                continue
            suffix = ".jpg" if "jpeg" in mime else ".webp" if "webp" in mime else ".png"
            assets_dir.mkdir(parents=True, exist_ok=True)
            filename = f"gemini_{index:02d}{suffix}"
            destination = assets_dir / filename
            destination.write_bytes(raw)
            return {
                "file": str(destination), "filename": filename,
                "title": f"Gemini AI illustration — {scene.get('id')}",
                "description_url": "", "artist": "Generated with Gemini API",
                "license": "Generated content; review Google's applicable terms",
                "license_url": "https://ai.google.dev/gemini-api/terms",
                "description": prompt, "search_query": prompt,
                "source": "Gemini API", "image_id": f"gemini:{scene.get('id')}",
            }
    print(f"Gemini returned no image data for {scene.get('id')}.", file=sys.stderr)
    return None


def commons_image_for_scene(scene: dict, script: dict, index: int, assets_dir: Path,
                            used_image_ids: set[str] | None = None) -> dict | None:
    """Search Commons using both generator and list search APIs; record only reusable images."""
    subject = str(script.get("primary_person") or script.get("title") or "").strip()
    title = str(script.get("title") or "").strip()
    purpose = str(scene.get("purpose") or "").strip()
    queries = list(dict.fromkeys(
        query for query in (
            *image_subject_terms(script),
            f"{subject} Vietnam" if subject else "",
            title,
            f"{subject} {purpose}" if subject and purpose else "",
        ) if query
    ))
    seen_titles = set()
    used_image_ids = used_image_ids if used_image_ids is not None else set()

    def usable_image(page: dict, query: str) -> dict | None:
        page_title = page.get("title", "")
        if not page_title or page_title in seen_titles or page_title in used_image_ids:
            return None
        seen_titles.add(page_title)
        info = (page.get("imageinfo") or [{}])[0]
        metadata = info.get("extmetadata") or {}
        descriptive_text = " ".join([
            page_title,
            clean_metadata((metadata.get("ImageDescription") or {}).get("value")),
            clean_metadata((metadata.get("ObjectName") or {}).get("value")),
        ])
        if not image_matches_subject(descriptive_text, script):
            return None
        allowed, license_name = reusable_commons_license(metadata)
        url = info.get("thumburl") or info.get("url")
        if not allowed or not url:
            return None
        suffix = Path(urllib.parse.urlparse(url).path).suffix.lower()
        if suffix not in {".jpg", ".jpeg", ".png", ".webp"}:
            return None
        request = urllib.request.Request(
            url, headers={"User-Agent": "Story-Studio-Free-Auto-Production/1.0"}
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                if not response.headers.get("Content-Type", "").lower().startswith("image/"):
                    return None
                payload = response.read(8 * 1024 * 1024 + 1)
            if len(payload) > 8 * 1024 * 1024 or not payload:
                return None
        except Exception:
            return None
        assets_dir.mkdir(parents=True, exist_ok=True)
        filename = f"commons_{index:02d}{suffix}"
        destination = assets_dir / filename
        destination.write_bytes(payload)

        def meta(key: str) -> str:
            return clean_metadata((metadata.get(key) or {}).get("value"))

        return {
            "file": str(destination), "filename": filename, "title": page_title,
            "description_url": info.get("descriptionurl", ""),
            "artist": meta("Artist") or meta("Credit") or "Không ghi rõ trong metadata",
            "license": license_name, "license_url": meta("LicenseUrl"),
            "description": meta("ImageDescription"), "search_query": query,
            "image_id": page_title,
        }

    for query in queries:
        # First try generator=search, which returns image metadata in one request.
        params = urllib.parse.urlencode({
            "action": "query", "generator": "search", "gsrsearch": query,
            "gsrnamespace": "6", "gsrlimit": "20", "prop": "imageinfo",
            "iiprop": "url|extmetadata", "iiurlwidth": "1600",
            "iiextmetadatafilter": "LicenseShortName|UsageTerms|Artist|Credit|LicenseUrl|AttributionRequired|ImageDescription",
            "format": "json",
        })
        data = http_json("https://commons.wikimedia.org/w/api.php?" + params)
        pages = data.get("query", {}).get("pages", {})
        for page in sorted(pages.values(), key=lambda item: item.get("index", 999)):
            item = usable_image(page, query)
            if item:
                return item

        # Fallback to list=search, then request metadata for the returned file titles.
        search_params = urllib.parse.urlencode({
            "action": "query", "list": "search", "srsearch": query,
            "srnamespace": "6", "srlimit": "20", "format": "json",
        })
        search_data = http_json("https://commons.wikimedia.org/w/api.php?" + search_params)
        titles = [
            item.get("title") for item in search_data.get("query", {}).get("search", [])
            if item.get("title")
        ]
        for offset in range(0, len(titles), 10):
            batch = titles[offset:offset + 10]
            if not batch:
                continue
            info_params = urllib.parse.urlencode({
                "action": "query", "titles": "|".join(batch), "prop": "imageinfo",
                "iiprop": "url|extmetadata", "iiurlwidth": "1600",
                "iiextmetadatafilter": "LicenseShortName|UsageTerms|Artist|Credit|LicenseUrl|AttributionRequired|ImageDescription",
                "format": "json",
            })
            info_data = http_json("https://commons.wikimedia.org/w/api.php?" + info_params)
            info_pages = info_data.get("query", {}).get("pages", {})
            for page in info_pages.values():
                item = usable_image(page, query)
                if item:
                    return item
    return None

def scene_image_queries(scene: dict, script: dict) -> list[str]:
    """Return subject-specific, scene-specific searches instead of repeating one query."""
    subject = str(script.get("primary_person") or script.get("title") or "").strip()
    normalized = normalize_image_text(subject)
    scene_id = str(scene.get("id") or "")
    specialized = {
        "nha trieu": {
            "S01": ["Zhao Tuo portrait", "Triệu Đà portrait"],
            "S02": ["Nanyue kingdom ancient map", "Nam Việt cổ bản đồ"],
            "S03": ["Nanyue tomb artifacts museum", "Nanyue archaeological artifacts"],
            "S04": ["Nanyue palace archaeological site", "Nanyue historical relics"],
        },
        "quan doi nhan dan viet nam": {
            "S01": ["Vietnam People's Army historical soldiers"],
            "S02": ["Vietnam military history archive"],
            "S03": ["Vietnam People's Army historical battle archive"],
            "S04": ["Vietnam military memorial historical"],
        },
    }
    queries = specialized.get(normalized, {}).get(scene_id, [])
    queries += [f"{subject} {scene.get('purpose', '')}".strip(), subject]
    return list(dict.fromkeys(q for q in queries if q))


def openverse_image_for_scene(scene: dict, script: dict, index: int, assets_dir: Path,
                              used_image_ids: set[str] | None = None) -> dict | None:
    """Search scene-specific licensed images and skip any asset already used in this video."""
    subject = str(script.get("primary_person") or script.get("title") or "").strip()
    queries = scene_image_queries(scene, script)
    used_image_ids = used_image_ids if used_image_ids is not None else set()
    allowed_licenses = {"cc0", "pdm", "by", "by-sa"}
    for query in queries:
        params = urllib.parse.urlencode({
            "q": query, "page_size": "20",
            "license": "cc0,pdm,by,by-sa",
            "license_type": "commercial,modification",
            "filter_dead": "true", "mature": "false",
        })
        data = http_json("https://api.openverse.org/v1/images/?" + params)
        for item in data.get("results", []):
            descriptive_text = " ".join(str(item.get(key) or "") for key in
                                        ("title", "description"))
            if not image_matches_subject(descriptive_text, script):
                continue
            image_id = str(item.get("id") or item.get("foreign_landing_url") or item.get("url") or "")
            if not image_id or image_id in used_image_ids:
                continue
            license_code = str(item.get("license") or "").lower()
            if license_code not in allowed_licenses:
                continue
            url = item.get("url") or item.get("thumbnail")
            if not url or not str(url).startswith("https://"):
                continue
            request = urllib.request.Request(
                url, headers={"User-Agent": "Story-Studio-Free-Auto-Production/1.0"}
            )
            try:
                with urllib.request.urlopen(request, timeout=30) as response:
                    content_type = response.headers.get("Content-Type", "").lower()
                    if not content_type.startswith("image/"):
                        continue
                    payload = response.read(8 * 1024 * 1024 + 1)
                if not payload or len(payload) > 8 * 1024 * 1024:
                    continue
            except Exception:
                continue
            suffix = Path(urllib.parse.urlparse(url).path).suffix.lower()
            if suffix not in {".jpg", ".jpeg", ".png", ".webp"}:
                suffix = {"image/jpeg": ".jpg", "image/png": ".png",
                          "image/webp": ".webp"}.get(content_type.split(";")[0], ".jpg")
            assets_dir.mkdir(parents=True, exist_ok=True)
            filename = f"openverse_{index:02d}{suffix}"
            destination = assets_dir / filename
            destination.write_bytes(payload)
            return {
                "file": str(destination), "filename": filename,
                "title": item.get("title") or "Không có tiêu đề",
                "description_url": item.get("foreign_landing_url") or item.get("detail_url") or "",
                "artist": item.get("creator") or "Không rõ tác giả",
                "license": f"CC {license_code.upper()} {item.get('license_version') or ''}".strip(),
                "license_url": item.get("license_url") or "",
                "description": item.get("attribution") or "",
                "search_query": query, "source": "Openverse", "image_id": image_id,
            }
    return None


def find_reusable_image(scene: dict, script: dict, index: int, assets_dir: Path,
                        used_image_ids: set[str] | None = None) -> dict | None:
    """Try Commons then Openverse as a legacy fallback when Gemini is not configured."""
    try:
        image = commons_image_for_scene(scene, script, index, assets_dir, used_image_ids)
    except Exception:
        image = None
    if image:
        image["source"] = "Wikimedia Commons"
        return image
    try:
        return openverse_image_for_scene(scene, script, index, assets_dir, used_image_ids)
    except Exception:
        return None


def collect_commons_images(storyboard: dict, script: dict, project_dir: Path) -> tuple[dict, list[dict]]:
    import os

    gemini_configured = bool(os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"))
    images = {}
    credits = []
    failures = []
    used_image_ids: set[str] = set()
    for index, shot in enumerate(storyboard["shots"], start=1):
        try:
            item = generate_gemini_image(shot, script, index, project_dir / "assets")
            # When a Gemini key is configured, never silently replace a failed
            # generated illustration with unrelated stock/licensed photography.
            if item is None and not gemini_configured:
                item = find_reusable_image(shot, script, index, project_dir / "assets", used_image_ids)
        except Exception as exc:
            item = None
            failures.append(f"- {shot['id']}: lỗi tạo hình Gemini: {type(exc).__name__}: {exc}")
        if item:
            unique_id = str(item.get("image_id") or item.get("description_url") or item.get("file"))
            if unique_id in used_image_ids:
                item = None
            else:
                used_image_ids.add(unique_id)
        if item:
            images[shot["id"]] = item["file"]
            credits.append(item)
        else:
            reason = (
                "Gemini không tạo được ảnh; kiểm tra model, hạn mức và trạng thái API key."
                if gemini_configured else
                "Chưa cấu hình Gemini API key và không tìm được ảnh có giấy phép phù hợp."
            )
            failures.append(f"- {shot['id']}: {reason}")
    lines = [
        "# Ghi công hình ảnh", "",
        ("Minh họa được tạo bằng Gemini API." if gemini_configured else
         "Chưa cấu hình Gemini API; ảnh dự phòng có thể đến từ Wikimedia Commons/Openverse và cần kiểm tra giấy phép trước khi đăng."), "",
    ]
    for item in credits:
        lines.extend([
            f"## {item['filename']}", f"- Nguồn tìm kiếm: {item.get('source', 'Wikimedia Commons')}", f"- Tệp: {item['title']}",
            f"- Tác giả/ghi công: {item['artist']}", f"- Giấy phép: {item['license'] or 'Không rõ'}",
            f"- Trang tệp: {item['description_url']}",
            f"- Liên kết giấy phép: {item['license_url'] or 'Xem trang tệp'}", "",
        ])
    if failures:
        lines.extend(["## Cảnh chưa có ảnh", *failures, ""])
    if not credits:
        lines.append("Không tìm được ảnh có giấy phép phù hợp từ Wikimedia Commons hoặc Openverse; video dùng thẻ chữ dự phòng.")
    (project_dir / "IMAGE_CREDITS.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return images, credits


def render_image_clip(image_path: Path, shot: dict, index: int, project_dir: Path, duration: float) -> Path:
    ffmpeg = probe_tool("ffmpeg")
    clip = project_dir / "clips" / f"{shot['id']}.mp4"
    clip.parent.mkdir(parents=True, exist_ok=True)
    caption = project_dir / "assets" / f"caption_{index:02d}.txt"
    caption.write_text(" ".join(str(shot.get("text", "")).split())[:180], encoding="utf-8")
    caption_path = ffmpeg_escape(str(caption.resolve()))
    filters = (
        "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,"
        "zoompan=z='min(zoom+0.0007,1.06)':d=90:s=1080x1920:fps=30,"
        "drawbox=x=0:y=1450:w=1080:h=470:color=black@0.58:t=fill,"
        f"drawtext=fontfile=/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf:"
        f"textfile='{caption_path}':fontcolor=white:fontsize=42:"
        "x=70:y=1500:line_spacing=12:borderw=2:bordercolor=black"
    )
    subprocess.run([
        ffmpeg, "-v", "error", "-y", "-loop", "1", "-i", str(image_path),
        "-t", f"{duration:.3f}", "-vf", filters, "-r", "30",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-an", str(clip),
    ], check=True)
    return clip


def generate_voiceover(text: str, project_dir: Path, voice: str | None) -> Path | None:
    """Generate Vietnamese narration with retry and an alternate Edge voice."""
    if not voice or not text.strip():
        return None
    import asyncio
    import time
    import edge_tts

    output = project_dir / "voiceover.mp3"
    alternate = "vi-VN-HoaiMyNeural" if voice != "vi-VN-HoaiMyNeural" else "vi-VN-NamMinhNeural"
    errors = []
    for selected_voice in dict.fromkeys((voice, alternate)):
        for attempt in range(2):
            try:
                output.unlink(missing_ok=True)
                asyncio.run(edge_tts.Communicate(text, selected_voice).save(str(output)))
                if output.is_file() and output.stat().st_size > 1000:
                    print(f"Voiceover generated with {selected_voice}.", file=sys.stderr)
                    return output
                errors.append(f"{selected_voice}: empty audio response")
            except Exception as exc:
                errors.append(f"{selected_voice} attempt {attempt + 1}: {exc}")
                if attempt == 0:
                    time.sleep(2)
    print("Voiceover unavailable after retries; continuing without audio: " + " | ".join(errors[-4:]),
          file=sys.stderr)
    return None


def media_duration(path: Path) -> float | None:
    ffprobe = probe_tool("ffprobe")
    if not ffprobe:
        return None
    try:
        value = subprocess.check_output([
            ffprobe, "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", str(path),
        ], text=True).strip()
        duration = float(value)
        return duration if duration > 0 else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None

def render_video(project_dir: Path, storyboard: dict, script_text: str, script: dict | None = None, voice: str | None = "vi-VN-NamMinhNeural") -> dict:
    ffmpeg = probe_tool("ffmpeg")
    ffprobe = probe_tool("ffprobe")
    if not ffmpeg or not ffprobe:
        return {"status": "blocked", "reason": "ffmpeg or ffprobe unavailable"}

    images, credits = collect_commons_images(storyboard, script or {}, project_dir)
    import os
    if (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")) and len(images) != len(storyboard["shots"]):
        return {
            "status": "blocked",
            "reason": "Gemini chưa tạo đủ ảnh cho mọi phân cảnh; dừng dựng để không thay ảnh AI bằng thẻ chữ/ảnh stock.",
            "visual_source": "Gemini API",
            "generated_images": len(images),
            "required_images": len(storyboard["shots"]),
            "commons_images": 0,
            "reusable_images": 0,
        }
    audio_path = generate_voiceover(script_text, project_dir, voice)
    base_duration = sum(float(s["end"]) - float(s["start"]) for s in storyboard["shots"])
    audio_duration = media_duration(audio_path) if audio_path else None
    duration = audio_duration or base_duration
    time_scale = duration / base_duration if base_duration else 1.0
    clips = []
    concat = project_dir / "concat.txt"
    for index, shot in enumerate(storyboard["shots"], start=1):
        shot_duration = (float(shot["end"]) - float(shot["start"])) * time_scale
        image_path = images.get(shot["id"])
        if image_path and Path(image_path).is_file():
            clip = render_image_clip(Path(image_path), shot, index, project_dir, shot_duration)
        else:
            card = render_text_card(shot["text"], index, project_dir, shot_duration)
            clip = project_dir / "clips" / f"{shot['id']}.mp4"
            clip.parent.mkdir(parents=True, exist_ok=True)
            command = [
                ffmpeg, "-v", "error", "-y", "-loop", "1", "-i", str(card),
                "-t", f"{shot_duration:.3f}", "-vf",
                "scale=1080:1920,zoompan=z='min(zoom+0.0008,1.08)':d=90:s=1080x1920:fps=30,format=yuv420p",
                "-r", "30", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-an", str(clip),
            ]
            subprocess.run(command, check=True)
        clips.append(clip)
    concat.write_text(
        "".join(f"file '{clip.as_posix()}'\n" for clip in clips), encoding="utf-8"
    )
    final = project_dir / "final.mp4"
    final_command = [
        ffmpeg, "-v", "error", "-y", "-f", "concat", "-safe", "0",
        "-i", str(concat),
    ]
    if audio_path:
        final_command += ["-i", str(audio_path), "-map", "0:v:0", "-map", "1:a:0",
                          "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest"]
    else:
        final_command += ["-c:v", "copy", "-an"]
    final_command += ["-t", f"{duration:.3f}", "-movflags", "+faststart", str(final)]
    subprocess.run(final_command, check=True)
    if audio_path:
        scaled_shots = [
            {**shot, "start": float(shot["start"]) * time_scale,
             "end": float(shot["end"]) * time_scale}
            for shot in storyboard["shots"]
        ]
        (project_dir / "subtitles.srt").write_text(write_subtitles(scaled_shots), encoding="utf-8")
    return {
        "status": "rendered", "file": str(final), "duration_seconds": duration,
        "audio": str(audio_path) if audio_path else "unavailable; video rendered silently",
        "voice": voice if audio_path else None,
        "subtitles": "SRT exported and synced to narration" if audio_path else "SRT exported separately",
        "visual_source": (
            "Wikimedia Commons + Openverse" if
            {item.get("source") for item in credits} == {"Wikimedia Commons", "Openverse"}
            else next(iter({item.get("source") for item in credits}), "text cards fallback")
        ),
        "commons_images": sum(1 for item in credits if item.get("source") == "Wikimedia Commons"),
        "reusable_images": len(images),
        "image_sources": sorted({item.get("source", "Wikimedia Commons") for item in credits}),
        "image_credits": str(project_dir / "IMAGE_CREDITS.md"),
        "verification": "local FFmpeg render; image licences and attribution listed in IMAGE_CREDITS.md",
    }

def update_state(project_dir: Path, state: dict) -> None:
    state["updated_at"] = utc_stamp()
    save_json(project_dir / "state.json", state)


def run(args: argparse.Namespace) -> int:
    output_root = args.output_root.resolve()
    candidates = discover(args.limit, online=not args.offline)
    if args.offline:
        for candidate in candidates:
            candidate["verification"] = {"status": "not_checked", "reason": "offline mode"}
    else:
        candidates = verify_candidates(candidates)
    selected = choose_candidate(candidates)
    project_dir = output_root / f"{utc_stamp()[:10]}-{safe_project_name(selected['id'])}"
    project_dir.mkdir(parents=True, exist_ok=True)

    state = load_json(project_dir / "state.json", {
        "pipeline": "story-studio-auto-production",
        "version": 1,
        "created_at": utc_stamp(),
        "completed_stages": [],
    })
    state["selected_topic"] = selected
    state.pop("blocked_stage", None)
    state.pop("blocked_reason", None)
    state["current_stage"] = "discover"
    update_state(project_dir, state)

    save_json(project_dir / "candidates.json", {"candidates": candidates})
    if "discover" not in state["completed_stages"]:
        state["completed_stages"].append("discover")
    verification_ok = selected.get("verification", {}).get("status") == "available"
    if verification_ok and "verify" not in state["completed_stages"]:
        state["completed_stages"].append("verify")

    script = build_script(selected)
    save_json(project_dir / "script.json", script)
    (project_dir / "script.txt").write_text(script["script"] + "\n", encoding="utf-8")
    if "write" not in state["completed_stages"]:
        state["completed_stages"].append("write")
    update_state(project_dir, state)

    storyboard = write_prompts({"script": script})
    save_json(project_dir / "storyboard.json", storyboard)
    (project_dir / "subtitles.srt").write_text(write_subtitles(storyboard["shots"]), encoding="utf-8")
    (project_dir / "IMAGE_PROMPTS.md").write_text(
        "\n\n".join(
            f"## {shot['id']} — {shot['start']:.1f}s–{shot['end']:.1f}s\n{shot['image_prompt']}"
            for shot in storyboard["shots"]
        ) + "\n",
        encoding="utf-8",
    )
    (project_dir / "STORYBOARD.md").write_text(
        "\n".join([
            f"# {storyboard['title']}",
            f"画风：{storyboard['style']}",
            "",
            *[
                f"## {s['id']} ({s['start']:.1f}s-{s['end']:.1f}s)\n{s['text']}\n\n提示词：{s['image_prompt']}"
                for s in storyboard["shots"]
            ],
        ]),
        encoding="utf-8",
    )
    if "storyboard" not in state["completed_stages"]:
        state["completed_stages"].append("storyboard")
    update_state(project_dir, state)

    sources = script["sources"]
    (project_dir / "SOURCES.md").write_text(
        "\n".join([
            "# 来源与核验记录",
            "",
            f"- 选题：{script['title']}",
            f"- 风险：{script['risk']}",
            f"- 核验状态：{script['confirmed']}",
            f"- 假设边界：{script['hypothesis']}",
            "",
            "## 可核查来源",
            *[f"- {source}" for source in sources],
        ]) + "\n",
        encoding="utf-8",
    )

    if args.render:
        render = render_video(project_dir, storyboard, script["script"], script, args.voice)
        save_json(project_dir / "render.json", render)
        if render["status"] == "rendered":
            if "render" not in state["completed_stages"]:
                state["completed_stages"].append("render")
        else:
            state["blocked_stage"] = "render"
            state["blocked_reason"] = render.get("reason", "render failed")
    else:
        state["blocked_stage"] = "render"
        state["blocked_reason"] = "FFmpeg rendering was not requested"

    if not verification_ok:
        state["verification_status"] = selected.get("verification", {}).get("status", "not_checked")
        state["verification_warning"] = (
            "Historical source verification was not completed; treat the script as a draft."
        )
        if state.get("blocked_stage") is None or state.get("blocked_stage") == "render":
            state["blocked_stage"] = "verify"
            state["blocked_reason"] = state["verification_warning"]
    else:
        state["verification_status"] = "available"
    state["current_stage"] = (
        "complete" if "render" in state["completed_stages"] and verification_ok else "blocked"
    )
    update_state(project_dir, state)

    print(json.dumps({
        "project": str(project_dir),
        "selected": selected["title"],
        "completed_stages": state["completed_stages"],
        "current_stage": state["current_stage"],
        "blocked_stage": state.get("blocked_stage"),
        "blocked_reason": state.get("blocked_reason"),
        "output": str(project_dir / "final.mp4") if (project_dir / "final.mp4").is_file() else None,
        "render_diagnostics": {
            "visual_source": load_json(project_dir / "render.json").get("visual_source"),
            "commons_images": load_json(project_dir / "render.json").get("commons_images", 0),
            "reusable_images": load_json(project_dir / "render.json").get("reusable_images", 0),
            "image_sources": load_json(project_dir / "render.json").get("image_sources", []),
            "audio": load_json(project_dir / "render.json").get("audio"),
            "duration_seconds": load_json(project_dir / "render.json").get("duration_seconds"),
        } if (project_dir / "render.json").is_file() else None,
    }, ensure_ascii=False, indent=2))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-root", type=Path, default=ROOT / "projects/auto-production")
    parser.add_argument("--limit", type=int, default=8)
    parser.add_argument("--offline", action="store_true", help="Use only the installed catalog; skip online discovery and verification")
    parser.add_argument("--render", dest="render", action="store_true", default=True, help="Render a vertical MP4 with Commons images when available (default)")
    parser.add_argument("--no-render", dest="render", action="store_false", help="Skip MP4 rendering")
    parser.add_argument("--voice", choices=["vi-VN-NamMinhNeural", "vi-VN-HoaiMyNeural"],
                        default="vi-VN-NamMinhNeural", help="Vietnamese Edge TTS voice")
    parser.add_argument("--no-voice", dest="voice", action="store_const", const=None,
                        help="Render without online narration")
    args = parser.parse_args()
    try:
        return run(args)
    except (OSError, RuntimeError, subprocess.SubprocessError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())