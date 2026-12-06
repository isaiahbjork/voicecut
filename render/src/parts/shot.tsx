import React from "react";
import { Easing, interpolate, OffthreadVideo, Sequence, staticFile, useCurrentFrame } from "remotion";
import { MONO } from "../fonts";
import type { Box, Shot, Style } from "../types";

const at = (b: Box): React.CSSProperties => ({ position: "absolute", left: b.x, top: b.y, width: b.w, height: b.h });

/** The footage, cover-fit in the media box, with a slow push. Holds its last frame if the clip runs out. */
const Footage: React.FC<{ shot: Shot; fps: number; radius: number }> = ({ shot, fps, radius }) => {
  const f = useCurrentFrame();
  const len = shot.end - shot.start;
  const s = interpolate(f, [0, len], shot.push, { extrapolateRight: "clamp", easing: Easing.inOut(Easing.sin) });
  const from = Math.round(shot.clip_from * fps);
  const available = Math.max(1, Math.floor((shot.clip_duration - shot.clip_from) * fps) - 1);
  const style: React.CSSProperties = { width: "100%", height: "100%", objectFit: "cover" };
  return (
    <div style={{ ...at(shot.media), overflow: "hidden", borderRadius: radius, background: "#000" }}>
      <div style={{ position: "absolute", inset: 0, transform: `scale(${s})` }}>
        <Sequence durationInFrames={Math.min(len, available)} layout="none">
          <OffthreadVideo src={staticFile(shot.src)} startFrom={from} muted style={style} />
        </Sequence>
        {len > available && (
          <Sequence from={available} layout="none">
            <OffthreadVideo src={staticFile(shot.src)} startFrom={from + available - 1} playbackRate={0.001} muted style={style} />
          </Sequence>
        )}
      </div>
    </div>
  );
};

const WindowChrome: React.FC<{ shot: Shot; style: Style }> = ({ shot, style }) => {
  const bar = shot.media.y - shot.frame.y;
  return (
    <div style={{ ...at(shot.frame), borderRadius: 16, overflow: "hidden", border: `1px solid #343434`, background: "#0e0e0e", boxShadow: "0 50px 100px -40px rgba(0,0,0,0.95)" }}>
      <div style={{ height: bar, display: "flex", alignItems: "center", gap: 8, padding: "0 16px", borderBottom: `1px solid ${style.border}` }}>
        {[0, 1, 2].map((i) => (
          <span key={i} style={{ width: 11, height: 11, borderRadius: 99, background: "#3a3a3a" }} />
        ))}
        {shot.url && (
          <div style={{ marginLeft: 16, height: bar * 0.62, borderRadius: 7, background: "#171717", border: `1px solid ${style.border}`, display: "flex", alignItems: "center", padding: "0 12px", fontFamily: MONO, fontSize: bar * 0.36, color: style.muted }}>
            {shot.url}
          </div>
        )}
      </div>
    </div>
  );
};

export const ShotView: React.FC<{ shot: Shot; style: Style; fps: number }> = ({ shot, style, fps }) => {
  if (shot.layout === "window") {
    return (
      <>
        <WindowChrome shot={shot} style={style} />
        <Footage shot={shot} fps={fps} radius={0} />
      </>
    );
  }
  if (shot.layout === "phone") {
    return (
      <>
        <div style={{ ...at(shot.frame), borderRadius: 58, background: "#0a0a0a", border: "1px solid #2c2c2c", boxShadow: "0 60px 120px -40px rgba(0,0,0,0.95), inset 0 0 0 2px #1a1a1a" }} />
        <Footage shot={shot} fps={fps} radius={44} />
      </>
    );
  }
  if (shot.layout === "card") {
    return (
      <>
        <div style={{ ...at(shot.frame), borderRadius: 28, boxShadow: "0 40px 90px -30px rgba(0,0,0,0.9)" }} />
        <Footage shot={shot} fps={fps} radius={28} />
      </>
    );
  }
  return <Footage shot={shot} fps={fps} radius={0} />;
};
