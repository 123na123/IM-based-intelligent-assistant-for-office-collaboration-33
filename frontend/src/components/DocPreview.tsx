import type { Artifact } from "../api/client";

export default function DocPreview({ artifact }: { artifact: Artifact }) {
  return (
    <div className="preview">
      <h3>文档预览</h3>
      <pre>{artifact.preview}</pre>
    </div>
  );
}
