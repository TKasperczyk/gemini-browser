export const EVENT_TYPES = {
	message: 'message',
	status: 'status',
	system: 'system',
	action: 'action',
	actionResult: 'action_result',
	confirmationRequired: 'confirmation_required',
	confirmationResult: 'confirmation_result',
	thinking: 'thinking',
	sessionVideo: 'session_video',
	screenshot: 'screenshot'
} as const;

export type EventType = (typeof EVENT_TYPES)[keyof typeof EVENT_TYPES];

export interface MessageEvent {
	type: typeof EVENT_TYPES.message;
	author?: string;
	text?: string;
}

export interface StatusEvent {
	type: typeof EVENT_TYPES.status;
	status?: string;
}

export interface SystemEvent {
	type: typeof EVENT_TYPES.system;
	level?: 'info' | 'warning' | 'error' | 'success';
	text?: string;
}

export interface ActionEvent {
	type: typeof EVENT_TYPES.action;
	action_id: string;
	name: string;
	args?: Record<string, unknown> | null;
}

export interface ActionResultEvent {
	type: typeof EVENT_TYPES.actionResult;
	action_id: string;
	success: boolean;
	error?: string | null;
	url?: string | null;
	screenshot?: string | null;
}

export interface ConfirmationRequiredEvent {
	type: typeof EVENT_TYPES.confirmationRequired;
	action_id: string;
	name: string;
	args?: Record<string, unknown> | null;
	explanation?: string | null;
}

export interface ConfirmationResultEvent {
	type: typeof EVENT_TYPES.confirmationResult;
	action_id: string;
	confirmed?: boolean | null;
}

export interface ThinkingEvent {
	type: typeof EVENT_TYPES.thinking;
	text?: string;
}

export interface SessionVideoEvent {
	type: typeof EVENT_TYPES.sessionVideo;
	video?: string | null;
}

export interface ScreenshotEvent {
	type: typeof EVENT_TYPES.screenshot;
	screenshot?: string | null;
}

export type AgentEvent =
	| MessageEvent
	| StatusEvent
	| SystemEvent
	| ActionEvent
	| ActionResultEvent
	| ConfirmationRequiredEvent
	| ConfirmationResultEvent
	| ThinkingEvent
	| SessionVideoEvent
	| ScreenshotEvent;

export type ClientRequest =
	| {
			type: 'user_message';
			text: string;
	  }
	| {
			type: 'confirmation_response';
			action_id: string;
			confirmed: boolean;
	  };

export interface ConnectionHandlers {
	onOpen?: () => void;
	onClose?: () => void;
	onError?: () => void;
	onMessage?: (payload: AgentEvent) => void;
}
