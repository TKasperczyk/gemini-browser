<script lang="ts">
	import type { HTMLAttributes } from 'svelte/elements';
	import type { StatusKind } from '$lib/types';
	import { classList } from '$lib/styles/classList';
	import { LABEL_TEXT_BASE } from '$lib/styles/typography';
	import {
		AlertOctagon,
		AlertTriangle,
		BrainCircuit,
		CheckCircle2,
		Info,
		Loader2,
		Sparkles,
		Wifi
	} from 'lucide-svelte';

	interface Props extends HTMLAttributes<HTMLDivElement> {
		kind?: StatusKind;
		message?: string;
	}

	let {
		kind = 'info',
		message = 'Status update from Gemini.',
		class: className = '',
		...rest
	}: Props = $props();

	type IconComponent = typeof Loader2;

	interface VariantConfig {
		icon: IconComponent;
		iconClass: string;
		iconWrapperClass: string;
		glowClass: string;
		haloClass: string;
		messageToneClass: string;
		helper: string;
		iconAnimation?: string;
	}

	type Tone = 'sky' | 'emerald' | 'purple' | 'blue' | 'amber' | 'rose';

	const tonePresets: Record<Tone, Omit<VariantConfig, 'icon' | 'helper' | 'iconAnimation'>> = {
		sky: {
			iconClass: 'text-sky-100',
			iconWrapperClass: 'ring-1 ring-sky-400/40 bg-sky-500/15',
			glowClass: 'bg-gradient-to-r from-sky-500/35 via-blue-500/10 to-transparent wisp',
			haloClass: 'bg-sky-500/35',
			messageToneClass: 'text-sky-100'
		},
		emerald: {
			iconClass: 'text-emerald-50',
			iconWrapperClass: 'ring-1 ring-emerald-400/40 bg-emerald-500/18',
			glowClass: 'bg-gradient-to-r from-emerald-500/35 via-emerald-500/10 to-transparent wisp',
			haloClass: 'bg-emerald-500/40',
			messageToneClass: 'text-emerald-100'
		},
		purple: {
			iconClass: 'text-purple-100',
			iconWrapperClass: 'ring-1 ring-purple-400/40 bg-purple-500/20',
			glowClass: 'bg-gradient-to-r from-purple-500/40 via-indigo-500/15 to-transparent wisp',
			haloClass: 'bg-purple-500/40',
			messageToneClass: 'text-purple-100'
		},
		blue: {
			iconClass: 'text-blue-100',
			iconWrapperClass: 'ring-1 ring-blue-400/30 bg-blue-500/15',
			glowClass: 'bg-gradient-to-r from-blue-500/30 via-blue-500/10 to-transparent wisp',
			haloClass: 'bg-blue-500/30',
			messageToneClass: 'text-blue-100'
		},
		amber: {
			iconClass: 'text-amber-100',
			iconWrapperClass: 'ring-1 ring-amber-400/40 bg-amber-500/20',
			glowClass: 'bg-gradient-to-r from-amber-500/35 via-amber-500/15 to-transparent wisp',
			haloClass: 'bg-amber-500/40',
			messageToneClass: 'text-amber-100'
		},
		rose: {
			iconClass: 'text-rose-100',
			iconWrapperClass: 'ring-1 ring-rose-400/40 bg-rose-500/20',
			glowClass: 'bg-gradient-to-r from-rose-500/40 via-rose-500/15 to-transparent wisp',
			haloClass: 'bg-rose-500/45',
			messageToneClass: 'text-rose-100'
		}
	};

	const variantConfig: Record<StatusKind, VariantConfig> = {
		connecting: {
			icon: Loader2,
			...tonePresets.sky,
			iconWrapperClass: classList(tonePresets.sky.iconWrapperClass, 'pulse-soft'),
			helper: 'Opening a websocket to the FastAPI backend…',
			iconAnimation: 'animate-spin'
		},
		connected: {
			icon: Wifi,
			...tonePresets.emerald,
			iconWrapperClass: classList(tonePresets.emerald.iconWrapperClass, 'pulse-soft'),
			helper: 'Server handshake completed. Streaming updates live.'
		},
		thinking: {
			icon: BrainCircuit,
			...tonePresets.purple,
			iconWrapperClass: classList(tonePresets.purple.iconWrapperClass, 'pulse-strong'),
			helper: 'Gemini is evaluating the latest screenshot and prompt.'
		},
		idle: {
			icon: Sparkles,
			...tonePresets.blue,
			helper: 'Waiting for the next instruction.'
		},
		success: {
			icon: CheckCircle2,
			...tonePresets.emerald,
			iconWrapperClass: classList(tonePresets.emerald.iconWrapperClass, 'pulse-soft'),
			helper: 'Last action finished without backend errors.'
		},
		warning: {
			icon: AlertTriangle,
			...tonePresets.amber,
			iconWrapperClass: classList(tonePresets.amber.iconWrapperClass, 'pulse-strong'),
			helper: 'Review the confirmation panel before Gemini proceeds.'
		},
		error: {
			icon: AlertOctagon,
			...tonePresets.rose,
			iconWrapperClass: classList(tonePresets.rose.iconWrapperClass, 'pulse-strong'),
			helper: 'Gemini reported a failure. Inspect the FastAPI logs for details.'
		},
		info: {
			icon: Info,
			...tonePresets.sky,
			helper: 'Status update from Gemini.'
		}
	};

	const variant = $derived(variantConfig[kind] ?? variantConfig.info);
	const Icon = $derived(variant.icon);
	const helperText = $derived(variant.helper);

	const classes = $derived(
		classList(
			'relative isolate overflow-hidden rounded-2xl border border-[var(--color-border)]/80 bg-[var(--color-panel-elevated)]/90 p-4 shadow-[var(--shadow-md)] transition-all duration-300 hover:shadow-[var(--shadow-lg)]',
			className
		)
	);
