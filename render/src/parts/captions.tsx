import React from "react";
import { interpolate, useCurrentFrame } from "remotion";
import { CAPTION } from "../fonts";
import type { Caption, Style } from "../types";

const outline = (c: string) =>
  [[-3, 0], [3, 0], [0, -3], [0, 3], [-2, -2], [2, -2], [-2, 2], [2, 2]].map(([x, y]) => `${x}px ${y}px 0 ${c}`).join(", ") +
  `, 0 6px 18px rgba(0,0,0,0.55)`;

/**
 * Word-by-word captions. Every word sits where Python measured it (kerning and ligatures off, so the
 * advance widths match); a word lights up while it is spoken and stays lit until the page clears.
 */
export const Captions: React.FC<{ captions: Caption[]; style: Style }> = ({ captions, style }) => {
  const f = useCurrentFrame();
  const page = captions.find((c) => f >= c.start && f < c.end);
  if (!page) return null;
  const enter = interpolate(f - page.start, [0, 5], [0, 1], { extrapolateRight: "clamp" });
  const words = page.lines.flatMap((l) => l.words);
  const lh = style.cap_size * style.cap_line_height;
  return (
    <div
      style={{
        position: "absolute", left: page.box.x, top: page.box.y, width: page.box.w, height: page.box.h,
        background: style.cap_plate ?? undefined, borderRadius: style.cap_plate ? 18 : 0,
        opacity: enter, transform: `translateY(${(1 - enter) * 10}px)`,
      }}
    >
      {page.lines.map((line, li) =>
        line.words.map((w, wi) => {
          const idx = words.indexOf(w);
          const next = words[idx + 1];
          const active = f >= w.start && f < (next ? next.start : w.end);
          const reached = f >= w.start;
          const marked = w.emphasis && reached && !!style.cap_mark;
          const color = marked ? "#0b0b0c" : w.emphasis && reached ? style.cap_emphasis : active ? style.cap_active : reached ? style.cap_spoken : style.cap_color;
          const pop = active && style.cap_pop > 1 ? interpolate(f - w.start, [0, 3, 7], [1, style.cap_pop, style.cap_pop * 0.985], { extrapolateRight: "clamp" }) : 1;
          return (
            <span
              key={`${li}-${wi}`}
              style={{
                position: "absolute", left: w.x, top: line.y, width: w.w, height: lh, lineHeight: `${lh}px`,
                fontFamily: CAPTION, fontWeight: style.cap_weight, fontSize: style.cap_size,
                letterSpacing: `${style.cap_tracking}em`, whiteSpace: "nowrap",
                fontKerning: "none", fontFeatureSettings: '"kern" 0, "liga" 0, "calt" 0',
                color, transform: `scale(${pop})`, transformOrigin: "50% 60%",
                textShadow: style.cap_outline && !marked ? outline(style.cap_outline) : undefined,
                background: marked ? style.cap_mark ?? undefined : undefined,
                borderRadius: marked ? 8 : 0,
                boxShadow: marked ? `0 0 0 6px ${style.cap_mark}` : undefined, // MARK_PAD in captions.py
              }}
            >
              {w.text}
            </span>
          );
        }),
      )}
    </div>
  );
};
