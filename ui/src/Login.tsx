import { useEffect, useState } from "react";
import { SIGNED_OUT_EVENT } from "./api";
import type { Translate } from "./language";

// The address of the login service. The server writes it into the page when it
// uses one (ADR-0019).
function loginService(): string | null {
  const meta = document.querySelector<HTMLMetaElement>(
    'meta[name="login-service"]',
  );
  return meta?.content ?? null;
}

// The link to the page where the owner signs out of this browser or of all browsers.
export function SignOutLink({ t }: { t: Translate }) {
  const address = loginService();
  return address ? <a href={address}>{t("signOut")}</a> : null;
}

// Says that the sign-in ended while a page is open, so that no typed text gets lost.
export function SignedOutNotice({ t }: { t: Translate }) {
  const [signedOut, setSignedOut] = useState(false);
  useEffect(() => {
    const show = () => setSignedOut(true);
    document.addEventListener(SIGNED_OUT_EVENT, show);
    return () => document.removeEventListener(SIGNED_OUT_EVENT, show);
  }, []);
  if (!signedOut || !loginService()) return null;
  return (
    <section className="notice" role="alert">
      <p>{t("signInEnded")}</p>
      <a
        href="/login"
        target="_blank"
        rel="noopener"
        onClick={() => setSignedOut(false)}
      >
        {t("signInAgain")}
      </a>
    </section>
  );
}
