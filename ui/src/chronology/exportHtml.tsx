import { renderToStaticMarkup } from "react-dom/server";
import type { Language } from "../language";
import { Markdown } from "./markdown";

// The export of a chronology is one HTML file. Its styles are inline, and it
// loads nothing from the network: no link, no script, no font, no image. The
// browser prints it to PDF (ADR-2026-12-14-z4w).
const STYLE = `
body { font: 11pt/1.5 Georgia, "Times New Roman", serif; color: #000; background: #fff; margin: 0; }
main { max-width: 42rem; margin: 0 auto; padding: 1.5rem; }
h1 { font-size: 1.6rem; margin: 0 0 0.75rem; }
h2 { font-size: 1.15rem; margin: 1.5rem 0 0.4rem; border-top: 1px solid #000; padding-top: 0.6rem; break-after: avoid; }
h3 { font-size: 1rem; margin: 1rem 0 0.3rem; break-after: avoid; }
p { margin: 0.4rem 0; }
blockquote { margin: 0.5rem 0; padding-left: 0.9rem; border-left: 3px solid #000; }
code { font-family: "Courier New", monospace; font-size: 0.95em; }
h2, blockquote, li { break-inside: avoid; }
@media print { main { max-width: none; padding: 0; } }
`;

export function escapeHtml(text: string): string {
  return text
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

// The text of the first heading of the Markdown, else the fallback.
export function documentTitle(text: string, fallback: string): string {
  const heading = /^# +(.+)$/m.exec(text)?.[1]?.trim();
  return heading ? heading.replace(/\\(.)/g, "$1") : fallback;
}

// The whole HTML document of one chronology. The body is the preview
// renderer's output, so the text is shown as text and never as HTML.
export function chronologyHtml(
  text: string,
  title: string,
  language: Language,
): string {
  const body = renderToStaticMarkup(<Markdown text={text} />);
  return (
    `<!doctype html>\n<html lang="${language}">\n<head>\n<meta charset="utf-8">\n` +
    `<title>${escapeHtml(title)}</title>\n<style>${STYLE}</style>\n</head>\n` +
    `<body>\n<main>\n${body}\n</main>\n</body>\n</html>\n`
  );
}

// Hands the file to the browser as a download.
export function downloadHtml(fileName: string, html: string): void {
  const url = URL.createObjectURL(
    new Blob([html], { type: "text/html;charset=utf-8" }),
  );
  const link = document.createElement("a");
  link.href = url;
  link.download = fileName;
  document.body.append(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}
