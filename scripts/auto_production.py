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


def wikipedia_extract(title: str) -> dict:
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
    data = http_json("https://zh.wikipedia.org/w/api.php?" + params)
    pages = data.get("query", {}).get("pages", {})
    page = next(iter(pages.values()), {})
    if not page or page.get("missing"):
        return {"status": "missing", "title": title}
    return {
        "status": "available",
        "title": page.get("title", title),
        "extract": page.get("extract", ""),
        "thumbnail": page.get("thumbnail", {}).get("source"),
        "url": f"https://zh.wikipedia.org/wiki/{urllib.parse.quote(page.get('title', title), safe='')}",
    }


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


def discover(limit: int = 8) -> list[dict]:
    records = json.loads(CATALOG.read_text(encoding="utf-8"))
    ranked = sorted(records, key=lambda r: (-candidate_score(r), r["id"]))
    return [
        {
            "id": r["id"],
            "title": r["title"],
            "people": r.get("people", []),
            "era": r.get("era"),
            "conflict": r.get("conflict"),
            "source_class": r.get("source_class"),
            "fact_status": r.get("fact_status"),
            "risk": r.get("risk"),
            "metrics": r.get("metrics"),
            "score": round(candidate_score(r), 3),
            "clean_path": r.get("clean_path"),
        }
        for r in ranked[:limit]
    ]


