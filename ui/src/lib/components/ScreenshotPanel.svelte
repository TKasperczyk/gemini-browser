<script lang="ts">
	import Surface from '$lib/components/Surface.svelte';
	import Button from '$lib/components/Button.svelte';
	import { LABEL_TEXT_BASE } from '$lib/styles/typography';
	import { ChevronLeft, ChevronRight } from 'lucide-svelte';
	import { X } from 'lucide-svelte';
	import { fade, fly } from 'svelte/transition';

	interface Props {
		screenshots?: string[];
		video?: string | null;
		lastUpdatedLabel?: string;
	}

	let { screenshots = [], video = null, lastUpdatedLabel = '' }: Props = $props();
	let loadError = $state(false);
	let currentIndex = $state(0);
	let isModalOpen = $state(false);
	let lastIndex = $state(0);
	let direction = $state(1);
	let portalTarget: HTMLElement | null = null;

	// Track the length to detect updates
	let lastLength = $state(0);

	$effect(() => {
		if (screenshots.length !== lastLength) {
			// If we were at the end (or list was empty), jump to new end
			// This ensures we always show the latest unless the user actively went back
			// Actually, "always showing the latest one" is the requirement.
			// So we usually just jump to the end on update.
			currentIndex = Math.max(0, screenshots.length - 1);
			lastLength = screenshots.length;
		}
	});

	const currentSrc = $derived(screenshots[currentIndex] ?? null);
	const hasImage = $derived(Boolean(currentSrc) && !loadError);
	const hasVideo = $derived(Boolean(video));
	const canGoBack = $derived(currentIndex > 0);
	const canGoForward = $derived(currentIndex < screenshots.length - 1);

	function prev() {
		if (canGoBack) currentIndex--;
	}

	function next() {
		if (canGoForward) currentIndex++;
	}

	$effect(() => {
		if (currentIndex !== lastIndex) {
			direction = currentIndex > lastIndex ? 1 : -1;
			lastIndex = currentIndex;
		}
	});

	function openModal() {
		if (hasImage) {
			isModalOpen = true;
		}
	}

	function closeModal() {
		isModalOpen = false;
	}

	function handleKeydown(event: KeyboardEvent) {
		if (!isModalOpen) return;
		if (event.key === 'Escape') {
			closeModal();
		} else if (event.key === 'ArrowLeft') {
			prev();
		} else if (event.key === 'ArrowRight') {
			next();
		}
	}

	$effect(() => {
		if (currentSrc !== undefined) {
			loadError = false;
		}
	});

	function portal(node: HTMLElement) {
		if (typeof document === 'undefined') return;
		portalTarget = node;
		document.body.appendChild(node);
		return {
			destroy() {
				node.remove();
			}
		};
	}
</script>

<svelte:window onkeydown={handleKeydown} />

