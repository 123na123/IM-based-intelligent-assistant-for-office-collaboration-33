import html
import re
import uuid
from pathlib import Path
from typing import Any

from app.config import get_settings
from app.models.schemas import Artifact, TaskState


class LocalArtifactTool:
    def __init__(self) -> None:
        self.settings = get_settings()
        self.dir = self.settings.artifacts_dir

    def _safe_name(self, title: str) -> str:
        name = re.sub(r"[^a-zA-Z0-9\u4e00-\u9fa5_-]+", "-", title).strip("-")
        return name[:40] or "artifact"

    def _url(self, path: Path) -> str:
        return f"{self.settings.public_base_url}/artifacts/{path.name}"

    def save_markdown(self, title: str, content: str, artifact_type: str = "doc") -> Artifact:
        path = self.dir / f"{self._safe_name(title)}-{uuid.uuid4().hex[:8]}.md"
        path.write_text(content, encoding="utf-8")
        return Artifact(
            artifact_id=uuid.uuid4().hex,
            artifact_type=artifact_type,
            title=title,
            url=self._url(path),
            preview=content[:1200],
            content=content,
            metadata={"local_path": str(path)},
        )

    def save_slides_html(self, title: str, slides: dict[str, Any]) -> Artifact:
        path = self.dir / f"{self._safe_name(title)}-{uuid.uuid4().hex[:8]}.html"
        sections = []
        deck = slides.get("slides", [])
        for index, slide in enumerate(deck if isinstance(deck, list) else [], start=1):
            bullets = "".join(
                f"<li><span>{html.escape(str(item))}</span></li>"
                for item in (slide.get("bullets", []) or [])[:6]
            )
            notes = html.escape(str(slide.get("speaker_notes") or ""))
            kicker = html.escape(str(slide.get("kicker") or f"Slide {index:02d}"))
            page = html.escape(str(slide.get("page") or index))
            sections.append(
                f"<section class='slide slide-{index % 4}'>"
                f"<div class='chrome'><span>{kicker}</span><strong>{page}</strong></div>"
                f"<div class='content'><h1>{html.escape(str(slide.get('title', '')))}</h1><ul>{bullets}</ul></div>"
                f"<aside>{notes}</aside></section>"
            )
        body = "\n".join(sections)
        document = f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)}</title>
<style>
:root{{color-scheme:dark;--ink:#f8fafc;--muted:#bdd4e7;--line:rgba(255,255,255,.16);--a:#38bdf8;--b:#f59e0b;--c:#22c55e}}
*{{box-sizing:border-box}}body{{margin:0;background:#0a0f1c;color:var(--ink);font-family:Inter,Arial,'Microsoft YaHei',sans-serif;letter-spacing:0}}
.deck{{height:100vh;overflow:auto;scroll-snap-type:y mandatory;padding:22px 0}}
.slide{{width:min(calc(100vw - 32px),1200px);aspect-ratio:16/9;margin:0 auto 24px;padding:46px 58px;position:relative;overflow:hidden;scroll-snap-align:start;background:radial-gradient(circle at 78% 20%,rgba(56,189,248,.24),transparent 34%),linear-gradient(135deg,#111827 0%,#172033 54%,#0b1220 100%);border:1px solid var(--line);box-shadow:0 24px 70px rgba(0,0,0,.42)}}
.slide::before{{content:"";position:absolute;inset:0 0 auto 0;height:8px;background:linear-gradient(90deg,var(--a),var(--b),var(--c))}}
.slide::after{{content:"";position:absolute;right:-100px;bottom:-120px;width:360px;height:360px;border:1px solid rgba(255,255,255,.13);transform:rotate(18deg)}}
.chrome{{display:flex;justify-content:space-between;align-items:center;color:var(--muted);font-size:15px;text-transform:uppercase;letter-spacing:.08em;position:relative;z-index:1}}
.chrome strong{{font-size:22px;color:#fff;font-weight:700}}.content{{position:relative;z-index:1;width:min(850px,78%);margin-top:34px}}
h1{{font-size:48px;line-height:1.12;margin:0 0 30px;font-weight:800;letter-spacing:0}}
ul{{display:grid;grid-template-columns:1fr 1fr;gap:14px 18px;margin:0;padding:0;list-style:none}}
li{{min-height:72px;padding:16px 18px 16px 22px;border:1px solid rgba(255,255,255,.12);background:rgba(255,255,255,.07);backdrop-filter:blur(10px);font-size:22px;line-height:1.45;display:flex;align-items:center}}
li::before{{content:"";width:8px;height:34px;margin-right:14px;flex:none;background:var(--a)}}li span{{display:block}}
aside{{position:absolute;left:58px;right:58px;bottom:30px;color:#cbd5e1;font-size:16px;line-height:1.55;border-top:1px solid var(--line);padding-top:14px;z-index:1}}
.slide-1{{--a:#a78bfa;--b:#f472b6;--c:#38bdf8}}.slide-2{{--a:#34d399;--b:#fbbf24;--c:#60a5fa}}.slide-3{{--a:#fb7185;--b:#facc15;--c:#2dd4bf}}
@media(max-width:760px){{.deck{{padding:10px 0}}.slide{{width:100vw;margin:0 0 12px;padding:28px 22px;aspect-ratio:auto;min-height:680px}}.content{{width:100%;margin-top:28px}}h1{{font-size:32px}}ul{{grid-template-columns:1fr}}li{{font-size:18px;min-height:auto}}aside{{left:22px;right:22px;font-size:13px}}}}
</style></head><body><main class="deck">{body}</main></body></html>"""
        path.write_text(document, encoding="utf-8")
        return Artifact(
            artifact_id=uuid.uuid4().hex,
            artifact_type="slides",
            title=title,
            url=self._url(path),
            preview=str(slides),
            content=document,
            metadata={"local_path": str(path), "slides": slides},
        )

    def save_delivery_summary(self, task: TaskState) -> Artifact:
        lines = [f"# {task.title} delivery summary", "", f"Status: {task.status}", ""]
        for artifact in task.artifacts:
            lines.append(f"- {artifact.title}: {artifact.url}")
        content = "\n".join(lines)
        return self.save_markdown("AgentPilot delivery summary", content, "summary")
