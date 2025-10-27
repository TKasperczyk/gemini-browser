import { classList, type ClassValue } from './classList';

const BASE_PANEL_CLASS = 'rounded-lg border border-[var(--color-border)] bg-[var(--color-panel)]';

export function panelClasses(...classes: ClassValue[]): string {
	return classList(BASE_PANEL_CLASS, ...classes);
}
