"use client";

import { useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { importKitProject } from "@/kit/import-kit-project";

/**
 * "Load Kit project" (fork feature) — Projects page, next to New project.
 *
 * Two steps, both honest file picks — nothing is faked:
 *   1. Pick the `.kit.json` file from `tools/kit-edl-to-opencut.py`.
 *   2. Pick the media files it lists (multi-select; the dialog tells you
 *      which folders they live in via the manifest's sourcePath).
 * The project is saved to IndexedDB and the media to OPFS through the
 * existing storage service, then the editor opens. Files you do not pick
 * are reported by name — those clips open with no media.
 */
export function LoadKitProjectButton() {
	const router = useRouter();
	const kitInputRef = useRef<HTMLInputElement>(null);
	const mediaInputRef = useRef<HTMLInputElement>(null);
	const [kitFile, setKitFile] = useState<File | null>(null);
	const [isImporting, setIsImporting] = useState(false);

	const handleKitFileChange = (event: React.ChangeEvent<HTMLInputElement>) => {
		const file = event.target.files?.[0] ?? null;
		if (event.target) event.target.value = "";
		if (!file) return;
		setKitFile(file);
		// Step 2: pick the media files listed in the .kit.json.
		mediaInputRef.current?.click();
	};

	const handleMediaFilesChange = async (
		event: React.ChangeEvent<HTMLInputElement>,
	) => {
		const files = Array.from(event.target.files ?? []);
		if (event.target) event.target.value = "";
		if (!kitFile) return;
		if (files.length === 0) {
			toast.info("No media files picked", {
				description:
					"Pick the media files to import the project with media, or re-pick the .kit.json to try again.",
			});
			return;
		}
		setIsImporting(true);
		try {
			const report = await importKitProject({ kitFile, mediaFiles: files });
			const missing = report.missingMedia.length;
			const failed = report.failedMedia.length;
			const description = [
				`${report.importedMedia.length} media file${report.importedMedia.length === 1 ? "" : "s"} stored`,
				missing > 0
					? `${missing} missing: ${report.missingMedia
							.slice(0, 3)
							.map((m) => m.fileName)
							.join(", ")}${missing > 3 ? ` (+${missing - 3} more)` : ""}`
					: null,
				failed > 0 ? `${failed} failed to store` : null,
				report.importedAsCopy
					? "A project with this id already existed, so this was imported as a copy"
					: null,
				report.warnings.length > 0
					? `${report.warnings.length} converter warning${report.warnings.length === 1 ? "" : "s"} — see the .kit.json file`
					: null,
			]
				.filter(Boolean)
				.join(" · ");
			if (missing > 0 || failed > 0) {
				toast.warning(`Loaded "${report.projectName}" with gaps`, {
					description,
				});
			} else {
				toast.success(`Loaded "${report.projectName}"`, { description });
			}
			router.push(`/editor/${report.projectId}`);
		} catch (error) {
			toast.error("Failed to load Kit project", {
				description:
					error instanceof Error ? error.message : "Please try again",
			});
		} finally {
			setIsImporting(false);
			setKitFile(null);
		}
	};

	return (
		<>
			<input
				ref={kitInputRef}
				type="file"
				accept=".json,application/json"
				className="hidden"
				onChange={handleKitFileChange}
			/>
			<input
				ref={mediaInputRef}
				type="file"
				multiple
				accept="video/*,audio/*,image/*"
				className="hidden"
				onChange={handleMediaFilesChange}
			/>
			<Button
				variant="outline"
				size="lg"
				className="flex px-5 md:px-6"
				disabled={isImporting}
				onClick={() => kitInputRef.current?.click()}
				title="Import a Kit project file (.kit.json) built by tools/kit-edl-to-opencut.py, plus its media files"
			>
				<span className="text-sm font-medium hidden md:block">
					{isImporting ? "Loading…" : "Load Kit project"}
				</span>
				<span className="text-sm font-medium block md:hidden">
					{isImporting ? "Loading…" : "Load Kit"}
				</span>
			</Button>
		</>
	);
}
