// An ISO day or instant as "YYYY-MM-DD" or "YYYY-MM-DD HH:MM". A text that
// is no date stays as it is. The classic timeline shows the same text.
export function formatWhen(value: string | undefined): string {
  const text = (value ?? "").trim();
  const match = /^(\d{4}-\d{2}-\d{2})(?:[T ](\d{2}:\d{2}))?/.exec(text);
  if (!match) return text;
  return match[2] ? `${match[1]} ${match[2]}` : match[1]!;
}
