# OCR engines for document import

This document compares four ways to read scanned PDF pages and images: the current `convert` stage, Unlimited-OCR, Surya, and Docling. It answers one question: does one of them replace a part of `convert`, and at what cost?

Date of the facts: 5 and 6 December 2026. The facts about the other projects come from their GitHub pages and model cards on these dates. They can change. Nobody ran an engine for this document. No engine read a page of the owner's archive.

## Result

- Unlimited-OCR does not replace a part of `convert` now. Its official setup needs an NVIDIA GPU. On a Mac, only unofficial builds of version 1 run, and one of them needs an unmerged llama.cpp change.
- Surya is the first candidate if the Tesseract text of scanned pages is not good enough. It reports a German score, and it runs on a Mac with llama.cpp and Metal.
- Docling is the candidate if `convert` must keep tables and headings of born-digital PDF and Office files. It replaces MarkItDown more than it replaces Tesseract.
- Before a change, measure. The next step is to read 10 to 20 real scanned pages with Tesseract, Surya, and Docling, and to compare the text.

## What `convert` does now

Read in the code at commit `6f4233f`. Not run for this document.

- `src/email_to_disk/convert/pdf.py` asks MarkItDown for the text layer of a PDF first.
- If a page has no text layer but has something drawn on it, Tesseract reads that page. The language setting is `extraction.ocr_lang`, default `deu+eng`.
- If the whole text layer is empty, Tesseract reads every page, one page at a time, so memory holds one page bitmap.
- `src/email_to_disk/convert/image.py` sends images and each frame of a multi-page TIFF to Tesseract.
- `src/email_to_disk/convert/orientation.py` turns a sideways page. It accepts the turn only if the mean word confidence of Tesseract rises by 10 points or more.
- `pdf.py` also reads PDF comments (annotations) with pdfplumber and appends them under their own heading. No OCR engine sees these comments, because they are not drawn on the page.
- The output is plain text. Each OCR page starts with `<!-- Page N (OCR) -->`. The output has no tables and no headings from OCR pages.
- `src/email_to_disk/convert/engine.py` removes the audio converter of MarkItDown, because that converter sends audio to a web service.

Facts that a new engine must keep:

- `src/email_to_disk/archive/provenance.py` finds the marker `<!-- Page N (OCR) -->` in a sidecar. If a later `convert` skips the file, this marker is the only record that the text came from OCR. The index then marks each passage of the file `from_ocr`. A new engine must write the same marker.
- `summarize --redo-changed-sources` sees a changed sidecar by its modification time, and the bytes of the sidecar decide that time. A new engine changes the bytes of every OCR sidecar. Then `summarize` with this flag spends model time on each of these units again.
- [ADR-0001](adr/ADR-0001.md) forbids cloud OCR. Each engine below must run on the owner's machine.

## Comparison

| | `convert` now | Unlimited-OCR 2 | Surya 2.5 | Docling |
|---|---|---|---|---|
| What it is | MarkItDown text layer, then Tesseract | Vision-language model, 3 billion parameters | Vision-language model, 689 million parameters, plus a small line detector | Conversion framework with a choice of OCR engines |
| Input | PDF, images | Page images; PDF through a page renderer | PDF, images | PDF, Office, HTML, images, email (`.eml`, `.msg`), audio, video |
| German | Yes, Tesseract `deu` | Not named; the model card says only "multilingual" | Yes, 91.6% on its own benchmark (Surya 2: 86.1%) | Depends on the engine; Tesseract, RapidOCR and ocrmac accept German |
| Output | Plain text with page markers | Layout blocks with boxes; a script makes Markdown with HTML tables | JSON with boxes, block content as HTML; Markdown through marker | Markdown, HTML, JSON |
| Runs on a Mac | Yes, Homebrew | Officially no. Unofficial: version 1 as GGUF (needs an unmerged llama.cpp change) or MLX (about 3.7 GB peak memory, 4-bit) | Yes, llama.cpp with Metal; MLX is experimental. About 4.8 GB peak memory at bf16 | Yes; ocrmac uses Apple Vision |
| Licence | Open source | MIT, code and weights | Code Apache 2.0. Weights: free for research, personal use, and companies under 5 million US dollars revenue or funding | MIT; each OCR engine has its own licence |
| Strength | Small, known, fails visibly on a bad page | Very long documents in one request, up to whole books | Layout, reading order, tables, German score published | One tool for many input types, tables and headings |
| Released | In use | Version 1 June 2026, version 2 October 2026 | Surya 2.5, package 0.23.0 | Version 2.70.0 or later |

