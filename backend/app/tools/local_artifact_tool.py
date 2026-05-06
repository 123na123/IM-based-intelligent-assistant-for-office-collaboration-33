import html
import json
import re
import shutil
import subprocess
import uuid
from pathlib import Path
from typing import Any

from app.config import get_settings
from app.models.schemas import Artifact, SlideDeck, TaskState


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
        deck = self._coerce_deck(title, slides)
        return self.save_reveal_deck(deck)

    def save_reveal_deck(self, deck: dict[str, Any] | SlideDeck) -> Artifact:
        deck = self._coerce_deck("AgentPilot Slides", deck)
        title = deck.title
        path = self.dir / f"{self._safe_name(title)}-{uuid.uuid4().hex[:8]}.html"
        document = self.render_reveal_deck(deck)
        path.write_text(document, encoding="utf-8")
        json_artifact = self.save_slide_deck_json(deck)
        pptx_result = self._render_pptx(deck)
        metadata = {
            "local_path": str(path),
            "slide_deck": deck.model_dump(mode="json"),
            "deck_json_url": json_artifact.url,
            "deck_json_path": json_artifact.metadata.get("local_path"),
            "page_count": len(deck.pages),
            "provider": "local",
        }
        if pptx_result.get("url"):
            metadata["pptx_url"] = pptx_result["url"]
            metadata["pptx_path"] = pptx_result["path"]
        if pptx_result.get("fallback_reason"):
            metadata["pptx_fallback_reason"] = pptx_result["fallback_reason"]
        return Artifact(
            artifact_id=uuid.uuid4().hex,
            artifact_type="slides",
            title=title,
            url=self._url(path),
            preview=json.dumps(deck.model_dump(mode="json"), ensure_ascii=False)[:1200],
            content=document,
            metadata=metadata,
        )

    def save_marp_deck(self, deck: dict[str, Any] | SlideDeck) -> Artifact:
        deck = self._coerce_deck("AgentPilot Slides", deck)
        path = self.dir / f"{self._safe_name(deck.title)}-{uuid.uuid4().hex[:8]}.md"
        lines = ["---", "marp: true", f"title: {deck.title}", "paginate: true", "---", ""]
        for page in deck.pages:
            lines.extend([f"# {page.title}", ""])
            lines.extend(f"- {item}" for item in page.bullets)
            if page.speaker_notes:
                lines.extend(["", "<!--", page.speaker_notes, "-->"])
            lines.extend(["", "---", ""])
        content = "\n".join(lines)
        path.write_text(content, encoding="utf-8")
        return Artifact(
            artifact_id=uuid.uuid4().hex,
            artifact_type="slides_marp",
            title=f"{deck.title} Marp",
            url=self._url(path),
            preview=content[:1200],
            content=content,
            metadata={"local_path": str(path), "slide_deck": deck.model_dump(mode="json")},
        )

    def save_slide_deck_json(self, deck: dict[str, Any] | SlideDeck) -> Artifact:
        deck = self._coerce_deck("AgentPilot Slides", deck)
        path = self.dir / f"{self._safe_name(deck.title)}-{uuid.uuid4().hex[:8]}.json"
        content = json.dumps(deck.model_dump(mode="json"), ensure_ascii=False, indent=2)
        path.write_text(content, encoding="utf-8")
        return Artifact(
            artifact_id=uuid.uuid4().hex,
            artifact_type="slide_deck_json",
            title=f"{deck.title} JSON",
            url=self._url(path),
            preview=content[:1200],
            content=content,
            metadata={"local_path": str(path), "slide_deck": deck.model_dump(mode="json")},
        )

    def render_reveal_deck(self, deck: dict[str, Any] | SlideDeck) -> str:
        deck = self._coerce_deck("AgentPilot Slides", deck)
        sections = []
        for index, slide in enumerate(deck.pages, start=1):
            bullets = "".join(f"<li><span>{html.escape(str(item))}</span></li>" for item in slide.bullets[:6])
            notes = html.escape(str(slide.speaker_notes or ""))
            visual = html.escape(str(slide.visual_hint or slide.slide_type))
            diagram = f"<pre class='diagram'>{html.escape(slide.diagram_code)}</pre>" if slide.diagram_code else ""
            sections.append(
                f"<section class='slide slide-{index % 4}'>"
                f"<div class='chrome'><span>{visual}</span><strong>{slide.page}</strong></div>"
                f"<div class='content'><h1>{html.escape(slide.title)}</h1><ul>{bullets}</ul>{diagram}</div>"
                f"<aside>{notes}</aside></section>"
            )
        body = "\n".join(sections)
        return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(deck.title)}</title>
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
.diagram{{margin-top:20px;padding:18px;border:1px dashed rgba(255,255,255,.25);background:rgba(0,0,0,.22);white-space:pre-wrap;color:#e0f2fe}}
.slide-1{{--a:#a78bfa;--b:#f472b6;--c:#38bdf8}}.slide-2{{--a:#34d399;--b:#fbbf24;--c:#60a5fa}}.slide-3{{--a:#fb7185;--b:#facc15;--c:#2dd4bf}}
@media(max-width:760px){{.deck{{padding:10px 0}}.slide{{width:100vw;margin:0 0 12px;padding:28px 22px;aspect-ratio:auto;min-height:680px}}.content{{width:100%;margin-top:28px}}h1{{font-size:32px}}ul{{grid-template-columns:1fr}}li{{font-size:18px;min-height:auto}}aside{{left:22px;right:22px;font-size:13px}}}}
</style></head><body><main class="deck">{body}</main></body></html>"""

    def _render_pptx(self, deck: SlideDeck) -> dict[str, str]:
        node = shutil.which("node")
        script = Path(__file__).resolve().parents[3] / "scripts" / "render_pptx.mjs"
        if not node:
            return {"fallback_reason": "node is not available"}
        if not script.exists():
            return {"fallback_reason": "scripts/render_pptx.mjs is missing"}
        json_path = self.dir / f"{self._safe_name(deck.title)}-{uuid.uuid4().hex[:8]}-pptx.json"
        pptx_path = self.dir / f"{self._safe_name(deck.title)}-{uuid.uuid4().hex[:8]}.pptx"
        json_path.write_text(json.dumps(deck.model_dump(mode="json"), ensure_ascii=False), encoding="utf-8")
        try:
            proc = subprocess.run([node, str(script), str(json_path), str(pptx_path)], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90)
        except Exception as exc:
            return {"fallback_reason": f"pptx render failed: {exc}"}
        if proc.returncode != 0 or not pptx_path.exists():
            return {"fallback_reason": (proc.stderr or proc.stdout or "pptx render failed")[-500:]}
        return {"path": str(pptx_path), "url": self._url(pptx_path)}

    def _coerce_deck(self, title: str, value: dict[str, Any] | SlideDeck) -> SlideDeck:
        if isinstance(value, SlideDeck):
            return value
        raw_pages = value.get("pages") or value.get("slides") or []
        pages = []
        for index, item in enumerate(raw_pages if isinstance(raw_pages, list) else [], start=1):
            if isinstance(item, dict):
                slide_type = item.get("slide_type") or ("cover" if index == 1 else "summary" if index == len(raw_pages) else "solution")
                if slide_type not in {"cover", "agenda", "problem", "solution", "architecture", "timeline", "comparison", "summary", "qa"}:
                    slide_type = "solution"
                pages.append(
                    {
                        "page": item.get("page") or index,
                        "title": item.get("title") or f"Slide {index}",
                        "slide_type": slide_type,
                        "bullets": item.get("bullets") or item.get("points") or [],
                        "speaker_notes": item.get("speaker_notes") or item.get("notes"),
                        "visual_hint": item.get("visual_hint"),
                        "diagram_code": item.get("diagram_code"),
                    }
                )
        if not pages:
            pages = [{"page": 1, "title": title, "slide_type": "cover", "bullets": ["No slide content generated"], "speaker_notes": None, "visual_hint": None, "diagram_code": None}]
        return SlideDeck(
            title=str(value.get("title") or title),
            audience=value.get("audience"),
            duration_minutes=value.get("duration_minutes"),
            theme=str(value.get("theme") or "clean"),
            pages=pages,
            metadata=value.get("metadata") if isinstance(value.get("metadata"), dict) else {},
        )

    def save_delivery_summary(self, task: TaskState) -> Artifact:
        lines = [f"# {task.title} delivery summary", "", f"Status: {task.status}", ""]
        for artifact in task.artifacts:
            lines.append(f"- {artifact.title}: {artifact.url}")
        content = "\n".join(lines)
        return self.save_markdown("AgentPilot delivery summary", content, "summary")
