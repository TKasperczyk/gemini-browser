type ClassDictionary = Record<string, unknown>;

export type ClassValue =
	| string
	| number
	| bigint
	| boolean
	| null
	| undefined
	| ClassDictionary
	| ClassValue[];

export function classList(...values: ClassValue[]): string {
	const tokens: string[] = [];

	const append = (value: ClassValue): void => {
		if (!value) {
			return;
		}
		if (typeof value === 'string' || typeof value === 'number' || typeof value === 'bigint') {
			tokens.push(String(value));
			return;
		}
		if (Array.isArray(value)) {
			for (const entry of value) {
				append(entry);
			}
			return;
		}
		if (typeof value === 'object') {
			const entries = Object.entries(value as ClassDictionary);
			for (const [key, present] of entries) {
				if (present) {
					tokens.push(key);
				}
			}
		}
	};

	for (const entry of values) {
		append(entry);
	}

	return tokens.join(' ');
}