def verify_candidates(candidates: list[dict]) -> list[dict]:
    for candidate in candidates:
        people = candidate.get("people") or []
        primary = people[0] if people else candidate["title"]
        try:
            result = wikipedia_extract(primary)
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
    era = record.get("era") or "历史时期待核查"
    conflict = record.get("conflict") or "人物抉择与时代后果"
    verification = record.get("verification") or {}
    extract = verification.get("extract", "")
    safe_extract = " ".join(extract.split())[:360] if extract else ""
    hook = f"今天聊一个容易被低估的人：{primary}。"
    if era:
        hook += f"他的故事发生在{era}，而真正值得追问的不是名声，而是“{conflict}”。"
    body = (
        f"许多评价只抓住一个标签，却忽略了时代条件。"
        f"围绕{primary}展开时，要先区分有可靠记载的事实、后世解读和民间传说。"
    )
    if safe_extract:
        body += f"公开资料对他的基础介绍是：{safe_extract}"
    else:
        body += "由于本次没有获取到可核对的公开摘要，本期不添加未经来源支撑的生平细节。"
    risk = record.get("risk")
    body += (
        f"本期重点不把戏剧化概括当事实，而是说明：{conflict}。"
        f"因此，关于人物能力、引语和具体数字，只有在来源明确支持时才会使用。"
    )
    ending = (
        f"{primary}真正耐人寻味的地方，或许正是他在复杂处境中留下的选择。"
        "你认为，历史人物应当用成败评价，还是用时代无法提供的标准来要求他？"
    )
    source_note = verification.get("url")
    script = "\n".join([hook, body, ending])
    scenes = [
        {"id": "S01", "start": 0.0, "end": 4.0, "text": hook, "purpose": "hook"},
        {"id": "S02", "start": 4.0, "end": 12.0, "text": body[:max(1, len(body)//2)], "purpose": "context"},
        {"id": "S03", "start": 12.0, "end": 20.0, "text": body[len(body)//2:], "purpose": "verification"},
        {"id": "S04", "start": 20.0, "end": 28.0, "text": ending, "purpose": "closing"},
    ]
    return {
        "title": record["title"],
        "primary_person": primary,
        "era": era,
        "conflict": conflict,
        "risk": risk,
        "script": script,
        "script_sha256": hashlib.sha256(script.encode("utf-8")).hexdigest(),
        "sources": [source for source in [source_note] if source],
        "confirmed": "仅包含公开摘要和结构字段；未逐句核证",
        "hypothesis": "具体数字、引语、苦难场景未由来源支撑时不得加入",
        "scenes": scenes,
    }


def write_prompts(project: dict) -> dict:
    script = project["script"]
    result = []
    for scene in script["scenes"]:
        result.append({
            **scene,
            "image_prompt": (
                f"历史叙事竖版插图，人物：{script['primary_person']}，时代：{script['era']}，"
                f"场景：{scene['purpose']}，克制写实，准确服饰与器物，电影光影，无文字，"
                "不描绘未经证实的具体引语或表情，不现代化，不夸张。"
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
    text = text.replace("\n", " ")
    filter_text = ffmpeg_escape(text[:180])
    command = [
        "ffmpeg", "-v", "error", "-y",
        "-f", "lavfi", "-i", "color=c=0x111827:s=1080x1920:d=1",
        "-vf", (
            f"drawbox=x=0:y=0:w=1080:h=1920:color=0x111827@1:t=fill,"
            f"drawbox=x=80:y=280:w=920:h=1360:color=0x1F2937@1:t=fill,"
            f"drawtext=fontfile={font}:text='{filter_text}':"
            "fontcolor=white:fontsize=52:x=(w-text_w)/2:y=(h-text_h)/2:"
            "line_spacing=18:borderw=2:bordercolor=0x000000@0.5"
        ),
        "-frames:v", "1", str(image),
    ]
    subprocess.run(command, check=True)
    return image


def render_video(project_dir: Path, storyboard: dict, script_text: str) -> dict:
    ffmpeg = probe_tool("ffmpeg")
    ffprobe = probe_tool("ffprobe")
    if not ffmpeg or not ffprobe:
        return {"status": "blocked", "reason": "ffmpeg or ffprobe unavailable"}

    duration = sum(float(s["end"]) - float(s["start"]) for s in storyboard["shots"])
    clips = []
    concat = project_dir / "concat.txt"
    for index, shot in enumerate(storyboard["shots"], start=1):
        card = render_text_card(shot["text"], index, project_dir, float(shot["end"]) - float(shot["start"]))
        clip = project_dir / "clips" / f"{shot['id']}.mp4"
        clip.parent.mkdir(parents=True, exist_ok=True)
        shot_duration = float(shot["end"]) - float(shot["start"])
        command = [
            ffmpeg, "-v", "error", "-y", "-loop", "1", "-i", str(card),
            "-t", f"{shot_duration:.3f}", "-vf",
            "scale=1080:1920,zoompan=z='min(zoom+0.0008,1.08)':d=90:s=1080x1920:fps=30,format=yuv420p",
            "-r", "30", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-an", str(clip),
        ]
        subprocess.run(command, check=True)
        clips.append(clip)
    concat.write_text(
        "".join(f"file '{clip.as_posix()}'\n" for clip in clips),
        encoding="utf-8",
    )
    final = project_dir / "final.mp4"
    subprocess.run([
        ffmpeg, "-v", "error", "-y", "-f", "concat", "-safe", "0",
        "-i", str(concat), "-t", f"{duration:.3f}",
        "-c:v", "copy", "-movflags", "+faststart", str(final),
    ], check=True)
    result = {
        "status": "rendered",
        "file": str(final),
        "duration_seconds": duration,
        "audio": "none",
        "subtitles": "none",
        "verification": "generated by local FFmpeg from text cards",
    }
    return result


def update_state(project_dir: Path, state: dict) -> None:
    state["updated_at"] = utc_stamp()
    save_json(project_dir / "state.json", state)


def run(args: argparse.Namespace) -> int:
    output_root = args.output_root.resolve()
    candidates = discover(args.limit)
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
        render = render_video(project_dir, storyboard, script["script"])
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
        "output": str(project_dir / "final.mp4") if (project_dir / "final.mp4").is_file() else None,
    }, ensure_ascii=False, indent=2))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-root", type=Path, default=ROOT / "projects/auto-production")
    parser.add_argument("--limit", type=int, default=8)
    parser.add_argument("--offline", action="store_true", help="Do not make network verification requests")
    parser.add_argument("--render", action="store_true", help="Render an FFmpeg text-card MP4")
    args = parser.parse_args()
    try:
        return run(args)
    except (OSError, RuntimeError, subprocess.SubprocessError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
