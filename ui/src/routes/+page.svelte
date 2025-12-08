<script lang="ts">
	import { onDestroy, onMount, tick } from 'svelte';
	import { browser } from '$app/environment';
	import ChatMessageList from '$lib/components/ChatMessageList.svelte';
	import ActionLog from '$lib/components/ActionLog.svelte';
	import ConfirmationPanel from '$lib/components/ConfirmationPanel.svelte';
	import ScreenshotPanel from '$lib/components/ScreenshotPanel.svelte';
	import Surface from '$lib/components/Surface.svelte';
	import SectionCard from '$lib/components/SectionCard.svelte';
	import StatusIndicator from '$lib/components/StatusIndicator.svelte';
	import Button from '$lib/components/Button.svelte';
	import TextArea from '$lib/components/TextArea.svelte';
	import { panelClasses } from '$lib/styles/panels';
	import { LABEL_TEXT_BASE, LABEL_TEXT_MUTED } from '$lib/styles/typography';
	import { ConnectionManager } from '$lib/client/connection';
	import { ClipboardList, Loader2, Send } from 'lucide-svelte';
	import type { PageProps } from './$types';
	import { createAgentSession } from './agent-session.svelte';

	const STORAGE_KEY_TEMPLATE = 'geminiBrowserTaskTemplate';
	const STORAGE_KEY_AUTO_APPROVE = 'autoApproveConfirmations';
	const MAX_ACTION_ITEMS = 50;
	const DEFAULT_RECONNECT_STATUS = 'Disconnected. Reconnecting…';
	const autoApproveToggleClass = panelClasses(
		'flex items-center gap-2.5 px-3 py-2 text-sm cursor-pointer transition-colors hover:border-[var(--color-accent)]/30'
	);

	let { data }: PageProps = $props();

	let connection: ConnectionManager | null = null;
	let messageText = $state('');
	let templateValue = $state('');
	let templateOpen = $state(false);
	let templateLoaded = $state(false);
	let screenshotLabel = $state('');
	let autoApprove = $state(false);
	let isConnected = $state(false);
	let templateTextarea: HTMLTextAreaElement | null = $state(null);
	let messageTextarea: HTMLTextAreaElement | null = $state(null);

	let autoApproveLoaded = false;

	function endpointFromLocation(): string {
		if (!browser) return '';
		const protocol = window.location.protocol === 'https:' ? 'wss' : 'ws';
		return `${protocol}://${window.location.host}/ws`;
	}

	function sendConfirmation(actionId: string, confirmed: boolean): boolean {
		return (
			connection?.send({
				type: 'confirmation_response',
				action_id: actionId,
				confirmed
			}) ?? false
		);
	}

	const session = createAgentSession({
		maxActionItems: MAX_ACTION_ITEMS,
		autoApprove: () => autoApprove,
		sendConfirmation
	});

	onMount(() => {
		if (!browser) {
			return;
		}

		void loadTemplate();
		loadAutoApproveSetting();
		initializeConnection();

		const handleBeforeUnload = () => {
			persistTemplate();
		};

		window.addEventListener('beforeunload', handleBeforeUnload);

		return () => {
			window.removeEventListener('beforeunload', handleBeforeUnload);
		};
	});

	onDestroy(() => {
		connection?.disconnect();
	});

	async function loadTemplate(): Promise<void> {
		if (!browser) return;
		try {
			const stored = localStorage.getItem(STORAGE_KEY_TEMPLATE);
			if (stored) {
				templateValue = stored;
				templateLoaded = true;
				return;
			}
		} catch (error) {
			console.warn('Unable to load stored template', error);
		}

		const defaultTemplate = data?.defaultTemplate;
		if (typeof defaultTemplate === 'string' && defaultTemplate) {
			templateValue = defaultTemplate;
		}

		templateLoaded = true;
	}

	function persistTemplate(): void {
		if (!browser || !templateLoaded) return;
		try {
			localStorage.setItem(STORAGE_KEY_TEMPLATE, templateValue);
		} catch (error) {
			console.warn('Unable to persist template', error);
		}
	}

	function loadAutoApproveSetting(): void {
		if (!browser) return;
		try {
			const stored = localStorage.getItem(STORAGE_KEY_AUTO_APPROVE);
			if (stored !== null) {
				autoApprove = stored === 'true';
			}
		} catch (error) {
			console.warn('Unable to load auto-approve preference', error);
		} finally {
			autoApproveLoaded = true;
		}
	}

	function persistAutoApprove(): void {
		if (!browser || !autoApproveLoaded) return;
		try {
			localStorage.setItem(STORAGE_KEY_AUTO_APPROVE, autoApprove ? 'true' : 'false');
		} catch (error) {
			console.warn('Unable to persist auto-approve preference', error);
		}
	}

	$effect(() => {
		persistTemplate();
		persistAutoApprove();
	});

	$effect(() => {
		if (!browser || !templateOpen) {
			return;
		}

		const frame = requestAnimationFrame(() => {
			templateTextarea?.focus();
		});

		return () => cancelAnimationFrame(frame);
	});

	$effect(() => {
		const count = session.messages.length;
		if (!browser) {
			return;
		}

		let cancelled = false;
		const frame = requestAnimationFrame(() => {
			const run = async () => {
				await tick();
				if (!messageTextarea || templateOpen || cancelled || session.messages.length !== count) {
					return;
				}
				if (document.activeElement === null || document.activeElement === document.body) {
					messageTextarea.focus();
				}
			};
			run();
		});

		return () => {
			cancelled = true;
			cancelAnimationFrame(frame);
		};
	});

	$effect(() => {
		const pending = session.pendingConfirmation;
		if (!autoApproveLoaded || !autoApprove || !pending || !isConnected) {
			return;
		}
		session.considerPendingAutoApproval();
	});

	$effect(() => {
		if (!browser) {
			screenshotLabel = '';
			return;
		}
		const list = session.screenshots;
		if (!list.length) {
			screenshotLabel = '';
			return;
		}
		const now = new Date();
		screenshotLabel = `Updated ${now.toLocaleTimeString()}`;
	});

	function initializeConnection(): void {
		const endpoint = endpointFromLocation();
		isConnected = false;

		connection = new ConnectionManager(
			endpoint,
			{
				onOpen: () => {
					session.setConnectionState(true);
					session.setStatus('connected', 'Connected to agent.');
					isConnected = true;
				},
				onClose: () => {
					session.removeThinkingPlaceholder();
					session.setConnectionState(false);
					if (session.status.kind !== 'error') {
						session.setStatus('warning', DEFAULT_RECONNECT_STATUS);
					}
					isConnected = false;
				},
				onError: () => {
					session.setConnectionState(false);
					session.setStatus('error', 'WebSocket error – check server logs.');
					isConnected = false;
				},
				onMessage: (payload) => session.handleAgentEvent(payload)
			},
			{ baseDelay: 750, maxDelay: 6_000 }
		);

		connection.connect();
	}

	function handleSubmit(): void {
		const text = messageText.trim();
		if (!text) {
			return;
		}
		const handled =
			connection?.send({
				type: 'user_message',
				text
			}) ?? false;
		if (handled) {
			messageText = '';
			session.setStatus('success', 'Sent.');
		} else {
			session.setStatus('warning', 'Unable to send – reconnecting…');
		}
	}

	function handleAllow(): void {
		const request = session.pendingConfirmation;
		if (!request) return;
		const handled = sendConfirmation(request.actionId, true);
		if (!handled) {
			session.setStatus('warning', 'Unable to send – reconnecting…');
		}
	}

	function handleDeny(): void {
		const request = session.pendingConfirmation;
		if (!request) return;
		const handled = sendConfirmation(request.actionId, false);
		if (!handled) {
			session.setStatus('warning', 'Unable to send – reconnecting…');
		}
	}

	function toggleTemplate(): void {
		templateOpen = !templateOpen;
	}

	function useTemplate(): void {
		if (!templateValue) return;
		messageText = templateValue;
		templateOpen = false;
		requestAnimationFrame(() => messageTextarea?.focus());
	}

	function cancelTemplate(): void {
		templateOpen = false;
	}
