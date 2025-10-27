<script lang="ts">
	import type { HTMLAttributes } from 'svelte/elements';
	import { classList } from '$lib/styles/classList';

	type Variant = 'primary' | 'outline' | 'success' | 'danger';

	interface Props {
		variant?: Variant;
		type?: HTMLButtonElement['type'];
		class?: string;
		disabled?: boolean;
	}

	let {
		variant = 'primary',
		type = 'button',
		class: className = '',
		children,
		disabled = false,
		onclick,
		...rest
	}: Props & HTMLAttributes<HTMLButtonElement> = $props();

	const baseClass =
		'inline-flex items-center justify-center gap-2 rounded-lg px-4 py-2 text-sm font-medium transition-all duration-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--color-accent)] focus-visible:ring-offset-2 focus-visible:ring-offset-[var(--color-canvas)] disabled:pointer-events-none disabled:opacity-50';

	const variantClasses: Record<Variant, string> = {
		primary:
			'bg-[var(--color-accent)] text-white shadow-[var(--shadow-sm)] hover:bg-[var(--color-accent-hover)] hover:shadow-[var(--shadow-md)]',
		outline:
			'border border-[var(--color-border)] text-[var(--color-text)] hover:bg-[var(--color-accent-subtle)] hover:border-[var(--color-accent)]/30',
		success: 'bg-[var(--color-success)] text-white shadow-[var(--shadow-sm)] hover:brightness-110',
		danger: 'bg-[var(--color-danger)] text-white shadow-[var(--shadow-sm)] hover:brightness-110'
	};

	const classes = $derived(
		classList(baseClass, variantClasses[variant] ?? variantClasses.primary, className)
	);

	function handleClick(
		event: MouseEvent & { currentTarget: EventTarget & HTMLButtonElement }
	): void {
		onclick?.(event);
	}
</script>

<button {type} {disabled} class={classes} onclick={handleClick} {...rest}>
	{@render children?.()}
</button>
