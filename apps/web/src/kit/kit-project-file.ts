/**
 * The `.kit.json` file format (pure — no storage, no DOM).
 *
 * Produced by `tools/kit-edl-to-opencut.py`, consumed by
 * `kit/import-kit-project.ts`. Kept dependency-free so the format
 * validation is unit-testable under plain Bun (the storage service pulls
 * in the wasm time module, which cannot load outside the browser bundle).
 */
import type { SerializedProject } from "@/services/storage/types";
import type { MediaType } from "@/media/types";

export const KIT_PROJECT_FORMAT = "opencut-kit-project/1";

export interface KitMediaManifestEntry {
	mediaId: string;
	fileName: string;
	type: MediaType;
	sourcePath: string;
	durationSec: number;
	width?: number;
	height?: number;
	sizeBytes?: number;
}

export interface KitProjectFile {
	format: string;
	projectName: string;
	source?: Record<string, unknown>;
	warnings?: string[];
	project: SerializedProject;
	media: KitMediaManifestEntry[];
}

function isRecord(value: unknown): value is Record<string, unknown> {
	return typeof value === "object" && value !== null;
}

export function parseKitProjectFile({
	text,
}: {
	text: string;
}): KitProjectFile {
	let data: unknown;
	try {
		data = JSON.parse(text);
	} catch {
		throw new Error("That file is not valid JSON.");
	}
	if (!isRecord(data) || data.format !== KIT_PROJECT_FORMAT) {
		throw new Error(
			`Not a Kit project file (expected format "${KIT_PROJECT_FORMAT}").`,
		);
	}
	// eslint-disable-next-line @typescript-eslint/no-unsafe-type-assertion
	const project = data.project as SerializedProject | undefined;
	if (
		!isRecord(project) ||
		project.version !== 31 ||
		!isRecord(project.metadata) ||
		!Array.isArray(project.scenes) ||
		project.scenes.length === 0 ||
		!Array.isArray(data.media)
	) {
		throw new Error(
			"Kit project file is malformed (expected a version-31 project with scenes and a media manifest).",
		);
	}
	// JSON boundary: shape validated above; same convention as the codebase's
	// other storage casts (see services/storage/service.ts).
	// eslint-disable-next-line @typescript-eslint/no-unsafe-type-assertion
	return data as unknown as KitProjectFile;
}
