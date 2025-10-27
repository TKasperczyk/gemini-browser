<script lang="ts">
	import type { HTMLAttributes } from 'svelte/elements';
	import type { Snippet } from 'svelte';
	import Surface from '$lib/components/Surface.svelte';
	import { classList } from '$lib/styles/classList';
	import { LABEL_TEXT_MUTED } from '$lib/styles/typography';

	interface Props {
		title?: string;
		description?: string;
		tone?: 'default' | 'subtle' | 'warning';
		padding?: string;
		radius?: string;
		border?: boolean;
		contentClass?: string;
		headerClass?: string;
		bodySpacing?: string;
		class?: string;
		actions?: Snippet;
	}

	let {
		title,
		description,
		tone = 'default',
		padding = 'p-6',
		radius = 'rounded-3xl',
		border = true,
		contentClass = '',
		headerClass = '',
		bodySpacing = 'mt-6',
		class: className = '',
		actions,
		children,
		...rest
	}: Props & HTMLAttributes<HTMLDivElement> = $props();

	const hasHeader = $derived(Boolean(title) || Boolean(description) || Boolean(actions));

	const bodyClass = $derived.by(() => classList(hasHeader ? bodySpacing : '', contentClass));
</script>

<Surface {tone} {padding} {radius} {border} class={className} {...rest}>
	{#if hasHeader}
		<div class={classList('flex flex-wrap items-start justify-between gap-4', headerClass)}>
			<div class="space-y-1">
				{#if title}
					<h2 class={LABEL_TEXT_MUTED}>
						{title}
					</h2>
				{/if}
				{#if description}
					<p class="text-base font-medium text-[var(--color-text)]">{description}</p>
				{/if}
			</div>
			{#if actions}
				<div class="shrink-0">
					{@render actions()}
				</div>
			{/if}
		</div>
	{/if}
	<div class={bodyClass}>
		{@render children?.()}
	</div>
</Surface>
