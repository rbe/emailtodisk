import argparse
from pathlib import Path

from email_to_disk.llm import BaseLLMProvider, create_provider
from email_to_disk.settings import PipelineSettings, build_overrides
from email_to_disk.storage import MailboxStorage


def translate_markdown_content(
        llm: BaseLLMProvider,
        text_content: str,
        from_lang: str = "English",
        to_lang: str = "German",
) -> str:
    system_prompt = (
        f"You are a professional translator specializing in technical and corporate documents. "
        f"Translate text from {from_lang} to {to_lang}. "
        f"CRITICAL REQUIREMENT: Preserve all Markdown formatting, structure, headers, lists, and code blocks exactly as in the original. "
        f"Do not add conversational preamble, introductions, or notes. Output ONLY the translated Markdown."
    )
    prompt = (
        f"TRANSLATE THE FOLLOWING MARKDOWN CONTENT FROM {from_lang.upper()} TO"
        f" {to_lang.upper()}:\n\n{text_content}"
    )
    return llm.generate(prompt, system_prompt=system_prompt)


def translate_markdown_exports(settings: PipelineSettings) -> int:
    """Translate a concrete list of specific files OR navigate directory matching inclusion/exclusion patterns."""
    from_lang = settings.translation.source_language
    to_lang = settings.translation.target_language
    model_name = settings.llm.model
    inplace = settings.inplace
    overwrite = settings.force

    files_to_process: list[Path] = []

    # Option A: Concrete list of target files provided explicitly
    if settings.files:
        for f in settings.files:
            path = Path(f).resolve()
            if path.exists() and path.is_file():
                files_to_process.append(path)
            else:
                print(f"⚠️ Warning: Specified target file not found: {f}")
    # Option B: Traverse mailbox directory using patterns
    else:
        storage = MailboxStorage(settings.output_dir)
        files_to_process = storage.find_markdown_files(
            patterns=list(settings.patterns) or None,
            exclude_patterns=list(settings.exclude_patterns) or None,
        )

    if not files_to_process:
        print("No matching Markdown files found to translate.")
        return 0

    print(f"Targeting {len(files_to_process)} Markdown file(s) for translation.")
    print(
        f"Translating: {from_lang} -> {to_lang} using Ollama model"
        f" '{model_name}'...\n"
    )

    llm = create_provider(settings.llm)
    try:
        llm.check_health()
    except RuntimeError as e:
        print(f"❌ Preflight check failed, aborting before translating any file: {e}")
        return 0
    translated_count = 0

    for idx, md_file in enumerate(files_to_process, 1):
        if inplace:
            output_file = md_file
        else:
            if md_file.stem.endswith(f"_{to_lang}"):
                output_file = md_file
            else:
                output_file = md_file.with_name(f"{md_file.stem}_{to_lang}.md")

        if output_file.exists() and not overwrite and not inplace:
            print(f"[{idx}/{len(files_to_process)}] Skipped (already exists): {output_file.name}")
            continue

        content = md_file.read_text(encoding="utf-8", errors="ignore")
        if not content.strip():
            continue

        print(f"[{idx}/{len(files_to_process)}] Translating: {md_file.name} -> {output_file.name}")

        try:
            translated = translate_markdown_content(
                llm, content, from_lang=from_lang, to_lang=to_lang
            )
            output_file.write_text(translated, encoding="utf-8")
            translated_count += 1
        except Exception as e:
            print(f"❌ Error translating {md_file.name}: {e}")

    print(
        f"\nFinished translating {translated_count}/{len(files_to_process)} files to"
        f" {to_lang}."
    )
    return translated_count


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Translate specific Markdown files or search directory using patterns."
    )
    parser.add_argument(
        "--files",
        nargs="+",
        default=None,
        help="Explicit list of concrete Markdown file paths to translate",
    )
    parser.add_argument(
        "--dir",
        type=str,
        default=None,
        help="Target mailbox directory to traverse",
    )
    parser.add_argument(
        "--patterns",
        nargs="+",
        default=None,
        help="Inclusion glob patterns when traversing directory (e.g. 'summary.md' 'invoice*.md')",
    )
    parser.add_argument(
        "--exclude-patterns",
        nargs="+",
        default=None,
        help="Exclusion glob patterns when traversing directory (e.g. 'MASTER_TIMELINE.md' '*_German.md')",
    )
    parser.add_argument("--from-lang", type=str, default=None)
    parser.add_argument("--to-lang", type=str, default=None)
    parser.add_argument("--model", type=str, default=None)
    parser.add_argument("--inplace", action="store_true", default=None)
    parser.add_argument("--force", action="store_true", default=None)

    args = parser.parse_args()

    settings = PipelineSettings.resolve(overrides=build_overrides(args))
    translate_markdown_exports(settings)


if __name__ == "__main__":
    main()
