// id: ADR-2026-12-14-z4w
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  chronologyHtml,
  documentTitle,
  downloadHtml,
  escapeHtml,
} from "./exportHtml";

const TEXT =
  '# Chronology of Anna\n\nFilter: person "Anna". Written on 2026-12-14.\n\n## 2024-03-10 - request\n\nSaid by: Anna. To: Bert.\n\n> a quote <script>alert(1)</script>  \n> second line\n\nUnit: `2024-01-10_0800_a_1000`';

afterEach(() => {
  vi.restoreAllMocks();
});

describe("the export of a chronology as one HTML file", () => {
  it("is a whole document with a charset, a title, and inline styles", () => {
    const html = chronologyHtml(TEXT, "Chronology of Anna", "en");

    expect(html.startsWith("<!doctype html>")).toBe(true);
    expect(html).toContain('<html lang="en">');
    expect(html).toContain('<meta charset="utf-8">');
    expect(html).toContain("<title>Chronology of Anna</title>");
    expect(html).toContain("<style>");
    expect(html).toContain("@media print");
    expect(html).toContain("<h1>Chronology of Anna</h1>");
    expect(html).toContain("<blockquote>");
  });

  it("loads nothing from the network and holds no script and no link", () => {
    const html = chronologyHtml(TEXT, "Chronology of Anna", "de");

    expect(html).not.toContain("http");
    expect(html).not.toContain("<script");
    expect(html).not.toContain("<link");
    expect(html).not.toContain("<img");
    expect(html).not.toContain("url(");
    expect(html).not.toContain("@import");
  });

  it("shows HTML of the text as escaped text", () => {
    const html = chronologyHtml(TEXT, "Chronology of Anna", "en");

    expect(html).toContain("&lt;script&gt;alert(1)&lt;/script&gt;");
  });

  it("escapes the title", () => {
    const html = chronologyHtml("text", '<b>"x"</b> & y', "en");

    expect(html).toContain(
      "<title>&lt;b&gt;&quot;x&quot;&lt;/b&gt; &amp; y</title>",
    );
    expect(escapeHtml("a'b")).toBe("a&#39;b");
  });

  it("takes the title from the first heading, else from the fallback", () => {
    expect(documentTitle(TEXT, "person-anna.md")).toBe("Chronology of Anna");
    expect(documentTitle("# Mine \\_x\\_\n", "f.md")).toBe("Mine _x_");
    expect(documentTitle("no heading", "person-anna.md")).toBe(
      "person-anna.md",
    );
  });

  it("hands the file to the browser as a download with the name", async () => {
    let blob: Blob | undefined;
    const create = vi.fn((made: Blob) => {
      blob = made;
      return "blob:made";
    });
    const revoke = vi.fn();
    // jsdom has no object URLs, so the test adds both and removes them again.
    const urls = URL as unknown as Record<string, unknown>;
    urls.createObjectURL = create;
    urls.revokeObjectURL = revoke;
    let name = "";
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (
      this: HTMLAnchorElement,
    ) {
      name = this.download;
    });

    try {
      downloadHtml("person-anna.html", "<p>x</p>");
    } finally {
      delete urls.createObjectURL;
      delete urls.revokeObjectURL;
    }

    expect(name).toBe("person-anna.html");
    expect(blob?.type).toBe("text/html;charset=utf-8");
    expect(await blob?.text()).toBe("<p>x</p>");
    expect(revoke).toHaveBeenCalledWith("blob:made");
    expect(document.querySelector("a[download]")).toBeNull();
  });
});
