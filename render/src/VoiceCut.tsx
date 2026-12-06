import React from "react";
import { AbsoluteFill, Sequence } from "remotion";
import { useFonts } from "./fonts";
import { Captions } from "./parts/captions";
import { Chrome, EndCard, TitleCard } from "./parts/cards";
import { ShotView } from "./parts/shot";
import { Stage } from "./parts/stage";
import { Texts } from "./parts/texts";
import type { Timeline } from "./types";

/** Paints a timeline. Every position, size and frame number comes from the timeline. */
export const VoiceCut: React.FC<{ timeline: Timeline }> = ({ timeline: tl }) => {
  useFonts(tl.style.cap_font, tl.style.cap_weight);
  return (
    <AbsoluteFill style={{ background: tl.style.bg }}>
      <Stage style={tl.style} />
      {tl.shots.map((s, i) => (
        <Sequence key={i} from={s.start} durationInFrames={Math.max(1, s.end - s.start)} layout="none">
          <ShotView shot={s} style={tl.style} fps={tl.fps} width={tl.width} height={tl.height} />
        </Sequence>
      ))}
      <Texts texts={tl.texts} style={tl.style} />
      <Captions captions={tl.captions} style={tl.style} />
      {tl.chrome && <Chrome tl={tl} />}
      <EndCard tl={tl} />
      <TitleCard tl={tl} />
    </AbsoluteFill>
  );
};
