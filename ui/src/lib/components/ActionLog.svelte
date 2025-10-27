<script lang="ts">
	import EmptyStateNotice from '$lib/components/EmptyStateNotice.svelte';
	import JsonPreview from '$lib/components/JsonPreview.svelte';
	import { panelClasses } from '$lib/styles/panels';
	import { LABEL_TEXT_BASE } from '$lib/styles/typography';
	import type { ActionLogEntry } from '$lib/types';

	let { actions }: { actions: ActionLogEntry[] } = $props();

	function statusClasses(status: ActionLogEntry['status']): string {
		if (status === 'success') return 'text-[var(--color-success)]';
		if (status === 'error') return 'text-[var(--color-danger)]';
		return 'text-[var(--color-text-tertiary)]';
	}

	const entryClass = panelClasses('px-4 py-3 text-sm shadow-[var(--shadow-sm)]');

	function statusLabel(status: ActionLogEntry['status']): string {
		switch (status) {
			case 'success':
				return 'Completed';
			case 'error':
				return 'Failed';
			default:
				return 'Pending';
		}
	}
</script>

<div class="space-y-3">
	{#if actions.length === 0}
		<EmptyStateNotice message="Executed actions will appear here once Gemini takes a step." />
	{:else}
		<ul
			class="flex max-h-96 flex-col gap-3 overflow-y-auto pr-2 text-sm text-[var(--color-text-secondary)]"
		>
			{#each actions as action (action.id)}
				<li class={entryClass} data-status={action.status}>
					<div class="flex items-start justify-between gap-2">
						<p class="font-medium text-[var(--color-text)]">{action.name}</p>
						<span class={`${LABEL_TEXT_BASE} ${statusClasses(action.status)}`}>
							{statusLabel(action.status)}
						</span>
					</div>
					{#if Object.keys(action.args).length}
						<JsonPreview value={action.args} class="mt-2 max-h-28 p-3" />
					{/if}
					{#if action.url || action.error}
						<div class="mt-2 space-y-1 text-xs text-[var(--color-text-tertiary)]">
							{#if action.url}
								<p>
									<span class="font-medium text-[var(--color-text-secondary)]">URL:</span>
									{action.url}
								</p>
							{/if}
							{#if action.error}
								<p class="text-[var(--color-danger)]">
									<span class="font-medium">Error:</span>
									{action.error}
								</p>
							{/if}
						</div>
					{/if}
				</li>
			{/each}
		</ul>
	{/if}
</div>
