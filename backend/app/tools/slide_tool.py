import html
import json
import re
from typing import Any

from app.config import get_settings
from app.models.schemas import Artifact, SlideDeck
from app.tools.lark_cli import LarkCLI
from app.tools.local_artifact_tool import LocalArtifactTool


class LarkSlideTool:
    def __init__(self) -> None:
        self.settings = get_settings()
        self.cli = LarkCLI()
        self.local = LocalArtifactTool()

    def create_slides(self, title: str, slides: dict[str, Any] | SlideDeck) -> Artifact:
        deck = self.local._coerce_deck(title, slides)
        result: dict[str, Any] | None = None
        create_result: dict[str, Any] | None = None
        slide_results: list[dict[str, Any]] = []
        if self.settings.lark_cli_enabled:
            one_step = self._try_create_full_deck(title, deck)
            if one_step.get("ok") and one_step.get("url"):
                return Artifact(
                    artifact_id=one_step.get("artifact_id") or one_step.get("deck_id") or one_step["url"],
                    artifact_type="slides",
                    title=title,
                    url=one_step["url"],
                    preview=json.dumps(deck.model_dump(mode="json"), ensure_ascii=False)[:1200],
                    content=json.dumps(deck.model_dump(mode="json"), ensure_ascii=False),
                    metadata={
                        "provider": "lark",
                        "slide_deck": deck.model_dump(mode="json"),
                        "page_count": len(deck.pages),
                        "create_cli": one_step.get("cli"),
                    },
                )
            slide_xml = self._slides_to_xml(deck)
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
                            preview=json.dumps(deck.model_dump(mode="json"), ensure_ascii=False)[:1200],
                            content=json.dumps(deck.model_dump(mode="json"), ensure_ascii=False),
                            metadata={
                                "create_cli": create_result,
                                "slide_cli": slide_results,
                                "slides": deck.model_dump(mode="json"),
                                "slide_deck": deck.model_dump(mode="json"),
                                "slide_count": len(slide_xml),
                                "page_count": len(deck.pages),
                                "provider": "lark",
                            },
                        )
        artifact = self.local.save_reveal_deck(deck)
        artifact.metadata["fallback_reason"] = "lark-cli slides +create unavailable or failed"
        artifact.metadata["page_count"] = len(deck.pages)
        if create_result is not None:
            artifact.metadata["create_cli"] = create_result
        if slide_results:
            artifact.metadata["slide_cli"] = slide_results
        if result is not None:
            artifact.metadata["cli"] = result
        return artifact

    def _try_create_full_deck(self, title: str, deck: SlideDeck) -> dict[str, Any]:
        data = json.dumps({"title": title, "slides": deck.model_dump(mode="json")}, ensure_ascii=False)
        result = self.cli.run_with_input(["slides", "+create", "--as", "user", "--title", title, "--slides", "-"], data, timeout=120)
        if not result["ok"]:
            return {"ok": False, "cli": result}
        url = self._extract_url(result.get("stdout", ""))
        deck_id = self._extract_presentation_id(result.get("stdout", ""))
        return {"ok": bool(url or deck_id), "url": url or (f"https://www.feishu.cn/slides/{deck_id}" if deck_id else ""), "deck_id": deck_id, "artifact_id": deck_id, "cli": result}

    def _slides_to_xml(self, deck: SlideDeck) -> list[str]:
        return [self._slide_to_xml(page) for page in deck.pages]

    def _slide_to_xml(self, slide: Any) -> str:
        page = int(getattr(slide, "page", 1))
        title = self._escape(str(getattr(slide, "title", "") or f"Slide {page}"))
        bullets = getattr(slide, "bullets", []) or []
        if isinstance(bullets, str):
            bullets = [line.strip("- ").strip() for line in bullets.splitlines() if line.strip()]
        if not isinstance(bullets, list):
            bullets = [str(bullets)]
        bullet_items = "".join(f"<li><p>{self._escape(self._trim(str(item), 120))}</p></li>" for item in bullets[:6])
        notes = self._escape(self._trim(str(getattr(slide, "speaker_notes", "") or ""), 260))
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

    def update_slide(self, deck_id_or_url: str, page: int, instruction: str, slides: dict[str, Any] | SlideDeck) -> Artifact:
        deck = self.local._coerce_deck("Updated Slides Preview", slides)
        artifact = self.create_slides(deck.title or "Updated Slides Preview", deck)
        artifact.parent_artifact_id = deck_id_or_url
        artifact.metadata["fallback_reason"] = artifact.metadata.get("fallback_reason") or "slides update re-rendered the full deck"
        artifact.metadata["instruction"] = instruction
        artifact.metadata["page"] = page
        artifact.metadata["page_count"] = len(deck.pages)
        return artifact
