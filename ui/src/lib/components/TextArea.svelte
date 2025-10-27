<script lang="ts">
	import type { HTMLAttributes } from 'svelte/elements';
	import { classList } from '$lib/styles/classList';
	import { panelClasses } from '$lib/styles/panels';
	import { onMount } from 'svelte';

	interface Props {
		value?: string;
		rows?: number | null;
		element?: HTMLTextAreaElement | null;
		class?: string;
	}

	let {
		value = $bindable(''),
		rows,
		element = $bindable<HTMLTextAreaElement | null>(null),
		class: className = '',
		...rest
	}: Props & HTMLAttributes<HTMLTextAreaElement> = $props();

	const baseClass = panelClasses(
		'w-full px-4 py-3 text-sm text-[var(--color-text)] placeholder:text-[var(--color-text-tertiary)] outline-none transition-all duration-200 bg-[var(--color-panel)]/85 border border-[var(--color-border)]/80 shadow-[var(--shadow-sm)] focus:border-[var(--color-accent)] focus:ring-2 focus:ring-[var(--color-accent)]/25'
	);
	const classes = $derived(classList(baseClass, className));

	onMount(() => {
		if (element) {
			element.focus();
		}
	});
</script>

<textarea {rows} {...rest} class={classes} bind:value bind:this={element}></textarea>
