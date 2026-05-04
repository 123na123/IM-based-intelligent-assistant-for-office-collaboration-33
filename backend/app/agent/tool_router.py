from app.services.llm_service import LLMService
from app.tools.doc_tool import LarkDocTool
from app.tools.im_tool import LarkIMTool
from app.tools.local_artifact_tool import LocalArtifactTool
from app.tools.slide_tool import LarkSlideTool


class ToolRouter:
    def __init__(self) -> None:
        self.llm = LLMService()
        self.im = LarkIMTool()
        self.doc = LarkDocTool()
        self.slides = LarkSlideTool()
        self.local = LocalArtifactTool()
