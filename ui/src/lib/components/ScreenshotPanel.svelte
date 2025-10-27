<script lang="ts">
	import Surface from '$lib/components/Surface.svelte';
	import { LABEL_TEXT_BASE } from '$lib/styles/typography';

	interface Props {
		src?: string | null;
		lastUpdatedLabel?: string;
	}

	let { src = null, lastUpdatedLabel = '' }: Props = $props();
	let loadError = $state(false);

	const hasImage = $derived(Boolean(src) && !loadError);

	$effect(() => {
		if (src !== undefined) {
			loadError = false;
		}
	});
</script>

<Surface class="relative overflow-hidden" padding="p-0" radius="rounded-lg" border={true}>
	{#if hasImage}
		<img
			src={src ?? ''}
			alt="Latest browser screenshot"
			class="h-full w-full object-cover"
			onerror={() => (loadError = true)}
			onload={() => (loadError = false)}
		/>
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
	{#if lastUpdatedLabel}
		<div
			class={`absolute bottom-3 right-3 rounded-full border border-[var(--color-border)] bg-[var(--color-panel-elevated)]/95 px-3 py-1.5 ${LABEL_TEXT_BASE} text-[var(--color-text-secondary)] backdrop-blur-sm shadow-[var(--shadow-sm)]`}
		>
			{lastUpdatedLabel}
		</div>
	{/if}
</Surface>
