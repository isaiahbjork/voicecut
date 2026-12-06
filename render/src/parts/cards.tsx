import React from "react";
import { AbsoluteFill, interpolate, useCurrentFrame } from "remotion";
import { DISPLAY, MONO } from "../fonts";
import type { Timeline } from "../types";
import { Stage } from "./stage";
import { Signature, SignatureDraw } from "./signature";

/** Fully formed on frame 0, so the first frame is the grid cover. Clears at `title.out`. */
export const TitleCard: React.FC<{ tl: Timeline }> = ({ tl }) => {
  const f = useCurrentFrame();
  const p = interpolate(f, [tl.title.out, tl.title.out + 8], [1, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  if (p <= 0) return null;
  const tall = tl.aspect === "9x16";
  const size = tall ? 104 : 96;
  return (
    <AbsoluteFill style={{ opacity: p, transform: `translateY(${(1 - p) * -30}px)` }}>
      <Stage style={tl.style} />
      <div style={{ position: "absolute", left: tl.safe.x, top: tall ? 268 : 52 }}>
        {tl.end.logo && <Signature height={tall ? 52 : 40} color="rgba(244,242,238,0.92)" />}
      </div>
      <div style={{ position: "absolute", left: tl.safe.x, width: tall ? tl.safe.w : 1300, top: "50%", transform: "translateY(-50%)" }}>
        {tl.title.kicker && (
          <div style={{ display: "flex", alignItems: "center", gap: 14, fontFamily: MONO, fontSize: tall ? 24 : 20, letterSpacing: "0.16em", textTransform: "uppercase", color: tl.style.muted, marginBottom: 30 }}>
            <span style={{ width: 11, height: 11, borderRadius: 2, background: tl.style.accent }} />
            {tl.title.kicker}
          </div>
        )}
        <div style={{ fontFamily: DISPLAY, fontWeight: 600, fontSize: size, lineHeight: 1.0, letterSpacing: "-0.035em", color: tl.style.text }}>
          {tl.title.text.split(" ").map((w, i) => {
            const accent = w.startsWith("*");
            return (
              <span key={i} style={{ fontStyle: accent ? "italic" : "normal", fontWeight: accent ? 400 : 600, color: accent ? tl.style.accent : undefined }}>
                {w.replace(/\*/g, "")}{" "}
              </span>
            );
          })}
        </div>
      </div>
    </AbsoluteFill>
  );
};

/** The close: the signature written in, the byline, the closing line and the link as plain mono text. */
export const EndCard: React.FC<{ tl: Timeline }> = ({ tl }) => {
  const f = useCurrentFrame() - tl.end.start;
  if (f < 0) return null;
  const p = interpolate(f, [0, 10], [0, 1], { extrapolateRight: "clamp" });
  const line = interpolate(f, [30, 44], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  const tall = tl.aspect === "9x16";
  return (
    <AbsoluteFill style={{ opacity: p }}>
      <Stage style={tl.style} />
      <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", flexDirection: "column", gap: 0 }}>
        {tl.end.line && (
          <div style={{ fontFamily: DISPLAY, fontWeight: 600, fontSize: tall ? 64 : 58, letterSpacing: "-0.03em", color: tl.style.text, textAlign: "center", maxWidth: tl.safe.w, marginBottom: 56, opacity: interpolate(f, [4, 14], [0, 1], { extrapolateRight: "clamp" }) }}>
            {tl.end.line}
          </div>
        )}
        {tl.end.logo && <SignatureDraw height={tall ? 96 : 84} start={8} />}
        {tl.end.byline && (
          <div style={{ marginTop: 28, fontFamily: MONO, fontSize: tall ? 22 : 18, letterSpacing: "0.2em", textTransform: "uppercase", color: tl.style.muted, opacity: line }}>{tl.end.byline}</div>
        )}
        {tl.end.url && (
          <div style={{ marginTop: 14, fontFamily: MONO, fontSize: tall ? 24 : 20, letterSpacing: "0.04em", color: tl.style.text, opacity: line }}>{tl.end.url}</div>
        )}
      </AbsoluteFill>
    </AbsoluteFill>
  );
};

/** 16:9 studio chrome: the signature top left and a progress hairline with a tick per beat. */
export const Chrome: React.FC<{ tl: Timeline }> = ({ tl }) => {
  const f = useCurrentFrame();
  const hide = interpolate(f, [tl.end.start - 6, tl.end.start], [1, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  const w = tl.width - 144;
  return (
    <AbsoluteFill style={{ opacity: hide }}>
      <div style={{ position: "absolute", left: 72, top: 40 }}>{tl.end.logo && <Signature height={34} color="rgba(244,242,238,0.9)" />}</div>
      <div style={{ position: "absolute", left: 72, width: w, top: tl.height - 40, height: 2, background: "rgba(255,255,255,0.08)", borderRadius: 2 }}>
        <div style={{ width: `${(f / tl.end.start) * 100}%`, maxWidth: "100%", height: "100%", background: tl.style.accent, borderRadius: 2 }} />
        {tl.progress.slice(1).map((p, i) => (
          <span key={i} style={{ position: "absolute", left: (p / tl.end.start) * w, top: -3, width: 2, height: 8, background: f >= p ? tl.style.accent : "rgba(255,255,255,0.22)" }} />
        ))}
      </div>
    </AbsoluteFill>
  );
};
