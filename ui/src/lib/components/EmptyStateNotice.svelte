<script lang="ts">
	import type { HTMLAttributes } from 'svelte/elements';
	import { classList } from '$lib/styles/classList';
	import { panelClasses } from '$lib/styles/panels';

	interface Props {
		message?: string;
		class?: string;
	}

	let {
		message = '',
		class: className = '',
		children,
		...rest
	}: Props & HTMLAttributes<HTMLParagraphElement> = $props();

	const baseClass = panelClasses('px-4 py-3 text-sm text-[var(--color-text-tertiary)] text-center');
	const classes = $derived(classList(baseClass, className));
</script>

<p {...rest} class={classes}>
	{#if children}
		{@render children()}
	{:else if message}
		{message}
	{/if}
</p>
