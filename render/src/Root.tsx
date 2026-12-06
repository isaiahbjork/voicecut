import React from "react";
import { Composition } from "remotion";
import { VoiceCut } from "./VoiceCut";
import type { Timeline } from "./types";

const empty: Timeline = {
  aspect: "16x9", fps: 30, width: 1920, height: 1080, duration: 60, preset: "studio",
  style: {
    bg: "#111111", text: "#ededed", muted: "rgba(237,237,237,0.56)", accent: "#ec5c13", panel: "#141414",
    border: "#232323", grid: true, glow: "rgba(236,92,19,0.10)", cap_font: "BjorkGroteskDisplay-Semibold-v3.woff2",
    cap_weight: 600, cap_size: 46, cap_line_height: 1.16, cap_tracking: -0.01, cap_color: "#999", cap_spoken: "#fff",
    cap_active: "#fff", cap_emphasis: "#ec5c13", cap_plate: null, cap_outline: null, cap_pop: 1, cap_mark: null,
  },
  safe: { x: 96, y: 54, w: 1728, h: 930 },
  title: { kicker: null, text: "voicecut", out: 12 },
  shots: [], captions: [], texts: [],
  end: { start: 30, line: null, url: null, logo: null, byline: null },
  chrome: false, progress: [0],
};

export const Root: React.FC = () => (
  <Composition
    id="VoiceCut"
    component={VoiceCut}
    defaultProps={{ timeline: empty }}
    calculateMetadata={({ props }) => ({
      durationInFrames: props.timeline.duration,
      fps: props.timeline.fps,
      width: props.timeline.width,
      height: props.timeline.height,
    })}
  />
);
