import { type ReactNode } from "react";

// The Markdown of a chronology: a fixed subset, turned into React elements.
// Headings "#" to "###", paragraphs, blockquotes, lists with "-" or "*",
// **bold**, *italic*, `code`, and hard line breaks (two spaces or a
// backslash at the end of a line). A backslash before a sign makes it a plain
// character. The text is never passed as HTML: a "<script>" in the text is
// shown as text (ADR-2026-12-14-z4w).

const SIGN = /[!-/:-@[-`{-~]/;
const HEADING = /^(#{1,3}) +(.*)$/;
const QUOTE = /^ {0,3}> ?(.*)$/;
const ITEM = /^[-*] +(.*)$/;
const BLANK = /^\s*$/;

// The index of the first `marker` at or after `from` that is not escaped and
// not inside a code span, or -1.
function closing(text: string, from: number, marker: string): number {
  let at = from;
  while (at < text.length) {
    if (text[at] === "\\") {
      at += 2;
      continue;
    }
    if (text[at] === "`") {
      const end = text.indexOf("`", at + 1);
      at = end < 0 ? at + 1 : end + 1;
      continue;
    }
    if (text.startsWith(marker, at)) {
      const doubled = marker === "*" && text[at + 1] === "*";
      if (!doubled) return at;
      at += 2;
      continue;
    }
    at += 1;
  }
  return -1;
}

function inline(text: string, keyBase: string): ReactNode[] {
  const out: ReactNode[] = [];
  let plain = "";
  let at = 0;

  function flush() {
    if (plain) out.push(plain);
    plain = "";
  }

  function wrap(
    marker: string,
    make: (children: ReactNode[], key: string) => ReactNode,
  ): boolean {
    const start = at + marker.length;
    const end = closing(text, start, marker);
    const inner = end < 0 ? "" : text.slice(start, end);
    if (end < 0 || !inner || /^\s/.test(inner)) return false;
    flush();
    const key = `${keyBase}-${out.length}`;
    out.push(make(inline(inner, key), key));
    at = end + marker.length;
    return true;
  }

  while (at < text.length) {
    const char = text[at]!;
    if (char === "\\" && at + 1 < text.length && SIGN.test(text[at + 1]!)) {
      plain += text[at + 1];
      at += 2;
    } else if (char === "`") {
      const end = text.indexOf("`", at + 1);
      if (end > at + 1) {
        flush();
        out.push(
          <code key={`${keyBase}-${out.length}`}>
            {text.slice(at + 1, end)}
          </code>,
        );
        at = end + 1;
      } else {
        plain += char;
        at += 1;
      }
    } else if (
      char === "*" &&
      text[at + 1] === "*" &&
      wrap("**", (children, key) => <strong key={key}>{children}</strong>)
    ) {
      continue;
    } else if (
      char === "*" &&
      text[at + 1] !== "*" &&
      wrap("*", (children, key) => <em key={key}>{children}</em>)
    ) {
      continue;
    } else {
      plain += char;
      at += 1;
    }
  }
  flush();
  return out;
}

// The line without its hard break, and whether it had one.
function hardBreak(line: string): { text: string; broken: boolean } {
  if (/ {2,}$/.test(line))
    return { text: line.replace(/ +$/, ""), broken: true };
  const slashes = /\\+$/.exec(line)?.[0].length ?? 0;
  if (slashes % 2 === 1) return { text: line.slice(0, -1), broken: true };
  return { text: line.replace(/\s+$/, ""), broken: false };
}

function paragraph(lines: string[], key: string): ReactNode {
  const parts: ReactNode[] = [];
  lines.forEach((line, position) => {
    const { text, broken } = hardBreak(line.replace(/^\s+/, ""));
    parts.push(...inline(text, `${key}-${position}`));
    if (position < lines.length - 1) {
      parts.push(broken ? <br key={`${key}-br-${position}`} /> : "\n");
    }
  });
  return <p key={key}>{parts}</p>;
}

function startsBlock(line: string): boolean {
  return HEADING.test(line) || QUOTE.test(line) || ITEM.test(line);
}

type HeadingTag = "h1" | "h2" | "h3" | "h4" | "h5" | "h6";

// `#` is the heading of level `firstLevel`; each more "#" is one level deeper.
function heading(
  level: number,
  firstLevel: number,
  text: string,
  key: string,
): ReactNode {
  const content = inline(text.replace(/\s+#+\s*$/, "").trim(), key);
  const Tag = `h${Math.min(6, firstLevel + level - 1)}` as HeadingTag;
  return <Tag key={key}>{content}</Tag>;
}

function blocks(
  lines: string[],
  keyBase: string,
  firstLevel: number,
): ReactNode[] {
  const out: ReactNode[] = [];
  let at = 0;
  while (at < lines.length) {
    const line = lines[at]!;
    const key = `${keyBase}-${out.length}`;
    const found = HEADING.exec(line);
    if (BLANK.test(line)) {
      at += 1;
    } else if (found) {
      out.push(heading(found[1]!.length, firstLevel, found[2]!, key));
      at += 1;
    } else if (QUOTE.test(line)) {
      const inner: string[] = [];
      while (at < lines.length && QUOTE.test(lines[at]!)) {
        inner.push(QUOTE.exec(lines[at]!)![1]!);
        at += 1;
      }
      out.push(
        <blockquote key={key}>{blocks(inner, key, firstLevel)}</blockquote>,
      );
    } else if (ITEM.test(line)) {
      const items: ReactNode[] = [];
      while (at < lines.length && ITEM.test(lines[at]!)) {
        const itemKey = `${key}-${items.length}`;
        items.push(
          <li key={itemKey}>
            {inline(ITEM.exec(lines[at]!)![1]!.trim(), itemKey)}
          </li>,
        );
        at += 1;
      }
      out.push(<ul key={key}>{items}</ul>);
    } else {
      const own: string[] = [];
      while (
        at < lines.length &&
        !BLANK.test(lines[at]!) &&
        (own.length === 0 || !startsBlock(lines[at]!))
      ) {
        own.push(lines[at]!);
        at += 1;
      }
      out.push(paragraph(own, key));
    }
  }
  return out;
}

// The React elements of the text. No HTML of the text reaches the page.
// `firstLevel` is the level of a heading with one "#", so a page that has
// its own headings can show the text below them.
export function renderMarkdown(text: string, firstLevel = 1): ReactNode[] {
  return blocks(text.replace(/\r\n?/g, "\n").split("\n"), "md", firstLevel);
}

export function Markdown({
  text,
  firstLevel = 1,
}: {
  text: string;
  firstLevel?: number;
}) {
  return <div className="markdown">{renderMarkdown(text, firstLevel)}</div>;
}