</script>

<svelte:head>
	<title>Gemini 2.5 Browser Pilot</title>
</svelte:head>

<div class="min-h-screen px-4 py-6 sm:px-6 lg:px-8">
	<div class="mx-auto flex w-full max-w-[1600px] flex-col gap-6">
		<header class="space-y-6">
			<div class="space-y-3">
				<p class={LABEL_TEXT_MUTED}>Gemini 2.5 Browser Pilot</p>
				<h1 class="text-2xl font-semibold tracking-tight text-[var(--color-text)]">
					Command Gemini with a clean interface
				</h1>
				<StatusIndicator kind={session.status.kind} message={session.status.message} />
			</div>

			<div class="flex flex-wrap items-center gap-3">
				<label class={autoApproveToggleClass}>
					<input
						type="checkbox"
						class="h-4 w-4 rounded border-[var(--color-border)] bg-[var(--color-canvas)] accent-[var(--color-accent)]"
						bind:checked={autoApprove}
						aria-label="Automatically approve all confirmations"
					/>
					<span class="font-medium text-[var(--color-text)]">Auto-approve</span>
				</label>
				<Button variant="outline" class={LABEL_TEXT_BASE} onclick={toggleTemplate}>
					<ClipboardList size={16} /> Template
				</Button>
			</div>
		</header>

		{#if templateOpen}
			<Surface tone="subtle" radius="rounded-2xl" padding="p-5" class="space-y-4">
				<div class="flex items-center justify-between gap-3">
					<h2 class="text-sm font-semibold text-[var(--color-text)]">Message Template</h2>
					{#if !templateLoaded}
						<span
							class="inline-flex items-center gap-1.5 text-xs text-[var(--color-text-tertiary)]"
						>
							<Loader2 class="animate-spin" size={14} /> Loading…
						</span>
					{/if}
				</div>
				<TextArea
					bind:element={templateTextarea}
					bind:value={templateValue}
					rows={6}
					placeholder="Edit your message template here…"
				/>
				<div class="flex gap-2">
					<Button variant="primary" onclick={useTemplate} disabled={!templateValue}>
						Use template
					</Button>
					<Button variant="outline" onclick={cancelTemplate}>Cancel</Button>
				</div>
			</Surface>
		{/if}

		<div class="grid gap-4 lg:grid-cols-[1fr_380px] xl:grid-cols-[1fr_420px]">
			<!-- Main conversation area -->
			<div class="flex flex-col gap-4">
				{#snippet conversationActions()}
					{#if session.messages.length}
						<span class="text-xs text-[var(--color-text-tertiary)]">
							{session.messages.length}
							{session.messages.length === 1 ? 'message' : 'messages'}
						</span>
					{/if}
				{/snippet}
				<SectionCard
					title="Conversation"
					padding="p-5"
					radius="rounded-2xl"
					contentClass="flex flex-col gap-5 overflow-hidden"
					actions={conversationActions}
				>
					<ChatMessageList messages={session.messages} />

					<form
						class="flex flex-col gap-3 border-t border-[var(--color-border)] pt-4"
						onsubmit={(event) => {
							event.preventDefault();
							handleSubmit();
						}}
					>
						<TextArea
							id="message-input"
							rows={3}
							bind:element={messageTextarea}
							bind:value={messageText}
							placeholder="Describe what Gemini should do…"
							onkeydown={(event) => {
								if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) {
									event.preventDefault();
									handleSubmit();
								}
							}}
						/>
						<div class="flex items-center justify-between gap-3">
							<p class="text-xs text-[var(--color-text-tertiary)]">
								Enter for newline · Ctrl/Cmd + Enter to send
							</p>
							<Button type="submit" variant="primary" disabled={!messageText.trim()}>
								<Send size={16} />
								Send
								<span
									class="rounded bg-white/10 px-1.5 py-0.5 text-[10px] uppercase tracking-wider text-white/75"
								>
									Ctrl⏎
								</span>
							</Button>
						</div>
					</form>
				</SectionCard>
			</div>

			<!-- Sidebar -->
			<aside class="flex flex-col gap-4 lg:order-2">
				{#if session.pendingConfirmation}
					<SectionCard
						title="Safety Check"
						tone="warning"
						padding="p-4"
						radius="rounded-2xl"
						bodySpacing="mt-4"
					>
						<ConfirmationPanel
							request={session.pendingConfirmation}
							onApprove={handleAllow}
							onDeny={handleDeny}
						/>
					</SectionCard>
				{/if}

				<SectionCard
					title="Screenshot"
					padding="p-0"
					radius="rounded-2xl"
					class="overflow-hidden"
					headerClass="border-b border-[var(--color-border)] px-4 py-3"
					bodySpacing=""
				>
					<ScreenshotPanel
						screenshots={session.screenshots}
						video={session.video}
						lastUpdatedLabel={screenshotLabel}
					/>
				</SectionCard>

				{#snippet actionCountSnippet()}
					{#if session.actions.length}
						<span class="text-xs text-[var(--color-text-tertiary)]">
							{session.actions.length}
						</span>
					{/if}
				{/snippet}
				<SectionCard
					title="Actions"
					padding="p-4"
					radius="rounded-2xl"
					bodySpacing="mt-4"
					actions={actionCountSnippet}
				>
					<ActionLog actions={session.actions} />
				</SectionCard>
			</aside>
		</div>
	</div>
</div>