</script>

<div {...rest} class={classes} data-status={kind}>
	<div class={`status-indicator__glow ${variant.glowClass}`} aria-hidden="true"></div>
	<div class="relative z-[1] flex items-center gap-4">
		<div class={`status-indicator__icon ${variant.iconWrapperClass}`}>
			<div class={`status-indicator__halo ${variant.haloClass}`} aria-hidden="true"></div>
			<Icon class={`h-6 w-6 ${variant.iconClass} ${variant.iconAnimation ?? ''}`} />
		</div>
		<div class="flex flex-col gap-1">
			<span class={`${LABEL_TEXT_BASE} text-[var(--color-text-tertiary)]`}>Gemini status</span>
			<p
				class={`text-base font-semibold leading-tight text-[var(--color-text)] ${variant.messageToneClass}`}
			>
				{message}
			</p>
			{#if helperText}
				<p class="text-xs text-[var(--color-text-tertiary)]">
					{helperText}
				</p>
			{/if}
		</div>
	</div>
</div>

<style>
	.status-indicator__glow {
		position: absolute;
		inset: -35%;
		border-radius: 1.75rem;
		filter: blur(60px);
		opacity: 0.55;
		pointer-events: none;
	}

	.status-indicator__icon {
		position: relative;
		display: flex;
		align-items: center;
		justify-content: center;
		height: 3rem;
		width: 3rem;
		border-radius: 1rem;
		border: 1px solid rgba(255, 255, 255, 0.08);
		background-color: rgba(24, 24, 27, 0.65);
		backdrop-filter: blur(14px);
		overflow: hidden;
	}

	.status-indicator__halo {
		position: absolute;
		inset: -45%;
		border-radius: inherit;
		filter: blur(30px);
		opacity: 0.85;
	}

	.pulse-soft {
		animation: pulse-soft 2.8s ease-in-out infinite;
	}

	.pulse-strong {
		animation: pulse-strong 1.8s ease-in-out infinite;
	}

	.wisp {
		animation: wisp 7s ease-in-out infinite alternate;
	}

	@keyframes pulse-soft {
		0%,
		100% {
			transform: scale(1);
			opacity: 0.85;
		}

		50% {
			transform: scale(1.05);
			opacity: 1;
		}
	}

	@keyframes pulse-strong {
		0%,
		100% {
			transform: scale(1);
			opacity: 0.8;
		}

		50% {
			transform: scale(1.15);
			opacity: 1;
		}
	}

	@keyframes wisp {
		0% {
			transform: translate3d(-4%, 0, 0);
			opacity: 0.45;
		}

		50% {
			transform: translate3d(4%, -2%, 0);
			opacity: 0.75;
		}

		100% {
			transform: translate3d(-3%, 2%, 0);
			opacity: 0.6;
		}
	}
</style>
