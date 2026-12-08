#!/usr/bin/env python3
"""Validate a `.kit.json` file against the OpenCut SerializedProject schema.

Checks (structural only — no browser needed):
  * wrapper format == "opencut-kit-project/1", project.version == 31
  * metadata / scene / settings / track shapes and required fields
  * every time value is an integer tick count (MediaTime, 120_000 tps)
  * main-track clips are contiguous, non-overlapping, in startTime order,
    and sum to metadata.duration
  * every element's mediaId resolves to exactly one manifest entry, and
    every manifest entry is referenced by >= 1 element
  * trim windows fit inside sourceDuration; audio elements sit inside the
    master duration; clip names are non-empty
  * no duplicate element / track / media ids

Usage:
    python3 tools/validate-kit-project.py tools/kit-projects/swole-v12.kit.json
    python3 tools/validate-kit-project.py tools/kit-projects/*.kit.json
Exit code 0 = valid, 1 = problems found (all listed).
"""

from __future__ import annotations

import json
import sys

TPS = 120_000


def fail(problems: list[str], msg: str) -> None:
    problems.append(msg)


def is_int(x) -> bool:
    return isinstance(x, int) and not isinstance(x, bool)


def check_project(data: dict, problems: list[str]) -> None:
    if data.get("format") != "opencut-kit-project/1":
        fail(problems, f"format is {data.get('format')!r}, expected 'opencut-kit-project/1'")
    p = data.get("project")
    if not isinstance(p, dict):
        fail(problems, "missing project object")
        return
    if p.get("version") != 31:
        fail(problems, f"project.version is {p.get('version')!r}, expected 31")

    md = p.get("metadata", {})
    for key in ("id", "name", "duration", "createdAt", "updatedAt"):
        if key not in md:
            fail(problems, f"metadata missing {key}")
    if not is_int(md.get("duration")):
        fail(problems, "metadata.duration is not an integer tick count")
    if not md.get("name"):
        fail(problems, "metadata.name is empty")

    settings = p.get("settings", {})
    fps = settings.get("fps", {})
    if fps.get("numerator") != 30 or fps.get("denominator") != 1:
        fail(problems, f"settings.fps is {fps!r}, expected 30/1")
    cs = settings.get("canvasSize", {})
    if cs.get("width") != 1920 or cs.get("height") != 1080:
        fail(problems, f"settings.canvasSize is {cs!r}, expected 1920x1080")

    scenes = p.get("scenes")
    if not isinstance(scenes, list) or len(scenes) != 1:
        fail(problems, f"expected exactly 1 scene, got {len(scenes) if isinstance(scenes, list) else scenes!r}")
        return
    scene = scenes[0]
    if p.get("currentSceneId") != scene.get("id"):
        fail(problems, "currentSceneId does not match the scene id")
    if not scene.get("isMain"):
        fail(problems, "scene isMain is not true")

    media = {m["mediaId"]: m for m in data.get("media", [])}
    if len(media) != len(data.get("media", [])):
        fail(problems, "duplicate mediaId in manifest")
    referenced: set[str] = set()
    seen_element_ids: set[str] = set()
    seen_track_ids: set[str] = set()

    tracks = scene.get("tracks", {})
    main = tracks.get("main", {})
    if main.get("type") != "video":
        fail(problems, "main track is not type video")
    elements = main.get("elements", [])
    cursor = 0
    for i, el in enumerate(elements):
        check_element(el, "main", i, media, referenced, seen_element_ids, problems)
        if el.get("startTime") != cursor:
            fail(problems, f"main clip {i} ({el.get('name','?')[:40]}): "
                           f"startTime {el.get('startTime')} != expected {cursor} "
                           f"(gap/overlap)")
        cursor = el.get("startTime", 0) + el.get("duration", 0)
    if cursor != md.get("duration"):
        fail(problems, f"main track ends at {cursor} ticks "
                       f"({cursor / TPS:.2f}s) but metadata.duration is "
                       f"{md.get('duration')} ({md.get('duration', 0) / TPS:.2f}s)")

    for track in tracks.get("audio", []):
        if track.get("id") in seen_track_ids:
            fail(problems, f"duplicate track id {track.get('id')}")
        seen_track_ids.add(track.get("id"))
        if track.get("type") != "audio":
            fail(problems, f"audio track {track.get('name')} has type {track.get('type')!r}")
        for i, el in enumerate(track.get("elements", [])):
            check_element(el, track.get("name", "?"), i, media, referenced,
                          seen_element_ids, problems)
            if el.get("startTime", 0) + el.get("duration", 0) > md.get("duration", 0):
                fail(problems, f"audio {track.get('name')} element {i} "
                               f"({el.get('name','?')[:40]}) runs past master end")
    for track in tracks.get("overlay", []):
        for i, el in enumerate(track.get("elements", [])):
            check_element(el, track.get("name", "?"), i, media, referenced,
                          seen_element_ids, problems)

    unreferenced = set(media) - referenced
    if unreferenced:
        fail(problems, f"manifest entries never referenced: {sorted(unreferenced)}")
    for mid, m in media.items():
        if not m.get("fileName") or not m.get("type") or not m.get("sourcePath"):
            fail(problems, f"manifest entry {mid} missing fileName/type/sourcePath")


