import type { AgentEvent, ClientRequest, ConnectionHandlers } from './eventTypes';

// These defaults avoid hammering the dev server while still recovering within a few seconds in prod.
const DEFAULT_BASE_DELAY_MS = 500;
const DEFAULT_MAX_DELAY_MS = 5_000;

export interface ConnectionOptions {
	baseDelay?: number;
	maxDelay?: number;
}

export class ConnectionManager {
	private endpoint: string;
	private handlers: ConnectionHandlers;
	private baseDelay: number;
	private maxDelay: number;
	private ws: WebSocket | null = null;
	private reconnectAttempts = 0;
	private reconnectTimer: ReturnType<typeof setTimeout> | null = null;
	private shouldReconnect = true;

	constructor(endpoint: string, handlers: ConnectionHandlers, options: ConnectionOptions = {}) {
		this.endpoint = endpoint;
		this.handlers = handlers;
		this.baseDelay = options.baseDelay ?? DEFAULT_BASE_DELAY_MS;
		this.maxDelay = options.maxDelay ?? DEFAULT_MAX_DELAY_MS;
	}

	connect(): void {
		this.shouldReconnect = true;

		if (this.ws && this.ws.readyState === WebSocket.OPEN) {
			this.ws.close();
		}

		this.ws = new WebSocket(this.endpoint);
		this.ws.addEventListener('open', () => this.handleOpen());
		this.ws.addEventListener('close', () => this.handleClose());
		this.ws.addEventListener('error', () => this.handleError());
		this.ws.addEventListener('message', (event) => this.handleMessage(event));
	}

	disconnect(): void {
		this.shouldReconnect = false;
		this.clearReconnectTimer();
		if (this.ws) {
			this.ws.close();
			this.ws = null;
		}
	}

	send(payload: ClientRequest): boolean {
		if (!this.ws || this.ws.readyState !== WebSocket.OPEN) {
			return false;
		}
		this.ws.send(JSON.stringify(payload));
		return true;
	}

	private handleOpen(): void {
		this.reconnectAttempts = 0;
		this.clearReconnectTimer();
		this.handlers.onOpen?.();
	}

	private handleClose(): void {
		this.handlers.onClose?.();
		if (this.shouldReconnect) {
			this.scheduleReconnect();
		}
	}

	private handleError(): void {
		this.handlers.onError?.();
	}

	private handleMessage(event: MessageEvent): void {
		try {
			const data = JSON.parse(event.data) as AgentEvent;
			this.handlers.onMessage?.(data);
		} catch (error) {
			console.error('Failed to parse websocket payload', error);
		}
	}

	private scheduleReconnect(): void {
		this.clearReconnectTimer();
		const attempt = this.reconnectAttempts + 1;
		this.reconnectAttempts = attempt;
		const delay = Math.min(this.baseDelay * 2 ** (attempt - 1), this.maxDelay);
		this.reconnectTimer = setTimeout(() => this.connect(), delay);
	}

	private clearReconnectTimer(): void {
		if (this.reconnectTimer) {
			clearTimeout(this.reconnectTimer);
			this.reconnectTimer = null;
		}
	}
}
