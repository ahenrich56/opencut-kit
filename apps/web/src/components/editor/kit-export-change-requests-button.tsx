"use client";

import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { useEditor } from "@/editor/use-editor";
import { exportChangeRequests } from "@/kit/change-requests";

/**
 * "Export change requests" (fork feature).
 *
 * Downloads one JSON file with every clip note in the active project —
 * the file Anthony hands to Kit. No live sync; the file is the loop (v1).
 * Sits in the editor header next to Export.
 */
export function KitExportChangeRequestsButton() {
	const activeProject = useEditor((e) => e.project.getActiveOrNull());

	const handleExport = () => {
		if (!activeProject) return;
		try {
			const { count, filename } = exportChangeRequests({
				project: activeProject,
			});
			if (count === 0) {
				toast.info("No change requests yet", {
					description:
						"Select a clip and write what should change — noted clips land in this file.",
				});
				return;
			}
			toast.success(`Exported ${count} change request${count === 1 ? "" : "s"}`, {
				description: filename,
			});
		} catch (error) {
			toast.error("Failed to export change requests", {
				description:
					error instanceof Error ? error.message : "Please try again",
			});
		}
	};

	return (
		<Button
			variant="outline"
			size="sm"
			disabled={!activeProject}
			onClick={handleExport}
			title="Download a JSON file with every clip note in this project, to hand to Kit"
		>
			Change requests
		</Button>
	);
}