<div class="flex flex-col gap-3">
	<!-- Screenshot Carousel -->
	<Surface class="relative overflow-hidden group" padding="p-0" radius="rounded-lg" border={true}>
		{#if hasImage}
			<!-- Click to open modal -->
			<div
				class="relative aspect-video w-full bg-black/5 cursor-pointer"
				role="button"
				tabindex="0"
				onclick={openModal}
				onkeydown={(event) => {
					if (event.key === 'Enter' || event.key === ' ') {
						event.preventDefault();
						openModal();
					}
				}}
			>
				{#key currentSrc}
						<img
							src={currentSrc ?? ''}
							alt={`Browser screenshot ${currentIndex + 1} of ${screenshots.length}`}
							class="absolute inset-0 h-full w-full object-contain"
							transition:fly={{
								x: direction > 0 ? 24 : -24,
								duration: 180,
								opacity: 0
							}}
							onerror={() => (loadError = true)}
							onload={() => (loadError = false)}
						/>
					{/key}

				<!-- Navigation Overlays -->
				{#if screenshots.length > 1}
					<div class="absolute inset-0 flex items-center justify-between px-2 pointer-events-none">
						<div class="pointer-events-auto">
							<Button
								variant="ghost"
								size="icon"
								class="h-8 w-8 rounded-full bg-black/50 text-white hover:bg-black/70 disabled:opacity-0 backdrop-blur-sm transition-opacity"
								onclick={(event) => {
									event.stopPropagation();
									prev();
								}}
								disabled={!canGoBack}
							>
								<ChevronLeft class="h-4 w-4" />
							</Button>
						</div>
						<div class="pointer-events-auto">
							<Button
								variant="ghost"
								size="icon"
								class="h-8 w-8 rounded-full bg-black/50 text-white hover:bg-black/70 disabled:opacity-0 backdrop-blur-sm transition-opacity"
								onclick={(event) => {
									event.stopPropagation();
									next();
								}}
								disabled={!canGoForward}
							>
								<ChevronRight class="h-4 w-4" />
							</Button>
						</div>
					</div>
					
					<!-- Counter -->
					<div class="absolute top-3 left-3 rounded-full border border-white/10 bg-black/50 px-3 py-1 text-xs font-medium text-white backdrop-blur-sm shadow-sm">
						{currentIndex + 1} / {screenshots.length}
					</div>
				{/if}
			</div>
		{:else}
			<div
				class="flex h-64 flex-col items-center justify-center gap-3 text-sm text-[var(--color-text-tertiary)]"
			>
				<span
					class={`rounded-full border border-[var(--color-border)] bg-[var(--color-panel)] px-4 py-1.5 ${LABEL_TEXT_BASE}`}
					>No screenshot yet</span
				>
				<p class="px-10 text-center text-[var(--color-text-secondary)]">
					Once Gemini executes an action that captures the page, the latest screenshot will appear
					here.
				</p>
			</div>
		{/if}
		
		{#if lastUpdatedLabel && currentIndex === screenshots.length - 1}
			<div
				class={`absolute bottom-3 right-3 rounded-full border border-[var(--color-border)] bg-[var(--color-panel-elevated)]/95 px-3 py-1.5 ${LABEL_TEXT_BASE} text-[var(--color-text-secondary)] backdrop-blur-sm shadow-[var(--shadow-sm)]`}
			>
				{lastUpdatedLabel}
			</div>
		{/if}
	</Surface>

	<!-- Video Recording -->
	{#if hasVideo}
		<Surface class="relative overflow-hidden" padding="p-0" radius="rounded-lg" border={true}>
			<div class="flex flex-col">
				<div
					class="flex items-center gap-2 border-b border-[var(--color-border)] bg-[var(--color-panel)] px-3 py-2"
				>
					<span class="h-2 w-2 animate-pulse rounded-full bg-red-500"></span>
					<span class={`${LABEL_TEXT_BASE} text-[var(--color-text-secondary)]`}
						>Last Action Recording</span
					>
				</div>
				<video
					src={video ?? ''}
					class="h-auto w-full"
					controls
					autoplay
					loop
					muted
					playsinline
				>
					<track kind="captions" />
				</video>
			</div>
		</Surface>
	{/if}

	<!-- Modal viewer -->
	{#if isModalOpen}
		<div
			use:portal
			class="fixed inset-0 z-[2147483647] isolate flex items-center justify-center bg-black/75 backdrop-blur-sm p-4"
			role="button"
			tabindex="0"
			onclick={(event) => {
				if (event.target === event.currentTarget) closeModal();
			}}
			onkeydown={(event) => {
				if (event.key === 'Escape' || event.key === 'Enter' || event.key === ' ') {
					event.preventDefault();
					closeModal();
				}
			}}
		>
			<div
				class="relative w-full max-w-6xl rounded-lg border border-[var(--color-border)] bg-[var(--color-panel)] shadow-[var(--shadow-lg)]"
				role="dialog"
				aria-modal="true"
				tabindex="-1"
				onclick={(event) => event.stopPropagation()}
				onkeydown={(event) => {
					if (event.key === 'Escape') {
						event.preventDefault();
						closeModal();
					}
				}}
			>
				<button
					class="absolute right-3 top-3 z-10 inline-flex h-9 w-9 items-center justify-center rounded-full bg-black/60 text-white hover:bg-black/80"
					onclick={closeModal}
					aria-label="Close screenshot viewer"
				>
					<X class="h-4 w-4" />
				</button>

				<div class="relative bg-black/40">
					{#key currentSrc}
						<img
							src={currentSrc ?? ''}
							alt={`Browser screenshot ${currentIndex + 1} of ${screenshots.length}`}
							class="max-h-[80vh] w-full object-contain"
							transition:fly={{
								x: direction > 0 ? 24 : -24,
								duration: 180,
								opacity: 0
							}}
						/>
					{/key}

					{#if screenshots.length > 1}
						<div class="absolute inset-0 flex items-center justify-between px-4">
							<button
								class="inline-flex h-10 w-10 items-center justify-center rounded-full bg-black/70 text-white hover:bg-black/90 disabled:opacity-30"
								onclick={prev}
								disabled={!canGoBack}
								aria-label="Previous screenshot"
							>
								<ChevronLeft class="h-5 w-5" />
							</button>
							<button
								class="inline-flex h-10 w-10 items-center justify-center rounded-full bg-black/70 text-white hover:bg-black/90 disabled:opacity-30"
								onclick={next}
								disabled={!canGoForward}
								aria-label="Next screenshot"
							>
								<ChevronRight class="h-5 w-5" />
							</button>
						</div>

						<div class="absolute bottom-4 left-1/2 -translate-x-1/2 rounded-full bg-black/70 px-4 py-1 text-xs font-medium text-white">
							{currentIndex + 1} / {screenshots.length}
						</div>
					{/if}
				</div>
			</div>
		</div>
	{/if}
</div>
