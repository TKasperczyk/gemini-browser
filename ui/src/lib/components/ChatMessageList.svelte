<script lang="ts">
	import { tick } from 'svelte';
	import EmptyStateNotice from '$lib/components/EmptyStateNotice.svelte';
	import { classList } from '$lib/styles/classList';
	import { Loader2 } from 'lucide-svelte';
	import { LABEL_TEXT_MUTED } from '$lib/styles/typography';
	import type { ChatMessage } from '$lib/types';

	let { messages }: { messages: ChatMessage[] } = $props();

	let container: HTMLDivElement | null = null;
	let autoScrollEnabled = $state(true);

	// Track both count and last message content to trigger scroll on updates
	const messageCount = $derived(messages.length);
	const lastMessageText = $derived(messages.length > 0 ? messages[messages.length - 1].text : '');
	const scrollTrigger = $derived(`${messageCount}:${lastMessageText.length}`);

	function getBubbleClasses(message: ChatMessage): string {
		if (message.kind === 'system') {
			return getSystemClasses(message.level);
		}

		if (message.kind === 'thought') {
			return 'self-start max-w-[90%] rounded-2xl border-l-2 border-[var(--color-text-tertiary)] bg-[var(--color-panel)]/30 px-4 py-2.5 text-xs leading-relaxed text-[var(--color-text-secondary)] break-words whitespace-pre-wrap font-mono';
		}

		return message.author === 'user'
			? 'self-end max-w-[82%] rounded-2xl bg-[var(--color-accent)] px-4 py-2.5 text-sm leading-relaxed text-white shadow-[var(--shadow-sm)] break-words whitespace-pre-wrap'
			: classList(
					'self-start max-w-[82%] rounded-2xl border border-[var(--color-accent)]/35 bg-[var(--color-accent)]/12 px-4 py-2.5 text-sm leading-relaxed text-[var(--color-text)] shadow-[var(--shadow-md)] backdrop-blur-[2px] break-words whitespace-pre-wrap',
					message.thinking ? 'flex items-center gap-2 text-[var(--color-text-secondary)]' : ''
				);
	}

	function getSystemClasses(level: ChatMessage['level'] = 'info'): string {
		if (level === 'error') {
			return 'w-full max-h-64 overflow-auto whitespace-pre-wrap break-words rounded-2xl border border-[var(--color-danger)]/40 bg-[var(--color-danger)]/10 px-4 py-3 text-xs font-mono leading-relaxed text-[var(--color-text)] shadow-[var(--shadow-sm)]';
		}

		const toneClasses: Record<'info' | 'warning' | 'success', string> = {
			info: LABEL_TEXT_MUTED,
			warning: `${LABEL_TEXT_MUTED} text-[var(--color-warning)]`,
			success: `${LABEL_TEXT_MUTED} text-[var(--color-success)]`
		};

		const tone = level === 'warning' || level === 'success' ? level : 'info';

		return classList(
			'self-center rounded-full border border-[var(--color-border)] bg-[var(--color-panel)] px-4 py-2',
			toneClasses[tone]
		);
	}

	function handleScroll(): void {
		if (!container) return;
		const nearBottom = container.scrollHeight - container.scrollTop - container.clientHeight < 64;
		autoScrollEnabled = nearBottom;
	}

	$effect(() => {
		// Subscribe to scrollTrigger to react to both new messages and content updates
		const trigger = scrollTrigger;
		if (!container || !autoScrollEnabled) {
			return;
		}

		let cancelled = false;
		const frame = requestAnimationFrame(() => {
			const run = async () => {
				await tick();
				if (!container || !autoScrollEnabled || cancelled || scrollTrigger !== trigger) {
					return;
				}
				container.scrollTo({ top: container.scrollHeight, behavior: 'smooth' });
			};
			run();
		});

		return () => {
			cancelled = true;
			cancelAnimationFrame(frame);
		};
	});
</script>

<div
	bind:this={container}
	class="flex-1 min-h-[600px] max-h-[calc(100vh-600px)] overflow-y-auto pr-2 text-sm text-[var(--color-text)]"
	role="log"
	aria-live="polite"
	onwheel={handleScroll}
	ontouchmove={handleScroll}
	onscroll={handleScroll}
>
	<div class="flex flex-col gap-3" data-testid="chat-messages">
		{#if messages.length === 0}
			<EmptyStateNotice
				message="Your conversation with Gemini will appear here. Send a message to begin."
			/>
		{:else}
			{#each messages as message (message.id)}
				{#if message.kind === 'system' && message.level === 'error'}
					<pre class={getBubbleClasses(message)} data-level={message.level}>{message.text}</pre>
				{:else}
					<div
						class={getBubbleClasses(message)}
						data-level={message.level}
						data-author={message.author}
					>
						{#if message.thinking}
							<Loader2 class="h-4 w-4 animate-spin text-[var(--color-accent)]" />
							<span>Gemini is thinking…</span>
						{:else}
							{message.text}
						{/if}
					</div>
				{/if}
			{/each}
		{/if}
	</div>
</div>
