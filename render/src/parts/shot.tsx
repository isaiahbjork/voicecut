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

/** The same footage behind a framed shot, blurred and dimmed, so a vertical frame is never half empty. */
const Backdrop: React.FC<{ shot: Shot; fps: number; width: number; height: number }> = ({ shot, fps, width, height }) => (
  <div style={{ position: "absolute", left: 0, top: 0, width, height, overflow: "hidden" }}>
    <div style={{ position: "absolute", inset: -80, filter: "blur(46px) brightness(0.42) saturate(1.15)" }}>
      <OffthreadVideo src={staticFile(shot.src)} startFrom={Math.round(shot.clip_from * fps)} muted style={{ width: "100%", height: "100%", objectFit: "cover" }} />
    </div>
  </div>
);

/** A soft dark gradient under the captions on full-bleed footage. */
const Scrim: React.FC<{ width: number; height: number }> = ({ width, height }) => (
  <div style={{ position: "absolute", left: 0, top: height * 0.45, width, height: height * 0.55, background: "linear-gradient(180deg, rgba(0,0,0,0) 0%, rgba(0,0,0,0.5) 55%, rgba(0,0,0,0.62) 100%)" }} />
);

export const ShotView: React.FC<{ shot: Shot; style: Style; fps: number; width: number; height: number }> = ({ shot, style, fps, width, height }) => {
  const back = shot.backdrop ? <Backdrop shot={shot} fps={fps} width={width} height={height} /> : null;
  if (shot.layout === "window") {
    return (
      <>
        {back}
        <WindowChrome shot={shot} style={style} />
        <Footage shot={shot} fps={fps} radius={0} />
      </>
    );
  }
  if (shot.layout === "phone") {
    return (
      <>
        {back}
        <div style={{ ...at(shot.frame), borderRadius: 58, background: "#0a0a0a", border: "1px solid #2c2c2c", boxShadow: "0 60px 120px -40px rgba(0,0,0,0.95), inset 0 0 0 2px #1a1a1a" }} />
        <Footage shot={shot} fps={fps} radius={44} />
      </>
    );
  }
  if (shot.layout === "card") {
    return (
      <>
        {back}
        <div style={{ ...at(shot.frame), borderRadius: 28, boxShadow: "0 40px 90px -30px rgba(0,0,0,0.9)" }} />
        <Footage shot={shot} fps={fps} radius={28} />
      </>
    );
  }
  return (
    <>
      <Footage shot={shot} fps={fps} radius={0} />
      {style.cap_outline && <Scrim width={width} height={height} />}
    </>
  );
};
