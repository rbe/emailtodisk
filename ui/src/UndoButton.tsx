import { type ReactNode, useRef } from "react";

// Takes back the change that the reader sees at the click. Pressing the button
// takes the focus from a field, which can store its text and replace the offer
// before the click ends. So the button keeps the offer of the press.
export function UndoButton<Offer>({
  offer,
  takeBack,
  busy,
  className,
  title,
  children,
}: {
  offer: Offer;
  takeBack: (offer: Offer) => void;
  busy: boolean;
  className?: string;
  title?: string;
  children: ReactNode;
}) {
  const pressed = useRef<Offer | null>(null);

  function click(): void {
    takeBack(pressed.current ?? offer);
    pressed.current = null;
  }

  return (
    <button
      type="button"
      className={className}
      title={title}
      disabled={busy}
      onPointerDown={() => (pressed.current = offer)}
      onPointerLeave={() => (pressed.current = null)}
      onClick={click}
    >
      {children}
    </button>
  );
}