## Unlimited-OCR

Read in its repository and model card.

- Baidu released version 1 on 22 June 2026 and version 2 on 27 October 2026. Version 2 adds an attention form (SR-SWA) that keeps memory almost constant as a document grows.
- The tested setup is Python 3.10, PyTorch, Transformers, and an NVIDIA A800 with 80 GB. The serving setup is a custom SGLang wheel in the repository.
- The model does not write Markdown. It writes blocks such as `<BLOCK>title<LEVEL1>[x1,y1,x2,y2]<FORK>text`. The script `utils/process_unlimitedOCR2.py` makes Markdown from them and keeps tables as HTML.
- Community builds exist for version 1 only. A GGUF build needs a llama.cpp pull request that is not merged. An MLX build reports a character error rate of 2.29 at 4 bit and 1.57 at 8 bit, on 50 English scanned forms.

Why it does not fit now (my assessment, not measured):

- Its strength is a document of hundreds of pages. The archive holds letters and enclosures of a few pages.
- On a machine with 16 GB, it shares memory with the analysis model (`gemma4:12b` in `README.md`).
- A vision-language model can write fluent text that is not on a bad page. Tesseract writes visible nonsense instead. In an archive that answers who said what to whom, invented text is the worse error.

## Surya

Read on its GitHub page.

- One model does layout, reading order, text, and tables. Math comes back as LaTeX.
- The project reports 90 languages and more. German scores 91.6% on the project's own benchmark. Nobody checked this benchmark for this document.
- It runs on a Mac with llama.cpp and Metal, about 4.8 GB peak memory on an M4 Max at bf16.
- The weights licence limits commercial use above 5 million US dollars revenue or funding. If the owner uses the archive for a paid service, the owner must check this licence.
- For Markdown, the same company makes marker. marker can call a hosted model with `--use_llm`. `convert` must never set that flag, because [ADR-0001](adr/ADR-0001.md) forbids it.

## Docling

Read on its GitHub page and its OCR page.

- Docling reads many input types itself, including email and audio. `convert` already reads these types with its own converters.
- OCR engines: RapidOCR, Nemotron-OCR, EasyOCR, ocrmac (Apple Vision), Tesseract CLI, and tesserocr. A KServe client sends page crops to a server; `convert` must not use it for a remote server.
- German: Tesseract maps `de` to `deu`, RapidOCR has a German recognizer, ocrmac uses the German of macOS. Nemotron-OCR has no German model.
- Docling can use a small vision-language model (GraniteDocling, 258 million parameters) for the whole page.
- With Docling and Tesseract, the OCR text stays about the same as now. The gain is the structure of the page: tables and headings.

## Cost of a change

My estimate from the code. Not measured.

- A new engine is a new converter in `src/email_to_disk/convert/`, or a new route in `pdf.py` and `image.py`. The registry in `src/email_to_disk/convert/registry.py` chooses a converter by file suffix.
- `orientation.py` depends on the word confidences of Tesseract. A vision-language model gives no such confidence, so the turn check must change or stay with Tesseract.
- Each OCR sidecar changes, so `summarize` runs again on each unit with OCR text.
- `make check-deps` and the Podman image must know the new engine and its model files.

## Next step

Measure before a decision:

1. Run `corpus stats` on the archive. It shows how many attachments came "via OCR". If the number is small, no change is needed.
2. Choose 10 to 20 scanned pages with known text, German included.
3. Read each page with Tesseract (`deu+eng`), Surya, and Docling with ocrmac.
4. Compare the character error rate and the errors that change a name, a date, or an amount.

## Sources

- [baidu/Unlimited-OCR](https://github.com/baidu/Unlimited-OCR)
- [Unlimited-OCR-2 model card](https://huggingface.co/baidu/Unlimited-OCR-2)
- [Unlimited-OCR GGUF build](https://huggingface.co/sahilchachra/Unlimited-OCR-GGUF)
- [Unlimited-OCR MLX build, 4 bit](https://huggingface.co/sahilchachra/unlimited-ocr-4bit-mlx)
- [datalab-to/surya](https://github.com/datalab-to/surya)
- [datalab-to/marker](https://github.com/datalab-to/marker)
- [docling-project/docling](https://github.com/docling-project/docling)
- [OCR engines in Docling](https://docling-project.github.io/docling/concepts/OCR/)
