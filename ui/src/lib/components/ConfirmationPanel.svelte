<script lang="ts">
	import Button from '$lib/components/Button.svelte';
	import JsonPreview from '$lib/components/JsonPreview.svelte';
	import type { ConfirmationRequest } from '$lib/types';

	interface Props {
		request: ConfirmationRequest | null;
		onApprove?: () => void;
		onDeny?: () => void;
		disabled?: boolean;
	}

	let { request, onApprove, onDeny, disabled = false }: Props = $props();

	const fallbackExplanation =
		'Gemini requested an action that needs approval before it can continue.';
</script>

{#if request}
	<div class="space-y-3 text-sm leading-relaxed">
		<p class="whitespace-pre-line text-[var(--color-text-secondary)]">
			{request.explanation || fallbackExplanation}
		</p>
		<div
			class="space-y-2 rounded-lg border border-[var(--color-warning)]/20 bg-[var(--color-warning)]/5 px-3 py-2.5 text-xs"
		>
			<p class="font-medium uppercase tracking-wider text-[var(--color-warning)]">
				Proposed action
			</p>
			<p class="font-medium text-[var(--color-text)]">{request.name}</p>
			<JsonPreview value={request.args} class="mt-1 max-h-32 p-2.5" />
		</div>
		<div class="flex gap-2">
			<Button variant="success" class="flex-1" onclick={() => onApprove?.()} {disabled}>
				Allow
			</Button>
			<Button variant="danger" class="flex-1" onclick={() => onDeny?.()} {disabled}>Deny</Button>
		</div>
	</div>
{/if}
