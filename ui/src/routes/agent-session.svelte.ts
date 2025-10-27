import {
	EVENT_TYPES,
	type ActionEvent,
	type ActionResultEvent,
	type AgentEvent,
	type ConfirmationRequiredEvent,
	type ConfirmationResultEvent,
	type MessageEvent,
	type StatusEvent,
	type SystemEvent
} from '$lib/client/eventTypes';
import type { ActionLogEntry, ChatMessage, ConfirmationRequest, StatusKind } from '$lib/types';

type MessagePrefix = 'msg' | 'sys' | 'thinking';

interface StatusState {
	kind: StatusKind;
	message: string;
}

interface AgentSessionConfig {
	maxActionItems: number;
	autoApprove: () => boolean;
	sendConfirmation: (actionId: string, confirmed: boolean) => boolean;
}

export class AgentSessionState {
	actions = $state<ActionLogEntry[]>([]);
	messages = $state<ChatMessage[]>([]);
	pendingConfirmation = $state<ConfirmationRequest | null>(null);
	status = $state<StatusState>({ kind: 'connecting', message: 'Connecting…' });
	screenshot = $state<string | null>(null);

	private connected = false;
	private messageCounter = 0;

	constructor(private readonly config: AgentSessionConfig) {}

	setStatus(kind: StatusKind, message: string): void {
		this.status.kind = kind;
		this.status.message = message;
	}

	setConnectionState(value: boolean): void {
		this.connected = value;
		if (value) {
			this.considerPendingAutoApproval();
		}
	}

	handleAgentEvent(payload: AgentEvent): void {
		switch (payload.type) {
			case EVENT_TYPES.message:
				this.handleMessageEvent(payload);
				break;
			case EVENT_TYPES.system:
				this.handleSystemEvent(payload);
				break;
			case EVENT_TYPES.status:
				this.handleStatusEvent(payload);
				break;
			case EVENT_TYPES.action:
				this.handleActionEvent(payload);
				break;
			case EVENT_TYPES.actionResult:
				this.handleActionResult(payload);
				break;
			case EVENT_TYPES.confirmationRequired:
				this.handleConfirmationRequired(payload);
				break;
			case EVENT_TYPES.confirmationResult:
				this.handleConfirmationResult(payload);
				break;
			default:
				console.warn('Unknown event from agent', payload);
		}
	}

	clearThinkingMessages(): void {
		this.messages = this.messages.filter((message) => !message.thinking);
	}

	considerPendingAutoApproval(): boolean {
		if (!this.connected || !this.config.autoApprove()) {
			return false;
		}
		const pending = this.pendingConfirmation;
		if (!pending) {
			return false;
		}
		const handled = this.config.sendConfirmation(pending.actionId, true);
		if (handled) {
			this.pendingConfirmation = null;
			this.setStatus('success', 'Action auto-approved.');
			return true;
		}
		this.setStatus('warning', 'Unable to auto-approve – waiting for a stable connection.');
		return false;
	}

	private nextMessageId(prefix: MessagePrefix): string {
		this.messageCounter += 1;
		return `${prefix}-${this.messageCounter}`;
	}

	private toRecord(value: unknown): Record<string, unknown> {
		return value && typeof value === 'object' ? (value as Record<string, unknown>) : {};
	}

	private summarise(text: string): string {
		return (
			text
				.split(/\r?\n/)
				.map((line) => line.trim())
				.find((line) => line.length > 0) || text
		);
	}

	private showThinkingMessage(): void {
		this.clearThinkingMessages();
		this.messages = [
			...this.messages,
			{
				id: this.nextMessageId('thinking'),
				author: 'agent',
				text: '',
				kind: 'message',
				thinking: true
			}
		];
	}

	private handleMessageEvent(event: MessageEvent): void {
		const text = event.text?.trim();
		if (!text) {
			return;
		}
		this.clearThinkingMessages();
		const author = (event.author ?? 'agent') as ChatMessage['author'];
		this.messages = [
			...this.messages,
			{
				id: this.nextMessageId('msg'),
				author,
				text,
				kind: 'message'
			}
		];
	}

	private handleSystemEvent(event: SystemEvent): void {
		const text = event.text?.trim();
		if (!text) return;
		this.clearThinkingMessages();
		const level = event.level ?? 'info';
		this.messages = [
			...this.messages,
			{
				id: this.nextMessageId('sys'),
				author: 'system',
				text,
				kind: 'system',
				level
			}
		];

		if (level === 'error' || level === 'warning') {
			this.setStatus(level === 'error' ? 'error' : 'warning', this.summarise(text));
		} else if (level === 'success') {
			this.setStatus('success', this.summarise(text));
		}
	}

	private handleStatusEvent(event: StatusEvent): void {
		if (!event.status) return;
		if (event.status === 'agent_thinking') {
			this.showThinkingMessage();
			this.setStatus('thinking', 'Gemini is thinking…');
			return;
		}
		this.clearThinkingMessages();
		if (event.status === 'idle') {
			this.setStatus('idle', 'Idle.');
			return;
		}
		this.setStatus('info', event.status);
	}

	private handleActionEvent(event: ActionEvent): void {
		this.showThinkingMessage();
		const entry: ActionLogEntry = {
			id: event.action_id,
			name: event.name,
			args: this.toRecord(event.args),
			status: 'pending'
		};
		const next = [entry, ...this.actions];
		this.actions = next.slice(0, this.config.maxActionItems);
	}

	private handleActionResult(event: ActionResultEvent): void {
		const next = this.actions.map((item) => {
			if (item.id !== event.action_id) {
				return item;
			}
			const updated: ActionLogEntry = {
				...item,
				status: event.success ? 'success' : 'error'
			};
			if (event.url) {
				updated.url = event.url;
			}
			if (event.error) {
				updated.error = event.error;
			}
			return updated;
		});
		this.actions = next;

		if (event.screenshot !== undefined) {
			this.screenshot = event.screenshot ?? null;
		}
	}

	private handleConfirmationRequired(event: ConfirmationRequiredEvent): void {
		const request: ConfirmationRequest = {
			actionId: event.action_id,
			name: event.name,
			args: this.toRecord(event.args),
			explanation: event.explanation ?? undefined
		};
		this.pendingConfirmation = request;
		if (!this.considerPendingAutoApproval()) {
			if (this.config.autoApprove()) {
				this.setStatus('warning', 'Unable to auto-approve – waiting for a stable connection.');
			} else {
				this.setStatus('warning', 'Action requires confirmation.');
			}
		}
	}

	private handleConfirmationResult(event: ConfirmationResultEvent): void {
		const current = this.pendingConfirmation;
		if (current && event.action_id === current.actionId) {
			this.pendingConfirmation = null;
		}
		if (typeof event.confirmed === 'boolean') {
			this.setStatus(
				event.confirmed ? 'success' : 'warning',
				event.confirmed ? 'Action approved.' : 'Action denied.'
			);
		}
	}
}

export function createAgentSession(config: AgentSessionConfig): AgentSessionState {
	return new AgentSessionState(config);
}
