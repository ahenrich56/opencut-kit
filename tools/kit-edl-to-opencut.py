#!/usr/bin/env python3
"""Convert Kit's documentary edit lists into an OpenCut project file.

Reads the two source timelines (read-only) and emits a `.kit.json` wrapper:

    {
      "format": "opencut-kit-project/1",
      "projectName": ...,
      "source": {...},            # where every number came from
      "warnings": [...],          # honest gaps (missing VO, freeze frames, ...)
      "project": <SerializedProject, schema version 31>,
      "media": [                  # one entry per file the user must pick at import
        {"mediaId", "fileName", "type", "sourcePath", "durationSec",
         "width", "height", "sizeBytes"}
      ]
    }

Sources
-------
* Swole Potato — ``swole-master-work/assembly/EDL_V12.md`` (Markdown table,
  28 segments, master 418.07 s @ 30 fps). Video clips point at the underlying
  source files (receipts F1-F4 / R1-R3, graphics-v3, old graphics) with
  trimStart/trimEnd set to the EDL window — the rendered V12 segment clips do
  not exist yet (segments_v12/ was never built; vo-ch5 is still pending).
  VO comes from ``narration/voice-v12-full/wav/`` (durations match the EDL
  exactly). Clip names carry the VO section + first spoken sentence so a clip
  is identifiable at a glance.
* Cuffem — ``cuffem-master-work/assembly/edl.json`` (68 segments) +
  ``measured_boundaries.json`` (actual rendered-segment boundaries, used for
  placement) + ``build_master.py`` VO_SLICES / RECEIPT_AUDIO (parsed, not
  copied) + ``vo_sentences.json`` (per-sentence text for clip names).

Time base: OpenCut MediaTime = integer ticks, TICKS_PER_SECOND = 120_000
(``rust/crates/time/src/media_time.rs``). All seconds are rounded to ticks.

Schema reference: ``apps/web/src/services/storage/types.ts``
(SerializedProject), ``apps/web/src/timeline/types.ts`` (elements),
``apps/web/src/project/types.ts`` (TProject). Project version 31
(CURRENT_PROJECT_VERSION).

Usage:
    python3 tools/kit-edl-to-opencut.py swole [--out-dir tools/kit-projects]
    python3 tools/kit-edl-to-opencut.py cuffem
    python3 tools/kit-edl-to-opencut.py all
    python3 tools/kit-edl-to-opencut.py swole --swole-root /path/to/workdir

The emitted file is loaded by the web app's "Load Kit project" button
(/projects page) — see tools/kit-edl-to-opencut/README.md.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import uuid
from datetime import datetime, timezone

TICKS_PER_SECOND = 120_000
CURRENT_PROJECT_VERSION = 31
NAMESPACE = uuid.NAMESPACE_URL

SWOLE_ROOT_DEFAULT = os.path.expanduser(
    "~/workspace/faceless-channels/avatar-doc-test/swole-master-work"
)
CUFFEM_ROOT_DEFAULT = os.path.expanduser(
    "~/workspace/faceless-channels/avatar-doc-test/cuffem-master-work"
)

# OpenCut default element params (apps/web/src/params/registry.ts +
# apps/web/src/timeline/defaults.ts). Video/image = visual params only;
# audio = volume 0 dB, not muted.
VIDEO_PARAMS = {
    "transform.positionX": 0,
    "transform.positionY": 0,
    "transform.scaleX": 1,
    "transform.scaleY": 1,
    "transform.rotate": 0,
    "opacity": 1,
    "blendMode": "normal",
}
AUDIO_PARAMS = {"volume": 0, "muted": False}


def ticks(seconds: float) -> int:
    return int(round(seconds * TICKS_PER_SECOND))


def uid(*parts: str) -> str:
    return str(uuid.uuid5(NAMESPACE, "kit:" + ":".join(parts)))


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


# ---------------------------------------------------------------- ffprobe

_probe_cache: dict[str, dict] = {}


def probe(path: str) -> dict:
    """ffprobe duration (s) + width/height for a media file."""
    if path in _probe_cache:
        return _probe_cache[path]
    out = subprocess.run(
        [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration,size",
            "-show_entries", "stream=width,height",
            "-of", "json", path,
        ],
        capture_output=True, text=True,
    )
    if out.returncode != 0:
        raise RuntimeError(f"ffprobe failed on {path}: {out.stderr.strip()}")
    data = json.loads(out.stdout)
    # Images have no format duration; duration 0 means "still".
    dur = data["format"].get("duration")
    info: dict = {"duration": float(dur) if dur is not None else 0.0}
    if "size" in data["format"]:
        info["size"] = int(data["format"]["size"])
    for stream in data.get("streams", []):
        if "width" in stream:
            info["width"] = int(stream["width"])
            info["height"] = int(stream["height"])
            break
    _probe_cache[path] = info
    return info


def parse_clock(text: str) -> float:
    """'82' | '10.47' | '3:37' | '0:53' -> seconds."""
    text = text.strip()
    if ":" in text:
        minutes, seconds = text.split(":", 1)
        return int(minutes) * 60 + float(seconds)
    return float(text)


def parse_window(text: str) -> tuple[float, float] | None:
    """'82–87' / '3:37–4:27' / '0–10.47' -> (start, end) seconds, or None."""
    m = re.search(r"(\d+(?::\d+)?(?:\.\d+)?)\s*[–—-]\s*(\d+(?::\d+)?(?:\.\d+)?)", text)
    if not m:
        return None
    return parse_clock(m.group(1)), parse_clock(m.group(2))


def first_sentence(text: str, limit: int = 64) -> str:
    """First sentence of a VO text file, truncated for use in a clip name."""
    flat = " ".join(text.split())
    m = re.search(r"[.!?]\s", flat)
    sent = flat[: m.start() + 1] if m else flat
    if len(sent) > limit:
        sent = sent[: limit - 1].rstrip() + "…"
    return sent


# ---------------------------------------------------------------- builders

class MediaRegistry:
    """Deduped media manifest; one entry per file the importer must match."""

    def __init__(self) -> None:
        self.entries: dict[str, dict] = {}

    def add(self, project: str, path: str, media_id: str, source_label: str) -> str:
        if media_id in self.entries:
            return media_id
        info = probe(path)
        kind = "audio" if path.lower().endswith(".wav") else (
            "image" if path.lower().endswith((".png", ".jpg", ".jpeg")) else "video"
        )
        self.entries[media_id] = {
            "mediaId": media_id,
            "fileName": os.path.basename(path),
            "type": kind,
            "sourcePath": source_label,
            "durationSec": round(info["duration"], 3),
            "width": info.get("width"),
            "height": info.get("height"),
            "sizeBytes": info.get("size"),
        }
        return media_id


def video_element(*, project: str, index: int, media_id: str, name: str,
                  start: float, duration: float, trim_start: float,
                  trim_end: float, source_duration: float) -> dict:
    return {
        "id": uid(project, "video", str(index)),
        "type": "video",
        "mediaId": media_id,
        "name": name,
        "duration": ticks(duration),
        "startTime": ticks(start),
        "trimStart": ticks(trim_start),
        "trimEnd": ticks(max(0.0, trim_end)),
        "sourceDuration": ticks(source_duration),
        "isSourceAudioEnabled": True,
        "hidden": False,
        "params": dict(VIDEO_PARAMS),
    }


def image_element(*, project: str, index: int, media_id: str, name: str,
                  start: float, duration: float) -> dict:
    return {
        "id": uid(project, "image", str(index)),
        "type": "image",
        "mediaId": media_id,
        "name": name,
        "duration": ticks(duration),
        "startTime": ticks(start),
        "trimStart": 0,
        "trimEnd": 0,
        "hidden": False,
        "params": dict(VIDEO_PARAMS),
    }


def audio_element(*, project: str, track: str, index: int, media_id: str, name: str,
                  start: float, duration: float, trim_start: float,
                  trim_end: float, source_duration: float) -> dict:
    return {
        "id": uid(project, "audio", track, str(index)),
        "type": "audio",
        "sourceType": "upload",
        "mediaId": media_id,
        "name": name,
        "duration": ticks(duration),
        "startTime": ticks(start),
        "trimStart": ticks(trim_start),
        "trimEnd": ticks(max(0.0, trim_end)),
        "sourceDuration": ticks(source_duration),
        "params": dict(AUDIO_PARAMS),
    }


def build_project(*, slug: str, name: str, total_sec: float,
                  video_elements: list[dict], audio_tracks: list[dict]) -> dict:
    scene_id = uid(slug, "scene", "main")
    main_track_id = uid(slug, "track", "main")
    tracks: dict = {
        "overlay": [],
        "main": {
            "id": main_track_id,
            "name": "Main",
            "type": "video",
            "elements": video_elements,
            "muted": False,
            "hidden": False,
        },
        "audio": audio_tracks,
    }
    ts = now_iso()
    return {
        "metadata": {
            "id": uid(slug, "project"),
            "name": name,
            "duration": ticks(total_sec),
            "createdAt": ts,
            "updatedAt": ts,
        },
        "scenes": [
            {
                "id": scene_id,
                "name": "Main scene",
                "isMain": True,
                "tracks": tracks,
                "bookmarks": [],
                "createdAt": ts,
                "updatedAt": ts,
            }
        ],
        "currentSceneId": scene_id,
        "settings": {
            "fps": {"numerator": 30, "denominator": 1},
            "canvasSize": {"width": 1920, "height": 1080},
            "canvasSizeMode": "preset",
            "lastCustomCanvasSize": None,
            "originalCanvasSize": None,
            "background": {"type": "color", "color": "#000000"},
        },
        "version": CURRENT_PROJECT_VERSION,
    }


# ---------------------------------------------------------------- Swole

SWOLE_RECEIPTS = {
    "F1": "F1-teabag-montage-0m00-0m53.mp4",
    "F2": "F2-1v1me-0m53-1m03.mp4",
    "F3": "F3-screen-dark-4m41-4m57.mp4",
    "F4": "F4-teabag-1m45-2m30.mp4",
    "R1": "R1-steamroll-3m37-4m27.mp4",
    "R2": "R2-damage-reduction-rey-5m05-6m47.mp4",
    "R3": "R3-anakin-glitch-7m19-7m59.mp4",
}

# VO section key -> (placed wav file in narration/voice-v12-full/wav/,
#                   vo-src text file). EDL §1 gives each section's start
# (its first segment) and duration; ch7 starts 1.00 s into its segment
# (silence beat, EDL §1 seg 27 visual column).
SWOLE_VO_FILES = {
    "co": "vo-co.wav",
    "ch1": "vo-ch1.wav",
    "ch2": "vo-ch2.wav",
    "ch3a": "vo-ch3a-setup.wav",
    "ch3b": "vo-ch3b-react.wav",
    "ch4a": "vo-ch4a.wav",
    "ch4b": "vo-ch4b-react.wav",
    "ch5": "vo-ch5-PARTIAL.wav",  # full ch5 (~33.70 s) does not exist yet
    "ch6": "vo-ch6.wav",
    "ch7": "vo-ch7.wav",
}


def build_swole(root: str, out_dir: str) -> tuple[dict, list[str]]:
    warnings: list[str] = []
    edl_path = os.path.join(root, "assembly", "EDL_V12.md")
    with open(edl_path) as f:
        edl_text = f.read()

    rows = []
    for line in edl_text.splitlines():
        line = line.strip()
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) < 8 or not cells[0].isdigit():
            continue
        rows.append(cells)
    assert len(rows) == 28, f"expected 28 EDL rows, got {len(rows)}"

    # Frame-exact durations: the EDL's own segment-frame plan (§1, verified
    # by computation). The table's 2-decimal times round inconsistently
    # (e.g. seg 13: range 50.04 vs Dur 50.03 vs 1501 frames = 50.0333 s),
    # so the frame plan — not the table — drives placement. A clip is
    # clamped to its source's visible span when the file is a hair shorter
    # than its slot (R1: 50.0166 s file vs 50.0333 s slot); starts are then
    # cumulative, so the timeline stays gapless and the drift from the EDL
    # master times stays under ~0.02 s.
    m_frames = re.search(r"Segment-frame plan(.*?)\nSum =", edl_text, re.S)
    assert m_frames, "segment-frame plan not found in EDL"
    frame_plan = [int(x) for x in re.findall(r"\d+", m_frames.group(1))]
    assert len(frame_plan) == 28 and sum(frame_plan) == 12542, (
        f"frame plan parsed as {len(frame_plan)} entries summing "
        f"{sum(frame_plan)}")

    # VO section texts for clip names.
    vo_text: dict[str, str] = {}
    for key in SWOLE_VO_FILES:
        p = os.path.join(root, "narration", "vo-src", f"{key}.txt")
        with open(p) as f:
            vo_text[key] = first_sentence(f.read())

    media = MediaRegistry()
    video_elements: list[dict] = []
    vo_sections: dict[str, dict] = {}  # key -> {start, dur}
    seg_vo: dict[int, str] = {}        # segment number -> vo section key
    cursor = 0.0

    for cells in rows:
        num = int(cells[0])
        master = parse_window(cells[1])
        assert master, f"seg {num}: cannot parse master range {cells[1]!r}"
        table_start, table_end = master
        dur = frame_plan[num - 1] / 30.0
        assert abs((table_end - table_start) - dur) < 0.05, (
            f"seg {num}: frame plan {dur:.4f}s vs table "
            f"{table_end - table_start:.2f}s")
        start = cursor
        segment_name = re.sub(r"\*+", "", cells[2]).strip()
        source_cell = cells[3]
        vo_cell = cells[5]

        # --- VO section bookkeeping from the VO column ---
        vo_key: str | None = None
        m = re.match(r"(co|ch\d+[ab]?)\s*[≈~]?\s*(\d+(?:\.\d+)?)\s*$", vo_cell)
        if m:
            vo_key = m.group(1)
            vo_sections[vo_key] = {"start": start, "dur": float(m.group(2))}
            seg_vo[num] = vo_key
        elif re.match(r"(co|ch\d+[ab]?)\s+ends\s+", vo_cell):
            vo_key = re.match(r"(co|ch\d+[ab]?)", vo_cell).group(1)  # type: ignore
            seg_vo[num] = vo_key
        elif re.match(r"(co|ch\d+[ab]?)\s*$", vo_cell):
            vo_key = vo_cell.strip()
            seg_vo[num] = vo_key
        elif vo_cell.strip() not in ("—", ""):
            warnings.append(f"seg {num}: unparsed VO cell {vo_cell!r}")

        # --- source file + window ---
        src_rel: str
        window: tuple[float, float] | None
        if "graphics-v3/" in source_cell:
            fname = source_cell.split("graphics-v3/")[1].split()[0].strip("`")
            src_rel = f"graphics-v3/{fname}"
            window = None
        elif "graphics/" in source_cell:
            m2 = re.search(r"graphics/([^\s*`]+)", source_cell)
            assert m2, f"seg {num}: cannot parse graphics source {source_cell!r}"
            src_rel = f"graphics/{m2.group(1)}"
            window = None
        else:
            m3 = re.match(r"\s*(F\d|R\d)\b", source_cell)
            assert m3, f"seg {num}: cannot parse source {source_cell!r}"
            code = m3.group(1)
            src_rel = f"receipts/{SWOLE_RECEIPTS[code]}"
            window = parse_window(source_cell)
            if "full" in source_cell:
                window = None  # whole file (F2 is a 10 s file)

        src_path = os.path.join(root, src_rel)
        if not os.path.exists(src_path):
            raise FileNotFoundError(f"seg {num}: missing source file {src_path}")
        src_info = probe(src_path)
        src_dur = src_info["duration"]
        if window is None:
            w0, w1 = 0.0, min(src_dur, dur)
            if num != 28 and src_dur < dur - 0.05:
                warnings.append(
                    f"seg {num} {segment_name}: source {src_rel} is only "
                    f"{src_dur:.2f}s for a {dur:.2f}s slot"
                )
        else:
            # Receipt files are pre-trimmed to the window in their filename
            # (R1-steamroll-3m37-4m27.mp4 IS the 3:37-4:27 window, 50 s).
            # EDL windows for R1 / full-R2 / R3 are in Aysoka-source time,
            # so rebase them by the file's own start offset; windows already
            # inside the file (R2 82-87 s, all F-windows) are left alone.
            w0, w1 = window
            m_off = re.search(r"(\d+)m(\d+)-(\d+)m(\d+)", src_rel)
            if m_off:
                off = int(m_off.group(1)) * 60 + int(m_off.group(2))
                if w0 >= off and w1 - off <= src_dur + 0.05:
                    w0, w1 = w0 - off, w1 - off
            assert 0 <= w0 < w1 <= src_dur + 0.05, (
                f"seg {num}: window {w0}-{w1} outside {src_rel} ({src_dur:.2f}s)")
        trim_start, trim_end = w0, src_dur - w1
        visible = w1 - w0
        # Seg 28 is video (10 s) + last-frame freeze (9.67 s): only the video
        # part is clamped by the source; the freeze covers the rest.
        if num != 28 and dur > visible + 1e-9:
            warnings.append(
                f"seg {num} {segment_name}: slot is {dur:.4f}s but source "
                f"{src_rel} only yields {visible:.4f}s — clip clamped, "
                f"timeline stays gapless, master times drift by "
                f"{dur - visible:.3f}s from here"
            )
            dur = visible
        end = start + dur

        # --- clip name: what it is + VO line so Anthony can spot it ---
        label = f"{num:02d} · {segment_name} — {os.path.basename(src_rel)}"
        key = seg_vo.get(num)
        if key:
            section = {"co": "Cold open", "ch1": "Ch 1", "ch2": "Ch 2",
                       "ch3a": "Ch 3a", "ch3b": "Ch 3b", "ch4a": "Ch 4a",
                       "ch4b": "Ch 4b", "ch5": "Ch 5", "ch6": "Ch 6",
                       "ch7": "Ch 7"}[key]
            label += f' · VO {section}: "{vo_text[key]}"'
        elif "RECEIPT" in segment_name.upper():
            label += " · Receipt (own audio, music muted)"
        media_id = media.add("swole", src_path, uid("swole", "media", src_rel), src_rel)

        # End card (seg 28): 10 s video + 9.67 s last-frame freeze (EDL §1).
        if num == 28:
            video_elements.append(video_element(
                project="swole", index=num, media_id=media_id, name=label,
                start=start, duration=10.0, trim_start=0.0, trim_end=src_dur - 10.0,
                source_duration=src_dur,
            ))
            freeze_png = os.path.join(out_dir, "media", "swole-endcard-freeze.png")
            os.makedirs(os.path.dirname(freeze_png), exist_ok=True)
            if not os.path.exists(freeze_png):
                r = subprocess.run(
                    ["ffmpeg", "-y", "-v", "error", "-sseof", "-0.1",
                     "-i", src_path, "-frames:v", "1", freeze_png],
                    capture_output=True, text=True,
                )
                if r.returncode != 0:
                    raise RuntimeError(f"freeze-frame extract failed: {r.stderr}")
            freeze_id = media.add(
                "swole", freeze_png, uid("swole", "media", "endcard-freeze.png"),
                "tools/kit-projects/media/swole-endcard-freeze.png (generated)",
            )
            video_elements.append(image_element(
                project="swole", index=100 + num, media_id=freeze_id,
                name="28b · End-card freeze — last frame held 9.67 s",
                start=start + 10.0, duration=end - (start + 10.0),
            ))
            cursor = end
            continue

        video_elements.append(video_element(
            project="swole", index=num, media_id=media_id, name=label,
            start=start, duration=dur, trim_start=trim_start,
            trim_end=trim_end, source_duration=src_dur,
        ))
        cursor = end

    total = max(e["startTime"] + e["duration"] for e in video_elements) / TICKS_PER_SECOND
    # Frame plan says 418.0667 s; the clamped total is a hair shorter because
    # two source files end a few frames before their slots (see warnings).
    assert abs(total - 418.07) < 0.1, f"swole total {total}"

    # --- audio: VO sections + music bed ---
    vo_elements: list[dict] = []
    for i, (key, sec) in enumerate(vo_sections.items(), start=1):
        wav = os.path.join(root, "narration", "voice-v12-full", "wav",
                           SWOLE_VO_FILES[key])
        if not os.path.exists(wav):
            raise FileNotFoundError(f"missing VO file {wav}")
        wav_dur = probe(wav)["duration"]
        vo_start = sec["start"] + (1.0 if key == "ch7" else 0.0)
        vo_dur = sec["dur"]
        if key == "ch5":
            # Only the PARTIAL (25.21 s) exists; the ~33.70 s block is short
            # the refused ch5b rage line. Place what exists, flag it.
            vo_dur = min(vo_dur, wav_dur)
            warnings.append(
                "VO ch5 is PARTIAL (25.21 s of ~33.70 s): the ch5b rage line "
                "was refused by the voice pipeline and never generated "
                "(see narration/voice-v12-full/VO_MANIFEST_V12.md). "
                "The ch5 VO element covers only what exists; ~8.5 s of the "
                "ch5 block has no VO."
            )
        media_id = media.add(
            "swole", wav, uid("swole", "media", f"vo-{key}.wav"),
            f"narration/voice-v12-full/wav/{SWOLE_VO_FILES[key]}",
        )
        vo_elements.append(audio_element(
            project="swole", track="vo", index=i, media_id=media_id,
            name=f'VO {key.upper()} — "{vo_text[key]}"',
            start=vo_start, duration=vo_dur, trim_start=0.0,
            trim_end=wav_dur - vo_dur, source_duration=wav_dur,
        ))

    music_path = os.path.join(root, "narration", "music-bed-11min.wav")
    music_dur = probe(music_path)["duration"]
    music_id = media.add(
        "swole", music_path, uid("swole", "media", "music-bed-11min.wav"),
        "narration/music-bed-11min.wav",
    )
    music_el = audio_element(
        project="swole", track="music", index=1, media_id=music_id,
        name="Music bed — 11 min bed under VO (muted under receipts in mix)",
        start=0.0, duration=total, trim_start=0.0,
        trim_end=music_dur - total, source_duration=music_dur,
    )

    audio_tracks = [
        {"id": uid("swole", "track", "vo"), "name": "VO", "type": "audio",
         "elements": vo_elements, "muted": False},
        {"id": uid("swole", "track", "music"), "name": "Music", "type": "audio",
         "elements": [music_el], "muted": False},
    ]
    project = build_project(
        slug="swole", name="Swole Potato — V12 master (Kit EDL import)",
        total_sec=total, video_elements=video_elements, audio_tracks=audio_tracks,
    )
    return {
        "format": "opencut-kit-project/1",
        "projectName": project["metadata"]["name"],
        "source": {
            "workdir": root,
            "edl": "assembly/EDL_V12.md",
            "vo": "narration/voice-v12-full/wav/ + narration/vo-src/*.txt",
            "note": "Video clips point at EDL source files with EDL windows "
                    "as trims; rendered V12 segment clips do not exist yet.",
        },
        "warnings": warnings,
        "project": project,
        "media": [media.entries[k] for k in sorted(media.entries)],
    }, warnings


# ---------------------------------------------------------------- Cuffem

def _parse_py_tuples(text: str, name: str) -> list[tuple]:
    """Parse `NAME = [ ("a", "b", 1.0, ...), ... ]` from build_master.py."""
    m = re.search(rf"^{name}\s*=\s*\[(.*?)\n\]", text, re.M | re.S)
    if not m:
        raise ValueError(f"{name} not found in build_master.py")
    rows = []
    for tup in re.finditer(r"\(([^)]*)\)", m.group(1)):
        vals = []
        for tok in tup.group(1).split(","):
            tok = tok.strip()
            if not tok:
                continue
            if tok.startswith(("f\"", "f'", '"', "'")):
                vals.append(tok)
            else:
                try:
                    vals.append(float(tok))
                except ValueError:
                    vals.append(tok)
        rows.append(tuple(vals))
    return rows


def build_cuffem(root: str, out_dir: str) -> tuple[dict, list[str]]:
    warnings: list[str] = []
    asm = os.path.join(root, "assembly")
    with open(os.path.join(asm, "edl.json")) as f:
        edl = json.load(f)
    with open(os.path.join(asm, "measured_boundaries.json")) as f:
        measured = json.load(f)
    with open(os.path.join(asm, "vo_sentences.json")) as f:
        vo_sentences = json.load(f)
    with open(os.path.join(asm, "build_master.py")) as f:
        build_py = f.read()

    segments = edl["segments"]
    ends = measured["ends"]
    assert len(segments) == len(ends) == 68, (
        f"cuffem: {len(segments)} edl segs vs {len(ends)} boundaries")
    starts = [0.0] + ends[:-1]
    total = ends[-1]
    assert abs(sum(s["dur_target"] for s in segments) - 904.76) < 0.01

    # VO slices: (name, src wav, src_start, src_end, seg_1based, offset)
    vo_slices = []
    for row in _parse_py_tuples(build_py, "VO_SLICES"):
        name = row[0].strip('"\'')
        src_start, src_end, seg, off = float(row[2]), float(row[3]), int(row[4]), float(row[5])
        vo_slices.append((name, src_start, src_end, seg, off))
    assert len(vo_slices) == 35, f"expected 35 VO slices, got {len(vo_slices)}"

    # Receipt audio: (name, src, dur, seg_1based, gain)
    receipt_audio = []
    for row in _parse_py_tuples(build_py, "RECEIPT_AUDIO"):
        name = row[0].strip('"\'')
        receipt_audio.append((name, float(row[2]), int(row[3])))
    assert len(receipt_audio) == 16, f"expected 16 receipt rows, got {len(receipt_audio)}"

    # Sentence -> master time, for clip names.
    sent_master: list[tuple[float, float, str]] = []  # (start, end, text)
    vo_key_for_slice = {}
    for name, s, e, seg, off in vo_slices:
        master_start = starts[seg - 1] + off
        key = "vo-" + name.split("_")[1]  # vo_co_a -> vo-co
        vo_key_for_slice[name] = key
        for sent in vo_sentences.get(key, []):
            if sent["start"] is None or sent["end"] is None:
                continue
            if s - 0.01 <= sent["start"] < e + 0.01:
                sent_master.append((
                    master_start + max(0.0, sent["start"] - s),
                    master_start + max(0.0, sent["end"] - s),
                    sent["sent"],
                ))
    sent_master.sort()

    def sentence_in(start: float, end: float) -> str | None:
        for s0, _e0, text in sent_master:
            if start - 0.01 <= s0 < end - 0.01:
                return text
        return None

    media = MediaRegistry()
    video_elements: list[dict] = []
    for i, seg in enumerate(segments):
        start, end = starts[i], ends[i]
        dur = end - start
        seg_file = f"seg_{seg['name']}.mp4"
        src_rel = f"assembly/segments/{seg_file}"
        src_path = os.path.join(root, src_rel)
        if not os.path.exists(src_path):
            raise FileNotFoundError(f"missing segment file {src_path}")
        src_info = probe(src_path)
        if abs(src_info["duration"] - dur) > 0.15:
            warnings.append(
                f"seg {seg['name']}: file is {src_info['duration']:.2f}s but "
                f"measured slot is {dur:.2f}s"
            )
        sent = sentence_in(start, end)
        label = f"{i+1:02d} · {seg['name']} [{seg['kind']}]"
        if sent:
            label += f' — "{first_sentence(sent, 56)}"'
        elif seg["kind"] == "receipt":
            label += " · Receipt (own audio)"
        media_id = media.add(
            "cuffem", src_path, uid("cuffem", "media", src_rel), src_rel)
        video_elements.append(video_element(
            project="cuffem", index=i + 1, media_id=media_id, name=label,
            start=start, duration=dur, trim_start=0.0,
            trim_end=max(0.0, src_info["duration"] - dur),
            source_duration=src_info["duration"],
        ))

    vo_elements: list[dict] = []
    for i, (name, s, e, seg, off) in enumerate(vo_slices, start=1):
        wav_rel = f"assembly/placed/{name}.wav"
        wav_path = os.path.join(root, wav_rel)
        if not os.path.exists(wav_path):
            raise FileNotFoundError(f"missing VO slice {wav_path}")
        wav_dur = probe(wav_path)["duration"]
        slice_dur = e - s
        key = vo_key_for_slice[name]
        sent = sentence_in(starts[seg - 1] + off, starts[seg - 1] + off + slice_dur)
        label = f"VO {name}"
        if sent:
            label += f' — "{first_sentence(sent, 56)}"'
        media_id = media.add(
            "cuffem", wav_path, uid("cuffem", "media", wav_rel), wav_rel)
        vo_elements.append(audio_element(
            project="cuffem", track="vo", index=i, media_id=media_id, name=label,
            start=starts[seg - 1] + off, duration=slice_dur, trim_start=0.0,
            trim_end=max(0.0, wav_dur - slice_dur), source_duration=wav_dur,
        ))

    receipt_elements: list[dict] = []
    for i, (name, dur, seg) in enumerate(receipt_audio, start=1):
        wav_rel = f"assembly/placed/r_{name}.wav"
        wav_path = os.path.join(root, wav_rel)
        if not os.path.exists(wav_path):
            raise FileNotFoundError(f"missing receipt audio {wav_path}")
        wav_dur = probe(wav_path)["duration"]
        media_id = media.add(
            "cuffem", wav_path, uid("cuffem", "media", wav_rel), wav_rel)
        receipt_elements.append(audio_element(
            project="cuffem", track="receipts", index=i, media_id=media_id,
            name=f"Receipt audio — {name} ({dur:.2f}s, own audio)",
            start=starts[seg - 1], duration=dur, trim_start=0.0,
            trim_end=max(0.0, wav_dur - dur), source_duration=wav_dur,
        ))

    music_rel = "assembly/placed/music.wav"
    music_path = os.path.join(root, music_rel)
    music_dur = probe(music_path)["duration"]
    music_id = media.add(
        "cuffem", music_path, uid("cuffem", "media", music_rel), music_rel)
    music_el = audio_element(
        project="cuffem", track="music", index=1, media_id=music_id,
        name="Music bed — full master length (muted under receipts in mix)",
        start=0.0, duration=total, trim_start=0.0,
        trim_end=max(0.0, music_dur - total), source_duration=music_dur,
    )

    audio_tracks = [
        {"id": uid("cuffem", "track", "vo"), "name": "VO", "type": "audio",
         "elements": vo_elements, "muted": False},
        {"id": uid("cuffem", "track", "receipts"), "name": "Receipts",
         "type": "audio", "elements": receipt_elements, "muted": False},
        {"id": uid("cuffem", "track", "music"), "name": "Music", "type": "audio",
         "elements": [music_el], "muted": False},
    ]
    project = build_project(
        slug="cuffem", name="Cuffem — master (Kit EDL import)",
        total_sec=total, video_elements=video_elements,
        audio_tracks=audio_tracks,
    )
    return {
        "format": "opencut-kit-project/1",
        "projectName": project["metadata"]["name"],
        "source": {
            "workdir": root,
            "edl": "assembly/edl.json + assembly/measured_boundaries.json",
            "vo": "assembly/build_master.py VO_SLICES + assembly/placed/*.wav "
                  "+ assembly/vo_sentences.json",
            "note": "Video clips are the 68 rendered segment files; VO and "
                    "receipt audio are the pre-cut placed WAVs at their "
                    "build_master.py offsets.",
        },
        "warnings": warnings,
        "project": project,
        "media": [media.entries[k] for k in sorted(media.entries)],
    }, warnings


# ---------------------------------------------------------------- main

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("which", choices=["swole", "cuffem", "all"])
    ap.add_argument("--out-dir", default=os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "kit-projects"))
    ap.add_argument("--swole-root", default=SWOLE_ROOT_DEFAULT)
    ap.add_argument("--cuffem-root", default=CUFFEM_ROOT_DEFAULT)
    args = ap.parse_args(argv)

    os.makedirs(args.out_dir, exist_ok=True)
    jobs = []
    if args.which in ("swole", "all"):
        jobs.append(("swole", build_swole, args.swole_root, "swole-v12.kit.json"))
    if args.which in ("cuffem", "all"):
        jobs.append(("cuffem", build_cuffem, args.cuffem_root, "cuffem.kit.json"))

    for slug, builder, root, filename in jobs:
        data, warnings = builder(root, args.out_dir)
        out_path = os.path.join(args.out_dir, filename)
        with open(out_path, "w") as f:
            json.dump(data, f, indent=1)
        n_video = len(data["project"]["scenes"][0]["tracks"]["main"]["elements"])
        n_audio = sum(len(t["elements"])
                      for t in data["project"]["scenes"][0]["tracks"]["audio"])
        print(f"{slug}: wrote {out_path}")
        print(f"  video clips: {n_video}, audio elements: {n_audio}, "
              f"media files: {len(data['media'])}")
        print(f"  master: "
              f"{data['project']['metadata']['duration'] / TICKS_PER_SECOND:.2f}s")
        for w in warnings:
            print(f"  WARNING: {w}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
