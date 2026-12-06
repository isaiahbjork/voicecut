import { useEffect, useState } from "react";
import { cancelRender, continueRender, delayRender, staticFile } from "remotion";

// Every face the painter uses. The caption face is whichever file the preset names.
const FACES: [family: string, file: string, weight: string, style: string][] = [
  ["VC Display", "BjorkGroteskDisplay-Semibold-v3.woff2", "600", "normal"],
  ["VC Display", "BjorkGroteskDisplay-Bold-v3.woff2", "700", "normal"],
  ["VC Display", "BjorkGroteskDisplay-Italic-v3.woff2", "400", "italic"],
  ["VC Body", "BjorkGroteskAlpha-Regular-v13.woff2", "400", "normal"],
  ["VC Body", "BjorkGroteskAlpha-Medium-v13.woff2", "500", "normal"],
  ["VC Mono", "GeistMono-Variable.woff2", "100 900", "normal"],
];

export const DISPLAY = '"VC Display", sans-serif';
export const BODY = '"VC Body", sans-serif';
export const MONO = '"VC Mono", ui-monospace, monospace';
export const CAPTION = '"VC Caption", sans-serif';

/** Holds the render until every face (and the caption face) has loaded. */
export function useFonts(captionFile: string, captionWeight: number) {
  const [handle] = useState(() => delayRender("voicecut fonts"));
  useEffect(() => {
    const faces = [...FACES, ["VC Caption", captionFile, String(captionWeight), "normal"] as const];
    Promise.all(
      faces.map(([family, file, weight, style]) =>
        new FontFace(family, `url(${staticFile(`fonts/${file}`)}) format("woff2")`, { weight, style })
          .load()
          .then((f) => document.fonts.add(f)),
      ),
    )
      .then(() => continueRender(handle))
      .catch((e) => cancelRender(new Error(`a font failed to load: ${e}`)));  // fail now, not at the timeout
  }, [captionFile, captionWeight, handle]);
}