def check_element(el: dict, track: str, i: int, media: dict, referenced: set,
                  seen_ids: set, problems: list[str]) -> None:
    label = f"{track} element {i} ({str(el.get('name', '?'))[:50]})"
    if el.get("id") in seen_ids:
        fail(problems, f"{label}: duplicate element id {el.get('id')}")
    seen_ids.add(el.get("id"))
    for key in ("id", "name", "duration", "startTime", "trimStart", "trimEnd", "params"):
        if key not in el:
            fail(problems, f"{label}: missing {key}")
    for key in ("duration", "startTime", "trimStart", "trimEnd"):
        if key in el and not is_int(el[key]):
            fail(problems, f"{label}: {key}={el[key]!r} is not an integer tick count")
        elif key in el and el[key] < 0:
            fail(problems, f"{label}: {key} is negative")
    if not el.get("name"):
        fail(problems, f"{label}: empty name")
    if el.get("duration", 0) <= 0:
        fail(problems, f"{label}: non-positive duration")
    mid = el.get("mediaId")
    if mid is None:
        fail(problems, f"{label}: no mediaId")
        return
    if mid not in media:
        fail(problems, f"{label}: mediaId {mid} not in manifest")
        return
    referenced.add(mid)
    src_dur = el.get("sourceDuration")
    if src_dur is not None:
        if not is_int(src_dur):
            fail(problems, f"{label}: sourceDuration not an integer")
        elif el.get("trimStart", 0) + el.get("trimEnd", 0) > src_dur:
            fail(problems, f"{label}: trimStart+trimEnd "
                           f"({el.get('trimStart')}+{el.get('trimEnd')}) exceeds "
                           f"sourceDuration {src_dur}")
        visible = src_dur - el.get("trimStart", 0) - el.get("trimEnd", 0)
        if visible < el.get("duration", 0):
            fail(problems, f"{label}: duration {el.get('duration')} ticks "
                           f"exceeds visible source span {visible} ticks "
                           f"(source {src_dur / TPS:.2f}s, trims "
                           f"{el.get('trimStart')}/{el.get('trimEnd')}) — "
                           f"playback past source end is unrepresentable")
    if el.get("type") == "audio" and el.get("sourceType") != "upload":
        fail(problems, f"{label}: audio sourceType is {el.get('sourceType')!r}")
    if el.get("type") == "video" and "isSourceAudioEnabled" not in el:
        fail(problems, f"{label}: video missing isSourceAudioEnabled")


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    overall = 0
    for path in argv:
        problems: list[str] = []
        with open(path) as f:
            data = json.load(f)
        check_project(data, problems)
        n_video = len(data["project"]["scenes"][0]["tracks"]["main"]["elements"])
        n_audio = sum(len(t["elements"])
                      for t in data["project"]["scenes"][0]["tracks"]["audio"])
        if problems:
            overall = 1
            print(f"FAIL {path} ({n_video} video, {n_audio} audio, "
                  f"{len(data.get('media', []))} media):")
            for p in problems:
                print(f"  - {p}")
        else:
            print(f"OK   {path} ({n_video} video, {n_audio} audio, "
                  f"{len(data.get('media', []))} media, "
                  f"{data['project']['metadata']['duration'] / TPS:.2f}s)")
    return overall


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
