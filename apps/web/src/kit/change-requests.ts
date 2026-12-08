/**
 * Kit change requests (fork feature).
 *
 * Anthony taps a clip, writes what should change ("What should change?"),
 * and the note is stored on the clip itself (`kitNote` on the timeline
 * element — see `apps/web/src/timeline/types.ts`). This module collects
 * every noted clip in a project into the JSON file Anthony hands to Kit.
 * There is no live sync: the export is a real file, v1 by design.
 *
 * Deliberately free of the wasm time helpers so this module stays
 * importable (and unit-testable) outside the browser bundle: seconds are
 * ticks / TICKS_PER_SECOND, exactly what `mediaTimeToSeconds` does
 * (rust/crates/time/src/media_time.rs: TICKS_PER_SECOND = 120_000).
 */
import { downloadBuffer } from "@/export";
import type { TProject } from "@/project/types";
import type { TimelineElement } from "@/timeline/types";

const TICKS_PER_SECOND = 120_000;

export interface KitChangeRequest {
	/** Element id — stable across save/load; Kit uses it to find the clip. */
	clipId: string;
	/** Human-readable clip label (the converter names clips after their content). */
	clipName: string;
	/** Scene the clip lives in. */
	sceneName: string;
	/** Track the clip lives in ("Main", "VO", ...). */
	trackName: string;
	/** Clip type: video / audio / image / ... */
	clipType: TimelineElement["type"];
	/** Clip start on the master timeline, seconds. */
	startTimeSec: number;
	/** Clip duration, seconds. */
	durationSec: number;
	/** Anthony's note, verbatim. */
	note: string;
	/** ISO timestamp of the note's last edit. */
	updatedAt: string;
}

export interface KitChangeRequestsFile {
	format: "opencut-kit-change-requests/1";
	projectName: string;
	projectId: string;
	exportedAt: string;
	requests: KitChangeRequest[];
}

/** Walk every scene/track/element; return one entry per clip with a note. */
export function collectChangeRequests({
	project,
}: {
	project: TProject;
}): KitChangeRequest[] {
	const requests: KitChangeRequest[] = [];

	for (const scene of project.scenes) {
		const tracks = [
			scene.tracks.main,
			...scene.tracks.overlay,
			...scene.tracks.audio,
		];
		for (const track of tracks) {
			for (const element of track.elements) {
				const note = element.kitNote?.text.trim();
				if (!note) continue;
				requests.push({
					clipId: element.id,
					clipName: element.name,
					sceneName: scene.name,
					trackName: track.name,
					clipType: element.type,
					startTimeSec:
						Math.round((element.startTime / TICKS_PER_SECOND) * 100) /
						100,
					durationSec:
						Math.round((element.duration / TICKS_PER_SECOND) * 100) /
						100,
					note,
					updatedAt: element.kitNote?.updatedAt ?? "",
				});
			}
		}
	}

	// Timeline order: earliest clip first, then by track.
	return requests.sort((a, b) => a.startTimeSec - b.startTimeSec);
}

export function buildChangeRequestsFile({
	project,
}: {
	project: TProject;
}): KitChangeRequestsFile {
	return {
		format: "opencut-kit-change-requests/1",
		projectName: project.metadata.name,
		projectId: project.metadata.id,
		exportedAt: new Date().toISOString(),
		requests: collectChangeRequests({ project }),
	};
}

/** Download the change-requests JSON. Returns how many requests it holds. */
export function exportChangeRequests({
	project,
}: {
	project: TProject;
}): { count: number; filename: string } {
	const file = buildChangeRequestsFile({ project });
	const json = JSON.stringify(file, null, 2);
	const slug = project.metadata.name
		.toLowerCase()
		.replace(/[^a-z0-9]+/g, "-")
		.replace(/^-+|-+$/g, "")
		.slice(0, 40);
	const filename = `${slug || "project"}-change-requests.json`;
	downloadBuffer({
		buffer: new TextEncoder().encode(json).buffer as ArrayBuffer,
		filename,
		mimeType: "application/json",
	});
	return { count: file.requests.length, filename };
}
