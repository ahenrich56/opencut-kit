import type { Metadata } from "next";
import { BasePage } from "@/app/base-page";
import { SITE_URL } from "@/site/brand";

const RELEASE = "kit-media-v1";
const DOWNLOAD_BASE = `https://github.com/ahenrich56/opencut-kit/releases/download/${RELEASE}`;

const VIDEOS = [
	{
		title: "Swole Potato — Stream Beef documentary",
		runtime: "6:58",
		size: "271 MB",
		src: `${DOWNLOAD_BASE}/stream-beef-swole-potato-master-v12-ia-grammar.mp4`,
		description:
			"Aysoka's Battlefront 2 1v1 vs the silent copycat Swole Potato — word-pop captions, Ken Burns receipts, and the PSN “Get better.” line.",
	},
	{
		title: "Cuffem — cold open + chapter 1",
		runtime: "2:24",
		size: "41 MB",
		src: `${DOWNLOAD_BASE}/cuffem-sample-v12-ia-grammar.mp4`,
		description:
			"The Cuffem documentary opens: cold open plus chapter 1 in the host's voice.",
	},
	{
		title: "Cuffem — full scaffold",
		runtime: "21:45",
		size: "959 MB",
		src: `${DOWNLOAD_BASE}/cuffem-master-v12-placeholder.mp4`,
		description:
			"The full 21-minute Cuffem scaffold — finished narration where banked, chapter-card placeholders where clips are still being generated.",
	},
];

export const metadata: Metadata = {
	title: "Watch — OpenCut",
	description: "Finished videos, playable right here.",
	alternates: {
		canonical: `${SITE_URL}/watch`,
	},
};

export default function WatchPage() {
	return (
		<BasePage
			title="Watch"
			description="Finished videos, playable right here."
		>
			<div className="flex flex-col gap-12">
				{VIDEOS.map((video) => (
					<section key={video.src} className="flex flex-col gap-3">
						<video
							controls
							preload="metadata"
							playsInline
							className="aspect-video w-full rounded-lg bg-black"
						>
							<source src={video.src} type="video/mp4" />
						</video>
						<h2 className="text-xl font-semibold">{video.title}</h2>
						<p className="text-muted-foreground text-sm">
							{video.runtime} · {video.size} · 1080p
						</p>
						<p className="text-muted-foreground leading-relaxed">
							{video.description}
						</p>
						<a
							href={video.src}
							className="text-primary text-sm font-medium underline underline-offset-4"
						>
							Download
						</a>
					</section>
				))}
			</div>
		</BasePage>
	);
}
