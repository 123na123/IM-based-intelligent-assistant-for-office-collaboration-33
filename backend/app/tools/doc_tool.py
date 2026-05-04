import json
import re
import uuid
from pathlib import Path
from typing import Any

from app.config import get_settings
from app.models.schemas import Artifact
from app.tools.lark_cli import LarkCLI
from app.tools.local_artifact_tool import LocalArtifactTool


class LarkDocTool:
    def __init__(self) -> None:
        self.settings = get_settings()
        self.cli = LarkCLI()
        self.local = LocalArtifactTool()

    def _extract_url(self, stdout: str) -> str:
        match = re.search(r"https?://\S+", stdout)
        if match:
            return match.group(0).rstrip('",}')
        try:
            data = json.loads(stdout)
        except Exception:
            return ""
        found = self._find_url(data)
        if found:
            return found
        token = self._find_key(data, {"doc_url", "url", "document_url", "token", "doc_token", "document_id"})
        return str(token) if token else ""

    def _find_url(self, value: Any) -> str:
        if isinstance(value, str) and value.startswith("http"):
            return value
        if isinstance(value, dict):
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

    def create_doc(self, title: str, markdown: str) -> Artifact:
        markdown_content = self._ensure_markdown_title(title, markdown)
        if self.settings.lark_cli_enabled:
            content_arg = self._write_markdown_for_cli(title, markdown_content)
            result = self.cli.run(["docs", "+create", "--api-version", "v2", "--as", "user", "--doc-format", "markdown", "--content", content_arg])
            if not result["ok"] and len(markdown_content) < 12000:
                direct_result = self.cli.run(
                    ["docs", "+create", "--api-version", "v2", "--as", "user", "--doc-format", "markdown", "--content", markdown_content],
                    timeout=90,
                )
                direct_result["file_content_failed"] = result
                result = direct_result
            if result["ok"]:
                url = self._extract_url(result.get("stdout", "")) or "lark-doc-created-see-cli-output"
                return Artifact(artifact_id=title, artifact_type="doc", title=title, url=url, preview=markdown_content[:1200], content=markdown_content, metadata={"cli": result, "provider": "lark"})
            artifact = self.local.save_markdown(title, markdown_content, "doc")
            artifact.metadata["fallback_reason"] = "lark-cli docs +create failed"
            artifact.metadata["cli"] = result
            return artifact
        artifact = self.local.save_markdown(title, markdown_content, "doc")
        artifact.metadata["fallback_reason"] = "LARK_CLI_ENABLED=false"
        return artifact

    def overwrite_doc(self, doc_url: str, markdown: str) -> Artifact:
        if self.settings.lark_cli_enabled and doc_url.startswith("http"):
            result = self.cli.run(["docs", "+update", "--api-version", "v2", "--as", "user", "--doc", doc_url, "--command", "overwrite", "--content", markdown])
            if result["ok"]:
                return Artifact(artifact_id=doc_url, artifact_type="doc", title="文档（已更新）", url=doc_url, preview=markdown[:1200], content=markdown, metadata={"cli": result, "provider": "lark"})
            artifact = self.local.save_markdown("文档（已更新）", markdown, "doc")
            artifact.metadata["fallback_reason"] = "lark-cli docs +update overwrite failed"
            artifact.metadata["cli"] = result
            return artifact
        artifact = self.local.save_markdown("文档（已更新）", markdown, "doc")
        artifact.metadata["fallback_reason"] = "overwrite_doc fallback to local markdown"
        return artifact

    def _ensure_markdown_title(self, title: str, markdown: str) -> str:
        content = markdown.strip()
        if re.search(r"^#\s+.+$", content, flags=re.MULTILINE):
            return content
        return f"# {title}\n\n{content}"

    def _write_markdown_for_cli(self, title: str, markdown: str) -> str:
        safe_title = re.sub(r"[^a-zA-Z0-9\u4e00-\u9fa5_-]+", "-", title).strip("-")[:40] or "doc"
        upload_dir = Path.cwd() / ".lark_uploads"
        upload_dir.mkdir(parents=True, exist_ok=True)
        path = upload_dir / f"lark-upload-{safe_title}-{uuid.uuid4().hex[:8]}.md"
        path.write_text(markdown, encoding="utf-8")
        return f"@.lark_uploads/{path.name}"
