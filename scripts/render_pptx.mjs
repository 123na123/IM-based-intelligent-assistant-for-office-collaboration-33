import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const frontendRequire = createRequire(new URL("../frontend/package.json", import.meta.url));

function loadPptxGen() {
  try {
    return require("pptxgenjs");
  } catch (error) {
    try {
      return frontendRequire("pptxgenjs");
    } catch {
      console.error("pptxgenjs is not installed. Run `npm install pptxgenjs` in the project or frontend workspace to enable PPTX export.");
      process.exit(2);
    }
  }
}

const [inputPath, outputPath] = process.argv.slice(2);
if (!inputPath || !outputPath) {
  console.error("Usage: node scripts/render_pptx.mjs deck.json output.pptx");
  process.exit(1);
}

const PptxGenJS = loadPptxGen();
const deck = JSON.parse(fs.readFileSync(inputPath, "utf8"));
const pptx = new PptxGenJS();
pptx.layout = "LAYOUT_WIDE";
pptx.author = "AgentPilot";
pptx.subject = deck.title || "AgentPilot Slides";
pptx.title = deck.title || "AgentPilot Slides";
pptx.company = "AgentPilot";
pptx.lang = "zh-CN";
pptx.theme = {
  headFontFace: "Microsoft YaHei",
  bodyFontFace: "Microsoft YaHei",
  lang: "zh-CN",
};

const palette = {
  bg: "0B1220",
  panel: "172033",
  ink: "F8FAFC",
  muted: "CBD5E1",
  accent: "38BDF8",
  warm: "F59E0B",
};

for (const page of deck.pages || []) {
  const slide = pptx.addSlide();
  slide.background = { color: palette.bg };
  slide.addShape(pptx.ShapeType.rect, { x: 0, y: 0, w: 13.333, h: 0.12, fill: { color: palette.accent }, line: { color: palette.accent } });
  slide.addText(String(page.slide_type || "slide").toUpperCase(), { x: 0.55, y: 0.42, w: 5.5, h: 0.3, fontFace: "Microsoft YaHei", fontSize: 10, color: palette.muted, bold: true, margin: 0 });
  slide.addText(String(page.page || ""), { x: 11.8, y: 0.38, w: 0.8, h: 0.4, fontFace: "Arial", fontSize: 18, color: palette.ink, bold: true, align: "right", margin: 0 });
  slide.addText(page.title || `Slide ${page.page || ""}`, { x: 0.75, y: 1.0, w: 10.9, h: 0.85, fontFace: "Microsoft YaHei", fontSize: 32, color: palette.ink, bold: true, fit: "shrink", margin: 0 });

  const bullets = Array.isArray(page.bullets) ? page.bullets.slice(0, 6) : [];
  bullets.forEach((bullet, index) => {
    const col = index % 2;
    const row = Math.floor(index / 2);
    const x = 0.85 + col * 5.9;
    const y = 2.15 + row * 0.82;
    slide.addShape(pptx.ShapeType.rect, { x, y, w: 5.35, h: 0.62, fill: { color: palette.panel, transparency: 7 }, line: { color: "334155", transparency: 10 } });
    slide.addShape(pptx.ShapeType.rect, { x: x + 0.12, y: y + 0.15, w: 0.06, h: 0.32, fill: { color: index % 3 === 0 ? palette.accent : palette.warm }, line: { color: index % 3 === 0 ? palette.accent : palette.warm } });
    slide.addText(String(bullet), { x: x + 0.32, y: y + 0.13, w: 4.75, h: 0.36, fontFace: "Microsoft YaHei", fontSize: 15, color: palette.ink, fit: "shrink", margin: 0 });
  });

  if (page.diagram_code) {
    slide.addText(String(page.diagram_code), { x: 7.2, y: 4.55, w: 5.35, h: 1.0, fontFace: "Consolas", fontSize: 9, color: "E0F2FE", breakLine: false, fit: "shrink", fill: { color: "111827", transparency: 8 }, margin: 0.1 });
  }
  if (page.speaker_notes) {
    slide.addNotes(String(page.speaker_notes));
  }
}

fs.mkdirSync(path.dirname(outputPath), { recursive: true });
await pptx.writeFile({ fileName: outputPath });
console.log(outputPath);
