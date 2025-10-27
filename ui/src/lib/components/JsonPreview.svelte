<script lang="ts">
	import type { HTMLAttributes } from 'svelte/elements';
	import { classList } from '$lib/styles/classList';

	interface Props {
		value: unknown;
		indent?: number;
		fallback?: string;
		class?: string;
	}

	let {
		value,
		indent = 2,
		fallback = '{}',
		class: className = '',
		...rest
	}: Props & HTMLAttributes<HTMLPreElement> = $props();

	const baseClass =
		'overflow-y-auto rounded-lg border border-[var(--color-border)] bg-[var(--color-canvas)] text-xs leading-snug text-[var(--color-text-secondary)] whitespace-pre-wrap';

	const classes = $derived(classList(baseClass, className));

	const formatted = $derived.by(() => {
		if (typeof value === 'string') {
			return value;
		}
		try {
			const serialized = JSON.stringify(value ?? {}, null, indent);
			return serialized ?? fallback;
		} catch (error) {
			console.warn('Unable to render JSON preview', error);
			return fallback;
		}
	});
</script>

<pre {...rest} class={classes}>{formatted}</pre>
