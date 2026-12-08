import { useEffect } from 'react';
import { useCaraVoice } from '../../context/CaraVoiceContext';

// Highlights the part CARA is talking about: any element marked data-cara-focus="<target>" (a space-separated list is
// allowed) gets a pulsing outline and is scrolled into view. Outline + shadow only, so the layout never moves.
// Red-ish when the rules flag a problem there, cyan when CARA is only showing it.
export default function CaraFocusHighlighter() {
  const { focus } = useCaraVoice();

  useEffect(() => {
    if (!focus) return undefined;
    let cancelled = false;
    const sel = `[data-cara-focus~="${focus.target}"]`;
    (async () => {
      // wait for the screen to open (and for the layout's scroll-to-top on route change)
      for (let i = 0; i < 40 && !cancelled; i += 1) {
        const el = document.querySelector(sel);
        if (el) {
          await new Promise((r) => setTimeout(r, 250));
          if (!cancelled) el.scrollIntoView({ behavior: 'smooth', block: 'center' });
          return;
        }
        await new Promise((r) => setTimeout(r, 100));
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [focus]);

  if (!focus) return null;
  const rgb = focus.problem ? '255,180,171' : '0,212,255'; // theme `error` / `primary-container`
  return (
    <style>{`
      [data-cara-focus~="${focus.target}"] {
        outline: 3px solid rgb(${rgb});
        outline-offset: -3px; /* drawn inside the card, so a parent with overflow-hidden never clips it */
        animation: cara-focus-pulse 1.6s ease-in-out infinite;
        --cara-focus-rgb: ${rgb};
      }
    `}</style>
  );
}
