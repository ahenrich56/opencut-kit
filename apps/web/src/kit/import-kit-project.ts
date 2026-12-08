/**
 * "Load Kit project" import (fork feature).
 *
 * Takes a `.kit.json` file produced by `tools/kit-edl-to-opencut.py` plus
 * the media files it lists, and creates a real project in the existing
 * storage: project JSON into IndexedDB via `storageService.saveProject`,
 * media files into OPFS via `storageService.saveMediaAsset`. No fake
 * import — if a file is missing, the project still opens but that clip
 * has no media, and the report says exactly which files are missing.
 *
 * Media files are matched to manifest entries by exact file name
 * (`File.name`), because the converter guarantees unique file names in
 * the manifest. The project id from the converter is deterministic, so
 * re-importing the same `.kit.json` would overwrite the project —
 * including any change-request notes added in the app — so when a project
 * with that id already exists we import as a copy with a fresh id and say
 * so in the report.
 */
import { storageService } from "@/services/storage/service";
import type { SerializedProject } from "@/services/storage/types";
import type { TProject } from "@/project/types";
import type { MediaAsset } from "@/media/types";
import { generateUUID } from "@/utils/id";

import {
	KIT_PROJECT_FORMAT,
	parseKitProjectFile,
	type KitMediaManifestEntry,
	type KitProjectFile,
} from "@/kit/kit-project-file";

export { KIT_PROJECT_FORMAT, parseKitProjectFile };
export type { KitMediaManifestEntry, KitProjectFile };

export interface KitImportReport {
	projectId: string;
	projectName: string;
	/** Manifest file names that were matched and stored. */
	importedMedia: string[];
	/** Manifest entries with no picked file (clip will have no media). */
	missingMedia: Array<{ fileName: string; sourcePath: string }>;
	/** Per-file storage failures (file was picked but could not be saved). */
	failedMedia: Array<{ fileName: string; reason: string }>;
	/** Warnings carried over from the converter file. */
	warnings: string[];
	/** True when the project id already existed and we imported as a copy. */
	importedAsCopy: boolean;
}

function toRuntimeProject({
	serialized,
}: {
	serialized: SerializedProject;
}): TProject {
	return {
		metadata: {
			id: serialized.metadata.id,
			name: serialized.metadata.name,
			thumbnail: serialized.metadata.thumbnail,
			// The converter emits integer ticks; reject anything else rather
			// than silently rounding a malformed file.
			duration: Number.isInteger(serialized.metadata.duration)
				? serialized.metadata.duration
				: (() => {
						throw new Error("Kit project metadata.duration is not an integer tick count.");
					})(),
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

export async function importKitProject({
	kitFile,
	mediaFiles,
}: {
	kitFile: File;
	mediaFiles: File[];
}): Promise<KitImportReport> {
	const kit = parseKitProjectFile({ text: await kitFile.text() });
	const project = toRuntimeProject({ serialized: kit.project });

	const existing = await storageService.loadProject({ id: project.metadata.id });
	let importedAsCopy = false;
	if (existing) {
		project.metadata.id = generateUUID();
		importedAsCopy = true;
	}

	const byName = new Map<string, File>();
	for (const file of mediaFiles) {
		if (!byName.has(file.name)) byName.set(file.name, file);
	}

	const importedMedia: string[] = [];
	const missingMedia: KitImportReport["missingMedia"] = [];
	const failedMedia: KitImportReport["failedMedia"] = [];
	const matchedAssets: MediaAsset[] = [];

	for (const entry of kit.media) {
		const file = byName.get(entry.fileName);
		if (!file) {
			missingMedia.push({
				fileName: entry.fileName,
				sourcePath: entry.sourcePath,
			});
			continue;
		}
		matchedAssets.push({
			id: entry.mediaId,
			name: file.name,
			type: entry.type,
			file,
			width: entry.width,
			height: entry.height,
			duration: entry.durationSec,
		});
	}

	await storageService.saveProject({ project });

	for (const asset of matchedAssets) {
		try {
			await storageService.saveMediaAsset({
				projectId: project.metadata.id,
				mediaAsset: asset,
			});
			importedMedia.push(asset.name);
		} catch (error) {
			failedMedia.push({
				fileName: asset.name,
				reason: error instanceof Error ? error.message : "unknown error",
			});
		}
	}

	return {
		projectId: project.metadata.id,
		projectName: project.metadata.name,
		importedMedia,
		missingMedia,
		failedMedia,
		warnings: kit.warnings ?? [],
		importedAsCopy,
	};
}
