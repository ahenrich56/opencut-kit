# Kit EDL → OpenCut converter

Turns Kit's documentary edit lists into an OpenCut project file that the
fork's **Load Kit project** button (Projects page) can import.

## What it does

| Source | Input (read-only) | Output |
|---|---|---|
| Swole Potato V12 | `swole-master-work/assembly/EDL_V12.md` (28 segments) + `narration/voice-v12-full/wav/` + `narration/vo-src/*.txt` | `tools/kit-projects/swole-v12.kit.json` |
| Cuffem | `cuffem-master-work/assembly/edl.json` (68 segments) + `measured_boundaries.json` + `build_master.py` VO_SLICES / RECEIPT_AUDIO + `vo_sentences.json` | `tools/kit-projects/cuffem.kit.json` |

Output format: `{"format": "opencut-kit-project/1", "project": <SerializedProject v31>, "media": [...], "warnings": [...], "source": {...}}`.
The `project` is a plain OpenCut `SerializedProject` (schema version 31 —
see `apps/web/src/services/storage/types.ts`); the wrapper just carries the
media manifest the importer needs to match files by name.

## Usage

```bash
python3 tools/kit-edl-to-opencut.py all        # both projects
python3 tools/kit-edl-to-opencut.py swole      # just Swole V12
python3 tools/kit-edl-to-opencut.py cuffem     # just Cuffem
python3 tools/validate-kit-project.py tools/kit-projects/*.kit.json
```

Requires `ffprobe` (for source durations/dimensions) and `ffmpeg` (one
frame extraction, see below). Nothing is written into the video workdirs;
the only file the converter creates outside the fork is
`tools/kit-projects/media/swole-endcard-freeze.png`.

## Mapping (how an EDL becomes a timeline)

- **Time base:** OpenCut `MediaTime` = integer ticks, 120,000 ticks/second.
  Every second value is rounded to ticks.
- **Main video track:** one clip per EDL segment, in order, gapless.
  Clip names are human-readable: number, segment name, source file, and
  the VO line playing over it (first sentence), e.g.
  `04 · v14 side-by-side — v14-v3.mp4 · VO Ch 1: "Streaming is free."`
- **Swole video sources:** the rendered V12 segment clips do not exist yet,
  so clips point at the underlying EDL source files with the EDL window as
  trimStart/trimEnd — receipts `F1–F4` / `R1–R3`, `graphics-v3/*.mp4`,
  older graphics. Receipt files are pre-trimmed to the window in their
  filename (e.g. `R1-steamroll-3m37-4m27.mp4` *is* the 3:37–4:27 window),
  so EDL windows stated in Aysoka-source time are rebased by the file's
  own start offset; windows already inside the file are left alone.
- **Swole placement:** durations come from the EDL's own segment-frame
  plan (12,542 frames @ 30 fps), not the 2-decimal table times, which round
  inconsistently. Where a source file ends a few frames before its slot
  (R1: 50.02 s file vs 50.03 s slot), the clip is clamped to what exists
  and later clips shift by that drift (≤ 0.05 s total); each clamp is
  reported as a warning in the output.
- **Swole end card (seg 28):** 10 s video + 9.67 s last-frame freeze.
  The freeze is a generated still — the converter extracts the last frame
  of `end-card.mp4` into `tools/kit-projects/media/` and adds it as an
  image clip.
- **Swole VO:** one audio element per section (`vo-co`, `vo-ch1` …) from
  `narration/voice-v12-full/wav/`, placed at its EDL block start
  (ch7 starts 1.00 s into its segment — the silence beat). Music bed is
  `narration/music-bed-11min.wav` over the whole master.
- **Cuffem video:** the 68 rendered `assembly/segments/*.mp4` files,
  placed at `measured_boundaries.json` ends (the actual rendered
  boundaries, not the `dur_target` estimates).
- **Cuffem VO:** the 35 pre-cut `assembly/placed/vo_*.wav` slices at the
  `VO_SLICES` offsets from `build_master.py` (parsed, not copied).
  Receipt audio: the 16 pre-cut `assembly/placed/r_*.wav` files at their
  segment starts. Music: `assembly/placed/music.wav` over the whole master.
- **Clip names (Cuffem):** each video clip carries the first VO sentence
  whose master time falls inside it (from `vo_sentences.json` mapped
  through `VO_SLICES`), so a clip reads like
  `07 · 07_ch1_monster_rc [special] — "He calls himself the internet monster."`

## Known gaps (also listed in each file's `warnings`)

- **Swole VO ch5 is PARTIAL** (25.21 s of ~33.70 s): the ch5b rage line was
  refused by the voice pipeline and never generated. The ch5 VO element
  covers only what exists; ~8.5 s of the ch5 block has no VO. It will be
  complete once the line is generated and the converter re-run.
- **Swole master is 418.02 s, not 418.07 s:** the 0.05 s is the sum of the
  source-shortfall clamps above. The EDL's 418.07 s assumes sources that
  are a few frames longer than the files on disk.
- **The import does not reproduce the ffmpeg mix** (music ducking under
  receipts, gains, fades). It reproduces the *timeline*: clips, trims,
  VO and music placement. Mix levels live in `fix_mix*.py`, not in the EDL.

## Importing (in the web app)

1. On the Projects page, click **Load Kit project**.
2. Pick the `.kit.json` file (e.g. `tools/kit-projects/swole-v12.kit.json`).
3. Pick the media files it lists — select all files from the source
   folders (or multi-select the exact files; the dialog reports any
   missing ones by name). The manifest's `sourcePath` tells you where
   each file lives in the workdir.
4. The app saves the project (IndexedDB) + media (OPFS) and opens the
   editor. Clips whose file you did not pick are listed as missing — the
   project still opens, but those clips have no media until you re-import
   with the file.
