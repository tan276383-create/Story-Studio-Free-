# Free stack & substitutions

| Upstream component | Free-first path | Reality / limitation |
|---|---|---|
| Agent (Codex / Claude Code) | Any agent with an actual free allowance; optional manual workflow | Free quotas change. No API key is bundled. |
| Doubao TTS | Bring your own MP3, record voice, or test local Piper TTS | Voice quality/language coverage varies. No paid cloud TTS calls. |
| Coli / sherpa-onnx | Keep optional; use Whisper/sherpa local only if CPU/RAM permits | First model download can be large and slow in Codespaces. |
| Image generation API | Storyboard + prompts first; use a provider's explicitly free credits if available | Never assume free credits renew; no hidden paid fallback. |
| Jianying Pro / pyJianYingDraft | FFmpeg slideshow MP4 from still images + voice + subtitles | Not equivalent to editable Jianying project or real AI animation. |
| Video generation | Omit by default; only test services with clearly stated free credits | No stable unlimited free Seedance-equivalent API is assumed. |

## Safety defaults
- Do not request or store payment details.
- Do not place API keys in Git, README, project files, or chat.
- Do not call paid endpoints or enable automatic paid fallback.
- Stop and ask before any provider that requests billing.
- Keep generated media in a project/output directory, not inside the skill source.
