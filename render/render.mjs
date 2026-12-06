// Renders voicecut timelines: bundle once, render each format muted, grab frame 0 as the thumbnail.
// Usage: node render.mjs jobs.json  (written by voicecut/render.py)
import { bundle } from "@remotion/bundler";
import { renderMedia, renderStill, selectComposition } from "@remotion/renderer";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const spec = JSON.parse(readFileSync(process.argv[2], "utf8"));

const serveUrl = await bundle({
  entryPoint: join(here, "src/index.ts"),
  publicDir: spec.publicDir,
  outDir: spec.bundleDir,
  onProgress: () => {},
});

for (const job of spec.jobs) {
  const timeline = JSON.parse(readFileSync(job.props, "utf8"));
  const inputProps = { timeline };
  const composition = await selectComposition({ serveUrl, id: "VoiceCut", inputProps });
  let last = -10;
  await renderMedia({
    serveUrl, composition, inputProps,
    codec: "h264", crf: spec.crf, pixelFormat: "yuv420p", muted: true,
    concurrency: spec.concurrency ?? null,
    onProgress: ({ progress }) => {
      const pct = Math.floor(progress * 100);
      if (pct >= last + 10) { last = pct; process.stderr.write(`  render  ${timeline.aspect} ${pct}%\n`); }
    },
    outputLocation: job.out,
  });
  await renderStill({ serveUrl, composition, inputProps, frame: 0, output: job.thumb, imageFormat: "jpeg", jpegQuality: 90 });
}
