<script lang="ts">
	import type { HTMLAttributes } from 'svelte/elements';
	import { classList } from '$lib/styles/classList';

	interface Props {
		tone?: 'default' | 'subtle' | 'warning';
		padding?: string;
		radius?: string;
		border?: boolean;
		class?: string;
	}

	let {
		tone = 'default',
		padding = 'p-5',
		radius = 'rounded-3xl',
		border = true,
		class: className = '',
		children,
		...rest
	}: Props & HTMLAttributes<HTMLDivElement> = $props();

	const baseClass = 'relative isolate overflow-hidden transition-all duration-200';

	const toneClasses: Record<'default' | 'subtle' | 'warning', string> = {
		default: 'bg-[var(--color-panel-elevated)] text-[var(--color-text)] shadow-[var(--shadow-md)]',
		subtle: 'bg-[var(--color-panel)] text-[var(--color-text)] shadow-[var(--shadow-sm)]',
		warning:
			'bg-[var(--color-panel-elevated)] text-[var(--color-text)] border-l-2 border-l-[var(--color-warning)] shadow-[var(--shadow-md)]'
	};

	const borderClass = $derived.by(() => {
		if (!border) return '';
		if (tone === 'warning') return 'border border-[var(--color-warning)]/20';
		return 'border border-[var(--color-border)]';
	});

	const classes = $derived(
		classList(
			baseClass,
			radius,
			padding,
			toneClasses[tone] ?? toneClasses.default,
			borderClass,
			className
		)
	);
</script>

<div {...rest} class={classes}>
	{@render children?.()}
</div>
