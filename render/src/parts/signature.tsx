import React, { useId } from "react";
import { useCurrentFrame, useVideoConfig } from "remotion";
import { NAME_DRAW_SECONDS, NAME_OUTLINE, NAME_SEGMENTS, NAME_VIEWBOX } from "./name-paths";

// The author's mark: the signature "Isaiah Bjorklund" (outline + pen-stroke segments in name-paths.ts).
const [, , VB_W, VB_H] = NAME_VIEWBOX.split(" ").map(Number);
export const SIG_ASPECT = VB_W / VB_H;

export const Signature: React.FC<{ height: number; color?: string; style?: React.CSSProperties }> = ({ height, color = "#f4f2ee", style }) => (
  <svg width={height * SIG_ASPECT} height={height} viewBox={NAME_VIEWBOX} role="img" aria-label="Isaiah Bjorklund" style={{ display: "block", overflow: "visible", ...style }}>
    <path d={NAME_OUTLINE} fill={color} />
  </svg>
);

/** The signature written in with a pen, from frame `start`. */
export const SignatureDraw: React.FC<{ height: number; start?: number; speed?: number; color?: string }> = ({ height, start = 0, speed = 1.3, color = "#f4f2ee" }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const id = "sig" + useId().replace(/[^a-zA-Z0-9]/g, "");
  const t = ((frame - start) / fps) * speed;
  if (t >= NAME_DRAW_SECONDS + 0.06) return <Signature height={height} color={color} />;
  return (
    <svg width={height * SIG_ASPECT} height={height} viewBox={NAME_VIEWBOX} aria-label="Isaiah Bjorklund" style={{ display: "block", overflow: "visible" }}>
      <defs>
        <mask id={id} maskUnits="userSpaceOnUse" x={-200} y={-1400} width={9300} height={2100}>
          {NAME_SEGMENTS.map(([d, w, delay, dur], i) => {
            const p = Math.max(0, Math.min(1, (t - delay) / Math.max(dur, 0.009)));
            if (p <= 0) return null;
            return <path key={i} d={d} fill="none" stroke="#fff" strokeWidth={w * 1.15} strokeLinecap="round" strokeLinejoin="round" pathLength={1} strokeDasharray="1 2" strokeDashoffset={1 - p} />;
          })}
        </mask>
      </defs>
      <path d={NAME_OUTLINE} fill={color} mask={`url(#${id})`} />
    </svg>
  );
};
