import React from "react";
import { interpolate, useCurrentFrame } from "remotion";
import { BODY, DISPLAY, MONO } from "../fonts";
import type { Style, Text } from "../types";

const fade = (f: number, t: Text, len = 8) =>
  Math.min(interpolate(f - t.start, [0, len], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }),
    interpolate(t.end - f, [0, len], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }));

const Lower: React.FC<{ t: Text; style: Style }> = ({ t, style }) => {
  const f = useCurrentFrame();
  const p = fade(f, t);
  return (
    <div style={{ position: "absolute", left: t.box.x, top: t.box.y, width: t.box.w, height: t.box.h, opacity: p, transform: `translateX(${(1 - p) * -14}px)`,
      background: "rgba(14,14,14,0.9)", border: `1px solid ${style.border}`, borderRadius: 12, padding: "16px 22px 16px 36px", boxSizing: "border-box" }}>
      <span style={{ position: "absolute", left: 18, top: 18, bottom: 18, width: 4, borderRadius: 2, background: style.accent }} />
      <div style={{ fontFamily: BODY, fontWeight: 500, fontSize: t.size, lineHeight: 1.2, color: style.text, whiteSpace: "nowrap", fontKerning: "none" }}>{t.lines[0]}</div>
      {t.sub && <div style={{ fontFamily: MONO, fontSize: t.sub_size, lineHeight: 1.5, letterSpacing: "0.12em", textTransform: "uppercase", color: style.muted, whiteSpace: "nowrap" }}>{t.sub}</div>}
    </div>
  );
};

/** A headline; *word* is the italic accent. Words rise in one after another. */
const Headline: React.FC<{ t: Text; style: Style }> = ({ t, style }) => {
  const f = useCurrentFrame();
  const out = interpolate(t.end - f, [0, 8], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  let k = 0;
  return (
    <div style={{ position: "absolute", left: t.box.x, top: t.box.y, width: t.box.w + 40, opacity: out }}>
      {t.lines.map((line, li) => (
        <div key={li} style={{ fontFamily: DISPLAY, fontWeight: 600, fontSize: t.size, lineHeight: 1.05, letterSpacing: "-0.03em", color: style.text, whiteSpace: "nowrap", fontKerning: "none" }}>
          {line.split(" ").map((w, wi) => {
            const p = interpolate(f - t.start - k++ * 2, [0, 9], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
            const accent = w.startsWith("*");
            return (
              <span key={wi} style={{ display: "inline-block", overflow: "hidden", verticalAlign: "top", paddingBottom: t.size * 0.12, marginBottom: -t.size * 0.12, marginRight: wi < line.split(" ").length - 1 ? "0.26em" : 0 }}>
                <span style={{ display: "inline-block", transform: `translateY(${(1 - p) * 100}%)`, fontStyle: accent ? "italic" : "normal", fontWeight: accent ? 400 : 600, color: accent ? style.accent : undefined }}>
                  {w.replace(/\*/g, "")}
                </span>
              </span>
            );
          })}
        </div>
      ))}
    </div>
  );
};

const Label: React.FC<{ t: Text; style: Style }> = ({ t, style }) => {
  const f = useCurrentFrame();
  return (
    <div style={{ position: "absolute", left: t.box.x, top: t.box.y, opacity: fade(f, t, 6), fontFamily: MONO, fontSize: t.size, letterSpacing: "0.18em", color: style.muted, whiteSpace: "nowrap" }}>
      {t.lines[0]}
    </div>
  );
};

export const Texts: React.FC<{ texts: Text[]; style: Style }> = ({ texts, style }) => {
  const f = useCurrentFrame();
  return (
    <>
      {texts.filter((t) => f >= t.start && f < t.end).map((t, i) =>
        t.kind === "lower" ? <Lower key={i} t={t} style={style} /> : t.kind === "headline" ? <Headline key={i} t={t} style={style} /> : <Label key={i} t={t} style={style} />,
      )}
    </>
  );
};
