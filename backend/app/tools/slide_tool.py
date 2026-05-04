import html
import json
import re
from typing import Any

from app.config import get_settings
from app.models.schemas import Artifact
from app.tools.lark_cli import LarkCLI
from app.tools.local_artifact_tool import LocalArtifactTool


class LarkSlideTool:
    def __init__(self) -> None:
        self.settings = get_settings()
        self.cli = LarkCLI()
        self.local = LocalArtifactTool()

    def create_slides(self, title: str, slides: dict[str, Any]) -> Artifact:
        result: dict[str, Any] | None = None
        create_result: dict[str, Any] | None = None
        slide_results: list[dict[str, Any]] = []
        if self.settings.lark_cli_enabled:
            slide_xml = self._slides_to_xml(slides)
            if slide_xml:
                create_result = self.cli.run(["slides", "+create", "--as", "user", "--title", title], timeout=90)
                result = create_result
                deck_id = self._extract_presentation_id(create_result.get("stdout", "")) if create_result["ok"] else ""
                if deck_id:
                    ok = True
                    for xml in slide_xml:
                        data = json.dumps({"slide": {"content": xml}}, ensure_ascii=False)
                        slide_result = self.cli.run_with_input(
                            [
                                "slides",
                                "xml_presentation.slide",
                                "create",
                                "--as",
                                "user",
                                "--params",
                                json.dumps({"xml_presentation_id": deck_id}, ensure_ascii=False),
                                "--data",
                                "-",
                            ],
                            data,
                            timeout=90,
                        )
                        slide_results.append(slide_result)
                        if not slide_result["ok"]:
                            ok = False
                            result = slide_result
                            break
                    if ok:
                        url = self._extract_url(create_result.get("stdout", ""))
                        if not url:
                            url = f"https://www.feishu.cn/slides/{deck_id}"
                        return Artifact(
                            artifact_id=deck_id,
                            artifact_type="slides",
                            title=title,
                            url=url,
                            preview=str(slides),
                            metadata={
                                "create_cli": create_result,
                                "slide_cli": slide_results,
                                "slides": slides,
                                "slide_count": len(slide_xml),
                                "provider": "lark",
                            },
                        )
        artifact = self.local.save_slides_html(title, slides)
        artifact.metadata["fallback_reason"] = "lark-cli slides +create unavailable or failed"
        if create_result is not None:
            artifact.metadata["create_cli"] = create_result
        if slide_results:
            artifact.metadata["slide_cli"] = slide_results
        if result is not None:
            artifact.metadata["cli"] = result
        return artifact

    def _slides_to_xml(self, slides: dict[str, Any]) -> list[str]:
        deck = slides.get("slides", [])
        if not isinstance(deck, list):
            return []
        return [self._slide_to_xml(index + 1, slide) for index, slide in enumerate(deck)]

    def _slide_to_xml(self, page: int, slide: dict[str, Any]) -> str:
        title = self._escape(str(slide.get("title") or f"Slide {page}"))
        bullets = slide.get("bullets") or slide.get("points") or slide.get("items") or []
        if isinstance(bullets, str):
            bullets = [line.strip("- ").strip() for line in bullets.splitlines() if line.strip()]
        if not isinstance(bullets, list):
            bullets = [str(bullets)]
        bullet_items = "".join(f"<li><p>{self._escape(self._trim(str(item), 120))}</p></li>" for item in bullets[:6])
        notes = self._escape(self._trim(str(slide.get("speaker_notes") or slide.get("notes") or ""), 260))
        return f"""<slide xmlns="http://www.larkoffice.com/sml/2.0">
  <style>
    <fill><fillColor color="rgb(248,250,252)"/></fill>
  </style>
  <data>
    <shape type="text" topLeftX="60" topLeftY="52" width="840" height="92">
      <content textType="title"><p>{title}</p></content>
    </shape>
    <shape type="text" topLeftX="82" topLeftY="158" width="790" height="292">
      <content textType="body"><ul>{bullet_items}</ul></content>
    </shape>
    <shape type="text" topLeftX="68" topLeftY="474" width="824" height="38">
      <content textType="body"><p>AgentPilot - {page}</p></content>
    </shape>
  </data>
  <note>{notes}</note>
</slide>"""

    def _escape(self, value: str) -> str:
        return html.escape(value, quote=True)

    def _trim(self, value: str, limit: int) -> str:
        value = re.sub(r"\s+", " ", value).strip()
        return value if len(value) <= limit else value[: limit - 1] + "..."

    def _extract_url(self, stdout: str) -> str:
        text = stdout.strip()
        if not text:
            return ""
        try:
            data = json.loads(text)
            return self._find_url(data)
        except json.JSONDecodeError:
            pass
        match = re.search(r"https?://\S+", text)
        return match.group(0).rstrip(".,)") if match else text

    def _extract_presentation_id(self, stdout: str) -> str:
        text = stdout.strip()
        if not text:
            return ""
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            data = text
        found = self._find_key(data, {"xml_presentation_id", "presentation_id", "token"})
        return str(found) if found else ""

    def _find_url(self, value: Any) -> str:
        if isinstance(value, str):
            return value if value.startswith(("http://", "https://")) else ""
        if isinstance(value, dict):
            for key in ("url", "link", "presentation_url", "slides_url"):
                found = self._find_url(value.get(key))
                if found:
                    return found
            for item in value.values():
                found = self._find_url(item)
                if found:
                    return found
        if isinstance(value, list):
            for item in value:
                found = self._find_url(item)
                if found:
                    return found
        return ""

    def _find_key(self, value: Any, keys: set[str]) -> Any:
        if isinstance(value, dict):
            for key, item in value.items():
                if key in keys and item:
                    return item
                found = self._find_key(item, keys)
                if found:
                    return found
        if isinstance(value, list):
            for item in value:
                found = self._find_key(item, keys)
                if found:
                    return found
        return None

    def update_slide(self, deck_id_or_url: str, page: int, instruction: str, slides: dict[str, Any]) -> Artifact:
        artifact = self.local.save_slides_html("Updated Slides Preview", slides)
        artifact.metadata["fallback_reason"] = "slides update uses local HTML fallback for demo stability"
        artifact.metadata["instruction"] = instruction
        artifact.metadata["page"] = page
        return artifact
