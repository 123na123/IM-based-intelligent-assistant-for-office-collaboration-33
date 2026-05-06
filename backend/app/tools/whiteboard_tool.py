import html
import json
import uuid
from typing import Any

from app.config import get_settings
from app.models.schemas import Artifact, SlideDeck
from app.tools.lark_cli import LarkCLI
from app.tools.local_artifact_tool import LocalArtifactTool


class WhiteboardTool:
    def __init__(self) -> None:
        self.settings = get_settings()
        self.cli = LarkCLI()
        self.local = LocalArtifactTool()

    def create_from_slide_deck(self, deck: dict[str, Any] | SlideDeck) -> Artifact | None:
        deck = self.local._coerce_deck("Whiteboard", deck)
        pages = [page for page in deck.pages if self._is_whiteboard_page(page.visual_hint, page.slide_type)]
        if not pages:
            return None
        spec = "\n\n".join(self._page_to_mermaid(page) for page in pages)
        if self.settings.lark_cli_enabled:
            result = self.cli.run_with_input(["whiteboard", "+create", "--as", "user", "--title", f"{deck.title} Whiteboard", "--data", "-"], spec, timeout=90)
            if result.get("ok"):
                url = self._extract_url(result.get("stdout", ""))
                if url:
                    return Artifact(
                        artifact_id=uuid.uuid4().hex,
                        artifact_type="whiteboard",
                        title=f"{deck.title} Whiteboard",
                        url=url,
                        preview=spec[:1200],
                        content=spec,
                        metadata={"provider": "lark", "whiteboard_cli": result, "slide_deck_title": deck.title},
                    )
        return self._save_local_whiteboard(deck.title, spec)

    def _is_whiteboard_page(self, visual_hint: str | None, slide_type: str) -> bool:
        text = f"{visual_hint or ''} {slide_type}".lower()
        return any(word in text for word in ["flowchart", "architecture", "timeline", "mermaid", "流程", "架构", "时间线"])

    def _page_to_mermaid(self, page: Any) -> str:
        if page.diagram_code:
            return str(page.diagram_code)
        if page.slide_type == "timeline":
            lines = ["timeline", f"    title {page.title}"]
            for index, bullet in enumerate(page.bullets, start=1):
                lines.append(f"    Step {index} : {bullet}")
            return "\n".join(lines)
        direction = "LR" if page.slide_type in {"architecture", "comparison"} else "TD"
        lines = [f"flowchart {direction}", f"    A[{self._escape_node(page.title)}]"]
        previous = "A"
        for index, bullet in enumerate(page.bullets[:6], start=1):
            node = chr(ord("A") + index)
            lines.append(f"    {node}[{self._escape_node(str(bullet))}]")
            lines.append(f"    {previous} --> {node}")
            previous = node
        return "\n".join(lines)

    def _save_local_whiteboard(self, title: str, spec: str) -> Artifact:
        body = f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)} Whiteboard</title>
<style>body{{margin:0;background:#f8fafc;color:#111827;font-family:Arial,'Microsoft YaHei',sans-serif}}main{{max-width:1100px;margin:0 auto;padding:32px}}pre{{white-space:pre-wrap;background:white;border:1px solid #dbe3ea;padding:24px;border-radius:8px;line-height:1.6}}</style>
</head><body><main><h1>{html.escape(title)} Whiteboard</h1><pre>{html.escape(spec)}</pre></main></body></html>"""
        artifact = self.local.save_markdown(f"{title} whiteboard spec", f"```mermaid\n{spec}\n```", "whiteboard")
        html_path = self.local.dir / f"{self.local._safe_name(title)}-whiteboard-{uuid.uuid4().hex[:8]}.html"
        html_path.write_text(body, encoding="utf-8")
        artifact.url = self.local._url(html_path)
        artifact.content = body
        artifact.metadata["local_html_path"] = str(html_path)
        artifact.metadata["provider"] = "local"
        artifact.metadata["diagram_code"] = spec
        return artifact

    def _extract_url(self, stdout: str) -> str:
        try:
            data = json.loads(stdout)
        except json.JSONDecodeError:
            data = stdout
        if isinstance(data, str):
            return data if data.startswith(("http://", "https://")) else ""
        if isinstance(data, dict):
            for key in ("url", "link", "whiteboard_url"):
                if isinstance(data.get(key), str) and data[key].startswith(("http://", "https://")):
                    return data[key]
            for value in data.values():
                found = self._extract_url(json.dumps(value, ensure_ascii=False) if not isinstance(value, str) else value)
                if found:
                    return found
        return ""

    def _escape_node(self, value: str) -> str:
        return value.replace("[", "(").replace("]", ")").replace("\n", " ")[:80]
