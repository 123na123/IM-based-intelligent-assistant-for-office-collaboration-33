import type { Artifact } from "../api/client";

export default function SlidePreview({ artifact }: { artifact: Artifact }) {
  const isHtml = artifact.url.endsWith(".html");
  return (
    <div className="preview slidePreview">
      <h3>PPT 预览</h3>
      {isHtml ? <iframe src={artifact.url} title={artifact.title} /> : <pre>{artifact.preview}</pre>}
    </div>
  );
}
