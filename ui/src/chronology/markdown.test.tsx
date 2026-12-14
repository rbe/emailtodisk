// id: ADR-2026-12-14-z4w
import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Markdown } from "./markdown";

function shown(text: string, firstLevel = 1): HTMLElement {
  const { container } = render(
    <Markdown text={text} firstLevel={firstLevel} />,
  );
  return container.firstElementChild as HTMLElement;
}

describe("the Markdown subset of a chronology", () => {
  it("shows the headings with one to three signs", () => {
    const view = shown("# One\n\n## Two\n\n### Three");

    expect(view.querySelector("h1")).toHaveTextContent("One");
    expect(view.querySelector("h2")).toHaveTextContent("Two");
    expect(view.querySelector("h3")).toHaveTextContent("Three");
  });

  it("shows four signs as a paragraph", () => {
    const view = shown("#### Four");

    expect(view.querySelector("h4")).toBeNull();
    expect(view.querySelector("p")).toHaveTextContent("#### Four");
  });

  it("moves each heading down when the page has headings of its own", () => {
    const view = shown("# One\n\n## Two\n\n### Three", 4);

    expect(view.querySelector("h4")).toHaveTextContent("One");
    expect(view.querySelector("h5")).toHaveTextContent("Two");
    expect(view.querySelector("h6")).toHaveTextContent("Three");
    expect(view.querySelector("h1")).toBeNull();
  });

  it("shows lines that follow each other as one paragraph, and a blank line starts the next", () => {
    const view = shown("first line\nsecond line\n\nnext paragraph");

    const paragraphs = view.querySelectorAll("p");
    expect(paragraphs).toHaveLength(2);
    expect(paragraphs[0]).toHaveTextContent("first line second line");
    expect(paragraphs[0]!.querySelector("br")).toBeNull();
    expect(paragraphs[1]).toHaveTextContent("next paragraph");
  });

  it("shows a hard line break for two spaces or a backslash at the end of a line", () => {
    const view = shown("one  \ntwo\\\nthree\nfour");

    const paragraph = view.querySelector("p")!;
    expect(paragraph.querySelectorAll("br")).toHaveLength(2);
    expect(paragraph.textContent).toBe("onetwothree\nfour");
  });

  it("shows an escaped backslash at the end of a line as one backslash and no break", () => {
    const view = shown("end\\\\\nnext");

    expect(view.querySelector("br")).toBeNull();
    expect(view.querySelector("p")!.textContent).toBe("end\\\nnext");
  });

  it("shows a blockquote with its own paragraphs and line breaks", () => {
    const view = shown("> first  \n> second\n>\n> other");

    const quote = view.querySelector("blockquote")!;
    expect(quote.querySelectorAll("p")).toHaveLength(2);
    expect(quote.querySelector("br")).not.toBeNull();
    expect(quote).toHaveTextContent("first");
    expect(quote).toHaveTextContent("other");
  });

  it("shows an unordered list with the sign - or *", () => {
    const view = shown("- one\n- **two**\n* three");

    const items = view.querySelectorAll("ul > li");
    expect(items).toHaveLength(3);
    expect(items[1]!.querySelector("strong")).toHaveTextContent("two");
  });

  it("shows bold, italic, and inline code", () => {
    const view = shown("a **bold** b *italic* c `code *not italic*` d");

    expect(view.querySelector("strong")).toHaveTextContent("bold");
    expect(view.querySelector("em")).toHaveTextContent("italic");
    expect(view.querySelector("code")).toHaveTextContent("code *not italic*");
    expect(view.querySelector("code em")).toBeNull();
  });

  it("shows a sign that has no partner, or stands beside a space, as it is", () => {
    const view = shown("2 * 3 * 4 and **open and `open");

    expect(view.querySelector("em")).toBeNull();
    expect(view.querySelector("strong")).toBeNull();
    expect(view.querySelector("code")).toBeNull();
    expect(view).toHaveTextContent("2 * 3 * 4 and **open and `open");
  });

  it("shows a sign after a backslash as a plain character", () => {
    const view = shown("\\# no heading \\*not italic\\* \\<b\\> \\\\ done");

    expect(view.querySelector("h1")).toBeNull();
    expect(view.querySelector("em")).toBeNull();
    expect(view.querySelector("p")!.textContent).toBe(
      "# no heading *not italic* <b> \\ done",
    );
  });

  it("shows a backslash before a letter as it is", () => {
    expect(shown("C:\\temp").textContent).toBe("C:\\temp");
  });

  it("shows HTML in the text as text and never as elements", () => {
    const view = shown(
      '<script>window.hacked = 1</script> <img src="x" onerror="boom()"> <b>bold</b>\n\n> <iframe src="x"></iframe>\n\n- <a href="x">link</a>',
    );

    expect(view.querySelector("script")).toBeNull();
    expect(view.querySelector("img")).toBeNull();
    expect(view.querySelector("iframe")).toBeNull();
    expect(view.querySelector("a")).toBeNull();
    expect(view.querySelector("b")).toBeNull();
    expect(view.textContent).toContain("<script>window.hacked = 1</script>");
    expect(view.textContent).toContain('<img src="x" onerror="boom()">');
    expect(view.textContent).toContain('<a href="x">link</a>');
    expect((window as unknown as { hacked?: number }).hacked).toBeUndefined();
  });

  it("shows a link in Markdown as text", () => {
    const view = shown("[text](https://example.test)");

    expect(view.querySelector("a")).toBeNull();
    expect(view).toHaveTextContent("[text](https://example.test)");
  });

  it("shows a draft of the server as it is written", () => {
    const view = shown(
      '# Chronology of Anna\n\nFilter: person "Anna". Written on 2026-12-14.\n\n## 2024-03-10 - request\n\nSaid by: Anna. To: Bert.\n\n> \\# Not a heading  \n> \\- not a list\n\nmarch\n\nUnit: `2024-01-10_0800_a_1000`',
    );

    expect(view.querySelectorAll("h1, h2")).toHaveLength(2);
    expect(view.querySelector("blockquote")!.textContent).toBe(
      "# Not a heading- not a list",
    );
    expect(view.querySelector("blockquote br")).not.toBeNull();
    expect(view.querySelector("code")).toHaveTextContent(
      "2024-01-10_0800_a_1000",
    );
  });
});
