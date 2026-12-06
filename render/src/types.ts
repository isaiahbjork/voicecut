// Mirrors voicecut/timeline.py. Python lays everything out; this side only paints it.

export type Box = { x: number; y: number; w: number; h: number };

export type Shot = {
  clip: string;
  src: string;
  kind: "desktop" | "mobile";
  layout: "window" | "phone" | "full" | "card";
  start: number;
  end: number;
  clip_from: number;
  clip_duration: number;
  push: [number, number];
  frame: Box;
  media: Box;
  source: [number, number];
  url: string | null;
  why: string;
  backdrop: boolean;
};

export type CapWord = { text: string; x: number; w: number; start: number; end: number; emphasis: boolean };
export type Caption = { start: number; end: number; box: Box; lines: { y: number; words: CapWord[] }[] };

export type Text = {
  kind: "lower" | "headline" | "label";
  start: number;
  end: number;
  box: Box;
  lines: string[];
  sub: string | null;
  size: number;
  sub_size: number;
};

export type Style = {
  bg: string;
  text: string;
  muted: string;
  accent: string;
  panel: string;
  border: string;
  grid: boolean;
  glow: string;
  cap_font: string;
  cap_weight: number;
  cap_size: number;
  cap_line_height: number;
  cap_tracking: number;
  cap_color: string;
  cap_spoken: string;
  cap_active: string;
  cap_emphasis: string;
  cap_plate: string | null;
  cap_outline: string | null;
  cap_pop: number;
  cap_mark: string | null;
};

export type Timeline = {
  aspect: "9x16" | "16x9";
  fps: number;
  width: number;
  height: number;
  duration: number;
  preset: string;
  style: Style;
  safe: Box;
  title: { kicker: string | null; text: string; out: number };
  shots: Shot[];
  captions: Caption[];
  texts: Text[];
  end: { start: number; line: string | null; url: string | null; logo: string | null; byline: string | null };
  chrome: boolean;
  progress: number[];
};
