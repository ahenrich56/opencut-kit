"use client";

import { useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { useEditor } from "@/editor/use-editor";
import type { TimelineElement } from "@/timeline/types";

/**
 * Change-request note for one clip (fork feature).
 *
 * Renders in the Properties panel under the selected clip's settings.
 * Saving patches `kitNote` onto the element through the normal command
 * path, so it is undoable and autosaved with the project like any other
 * edit. "Export change requests" (editor header) collects every note
 * into the JSON file Anthony hands to Kit.
 */
export function KitNoteSection({
	element,
	trackId,
}: {
	element: TimelineElement;
	trackId: string;
}) {
	const editor = useEditor();
	const savedText = element.kitNote?.text ?? "";
	// Initialised from the selected clip's saved note. PropertiesPanel
	// remounts this section per clip (key={element.id}), so switching clips
	// resets the draft without an effect.
	const [text, setText] = useState(savedText);
	const [isSaving, setIsSaving] = useState(false);

	const isDirty = text !== savedText;
	const isEmpty = text.trim() === "";

	const handleSave = () => {
		if (!isDirty || isEmpty) return;
		setIsSaving(true);
		try {
			const now = new Date().toISOString();
			editor.timeline.updateElements({
				updates: [
					{
						trackId,
						elementId: element.id,
						patch: {
							kitNote: {
								text: text.trim(),
								createdAt: element.kitNote?.createdAt ?? now,
								updatedAt: now,
							},
						},
					},
				],
			});
		} catch (error) {
			toast.error("Failed to save note", {
				description:
					error instanceof Error ? error.message : "Please try again",
			});
		} finally {
			setIsSaving(false);
		}
	};

	const handleClear = () => {
		if (!element.kitNote) return;
		editor.timeline.updateElements({
			updates: [
				{
					trackId,
					elementId: element.id,
					patch: { kitNote: undefined },
				},
			],
		});
		setText("");
	};

	return (
		<div className="flex flex-col gap-2 border-t p-3">
			<div className="flex items-center justify-between">
				<Label htmlFor="kit-note">What should change?</Label>
				{element.kitNote && (
					<span className="text-muted-foreground text-xs">
						Noted {new Date(element.kitNote.updatedAt).toLocaleString()}
					</span>
				)}
			</div>
			<Textarea
				id="kit-note"
				value={text}
				onChange={(event) => setText(event.target.value)}
				placeholder="e.g. Swap this receipt for the tighter cut — the reaction drags here."
				rows={3}
			/>
			<div className="flex items-center gap-2">
				<Button
					size="sm"
					disabled={!isDirty || isEmpty || isSaving}
					onClick={handleSave}
				>
					Save note
				</Button>
				{element.kitNote && (
					<Button size="sm" variant="ghost" onClick={handleClear}>
						Clear note
					</Button>
				)}
				{element.kitNote && !isDirty && (
					<span className="text-muted-foreground text-xs">
						This clip is flagged — it will be in the change-request export.
					</span>
				)}
			</div>
		</div>
	);
}
