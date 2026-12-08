/**
 * Round-trip test for the Kit change-request loop (fork feature):
 *   Swole .kit.json -> runtime project -> note added to a clip
 *   -> serialized (the exact shape saveProject writes to IndexedDB)
 *   -> parsed back (the shape loadProject returns)
 *   -> collectChangeRequests -> exported JSON -> read back.
 * Asserts the clip id, label and note survive exactly at every step.
 * Also covers parseKitProjectFile (the .kit.json boundary validation).
 */
import { describe, expect, test } from "bun:test";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import {
	buildChangeRequestsFile,
	collectChangeRequests,
} from "@/kit/change-requests";
import { parseKitProjectFile } from "@/kit/kit-project-file";
import type { SerializedProject } from "@/services/storage/types";
import type { TProject } from "@/project/types";

const KIT_JSON_PATH = join(
	import.meta.dir,
	"../../../../../tools/kit-projects/swole-v12.kit.json",
);

function loadKitFile() {
	return parseKitProjectFile({ text: readFileSync(KIT_JSON_PATH, "utf8") });
}

/** Same transform storageService.loadProject applies to a serialized project. */
function toRuntimeProject(serialized: SerializedProject): TProject {
	return {
		metadata: {
			id: serialized.metadata.id,
			name: serialized.metadata.name,
			thumbnail: serialized.metadata.thumbnail,
			duration: serialized.metadata.duration,
			createdAt: new Date(serialized.metadata.createdAt),
			updatedAt: new Date(serialized.metadata.updatedAt),
		},
		scenes: serialized.scenes.map((scene) => ({
			id: scene.id,
			name: scene.name,
			isMain: scene.isMain,
			tracks: scene.tracks,
			bookmarks: scene.bookmarks ?? [],
			createdAt: new Date(scene.createdAt),
			updatedAt: new Date(scene.updatedAt),
		})),
		currentSceneId: serialized.currentSceneId,
		settings: serialized.settings,
		version: serialized.version,
		timelineViewState: serialized.timelineViewState,
	};
}

/** Same shape storageService.saveProject writes (dates -> ISO strings). */
function serializeProject(project: TProject): unknown {
	return {
		metadata: {
			...project.metadata,
			createdAt: project.metadata.createdAt.toISOString(),
			updatedAt: project.metadata.updatedAt.toISOString(),
		},
		scenes: project.scenes.map((scene) => ({
			...scene,
			createdAt: scene.createdAt.toISOString(),
			updatedAt: scene.updatedAt.toISOString(),
		})),
		currentSceneId: project.currentSceneId,
		settings: project.settings,
		version: project.version,
		timelineViewState: project.timelineViewState,
	};
}

/** IndexedDB stores structured-cloneable JSON: stringify + parse. */
function storageRoundTrip(project: TProject): TProject {
	const serialized = serializeProject(project);
	const restored: SerializedProject = JSON.parse(JSON.stringify(serialized));
	return toRuntimeProject(restored);
}

describe("kit change-request round trip (Swole V12)", () => {
	test("parses the .kit.json and validates its shape", () => {
		const kit = loadKitFile();
		expect(kit.format).toBe("opencut-kit-project/1");
		expect(kit.project.version).toBe(31);
		expect(kit.project.scenes[0].tracks.main.elements.length).toBe(29);
		expect(kit.media.length).toBe(32);
	});

	test("rejects a non-Kit file", () => {
		expect(() =>
			parseKitProjectFile({ text: JSON.stringify({ format: "nope" }) }),
		).toThrow(/Not a Kit project file/);
	});

	test("no notes -> no change requests", () => {
		const kit = loadKitFile();
		const project = storageRoundTrip(toRuntimeProject(kit.project));
		expect(collectChangeRequests({ project })).toEqual([]);
	});

	test("note survives save/load and exports exactly", () => {
		const kit = loadKitFile();
		const project = toRuntimeProject(kit.project);

		// The clip under test: R1 receipt, the longest clip in the master.
		const scene = project.scenes[0];
		const receipt = scene.tracks.main.elements.find((el) =>
			el.name.includes("R1 RECEIPT"),
		);
		expect(receipt).toBeDefined();
		if (!receipt) throw new Error("test setup: R1 clip not found");

		const noteText =
			"Swap this receipt for the tighter cut — the reaction drags here.";
		const noteCreatedAt = "2026-12-08T06:00:00.000Z";

		// What the UI does: patch kitNote onto the element (the same spread
		// applyElementUpdate performs), then the autosave serializes it.
		const patched = {
			...receipt,
			kitNote: {
				text: noteText,
				createdAt: noteCreatedAt,
				updatedAt: noteCreatedAt,
			},
		};
		scene.tracks.main.elements = scene.tracks.main.elements.map((el) =>
			el.id === receipt.id ? patched : el,
		);

		const restored = storageRoundTrip(project);
		const requests = collectChangeRequests({ project: restored });
		expect(requests).toHaveLength(1);
		const [request] = requests;
		expect(request.clipId).toBe(receipt.id);
		expect(request.clipName).toBe(receipt.name);
		expect(request.note).toBe(noteText);
		expect(request.updatedAt).toBe(noteCreatedAt);
		expect(request.startTimeSec).toBeCloseTo(106.32, 1);
		expect(request.durationSec).toBeCloseTo(50, 1);
		expect(request.trackName).toBe("Main");
		expect(request.clipType).toBe("video");

		// The exported file, written out and read back.
		const file = buildChangeRequestsFile({ project: restored });
		const readBack = JSON.parse(JSON.stringify(file));
		expect(readBack.format).toBe("opencut-kit-change-requests/1");
		expect(readBack.projectName).toBe(
			"Swole Potato — V12 master (Kit EDL import)",
		);
		expect(readBack.requests).toHaveLength(1);
		expect(readBack.requests[0].clipId).toBe(receipt.id);
		expect(readBack.requests[0].clipName).toBe(receipt.name);
		expect(readBack.requests[0].note).toBe(noteText);
	});

	test("whitespace-only notes are ignored", () => {
		const kit = loadKitFile();
		const project = toRuntimeProject(kit.project);
		const el = project.scenes[0].tracks.main.elements[0];
		el.kitNote = {
			text: "   ",
			createdAt: "2026-12-08T06:00:00.000Z",
			updatedAt: "2026-12-08T06:00:00.000Z",
		};
		expect(collectChangeRequests({ project })).toEqual([]);
	});
});
