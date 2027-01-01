import { useEffect, useRef } from "react";
import { asRequestFailed } from "./api";
import type { Translate } from "./language";

// The write of a field without a save button. The field shows a write that
// failed. A field that is gone shows nothing, so then the browser says it.
export function useStoredWrite<Value>(
  write: (value: Value) => Promise<void>,
  t: Translate,
): (value: Value) => Promise<void> {
  const gone = useRef(false);
  useEffect(() => {
    gone.current = false;
    return () => {
      gone.current = true;
    };
  }, []);

  return async (value) => {
    try {
      await write(value);
    } catch (cause) {
      if (gone.current) {
        const { message } = asRequestFailed(cause);
        window.alert(`${t("changeLost")} ${message || t("errorNoAnswer")}`);
      }
      throw cause;
    }
  };
}
