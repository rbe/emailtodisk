// The React key of each group card. A group has no id, and its name changes
// while the reader types, so the card keeps its key over a rename.
export interface CardKeys {
  of: Record<string, number>;
  last: number;
}

export const NO_CARD_KEYS: CardKeys = { of: {}, last: 0 };

export function cardKeys(
  before: CardKeys,
  names: readonly string[],
  renamed?: { from: string; to: string },
): CardKeys {
  let last = before.last;
  const of: Record<string, number> = {};
  for (const name of names) {
    const was = renamed && name === renamed.to ? renamed.from : name;
    of[name] = before.of[was] ?? ++last;
  }
  return { of, last };
}
