export interface ChatMessage {
	id: string;
	author: 'user' | 'agent' | 'system';
	text: string;
	kind: 'message' | 'system';
	level?: 'info' | 'warning' | 'error' | 'success';
	thinking?: boolean;
}

export interface ActionLogEntry {
	id: string;
	name: string;
	args: Record<string, unknown>;
	status: 'pending' | 'success' | 'error';
	error?: string;
	url?: string;
}

export interface ConfirmationRequest {
	actionId: string;
	name: string;
	args: Record<string, unknown>;
	explanation?: string;
}

export type StatusKind =
	| 'connecting'
	| 'connected'
	| 'thinking'
	| 'idle'
	| 'success'
	| 'warning'
	| 'error'
	| 'info';
