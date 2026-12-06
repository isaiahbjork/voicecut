import React from "react";
import { AbsoluteFill, useCurrentFrame } from "remotion";
import type { Style } from "../types";

/** House background: flat colour, a faint dot grid and a warm glow that drifts slightly. */
export const Stage: React.FC<{ style: Style }> = ({ style }) => {
  const frame = useCurrentFrame();
  const drift = Math.sin(frame / 90) * 3;
  return (
    <AbsoluteFill style={{ background: style.bg, overflow: "hidden" }}>
      <AbsoluteFill style={{ background: `radial-gradient(1100px 760px at 78% 16%, ${style.glow}, transparent 70%)`, transform: `translateY(${drift}px)` }} />
      {style.grid && (
        <AbsoluteFill
          style={{
            backgroundImage: "radial-gradient(rgba(255,255,255,0.07) 1px, transparent 1.2px)",
            backgroundSize: "32px 32px",
            backgroundPosition: `${-frame * 0.15}px 0px`,
            maskImage: "radial-gradient(ellipse 85% 75% at 50% 50%, black 30%, transparent 85%)",
            WebkitMaskImage: "radial-gradient(ellipse 85% 75% at 50% 50%, black 30%, transparent 85%)",
          }}
        />
      )}
    </AbsoluteFill>
  );
};
