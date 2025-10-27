import type { PageLoad } from './$types';

const TEMPLATE_PATH = '/config/template_defaults.json';

interface TemplateDefaultsResponse {
	defaultTemplate?: unknown;
}

export const load: PageLoad = async ({ fetch }) => {
	try {
		const response = await fetch(TEMPLATE_PATH, { cache: 'no-store' });
		if (response.ok) {
			const data = (await response.json()) as TemplateDefaultsResponse;
			if (typeof data?.defaultTemplate === 'string' && data.defaultTemplate.trim().length > 0) {
				return {
					defaultTemplate: data.defaultTemplate
				};
			}
		}
	} catch (error) {
		console.warn('Failed to load template defaults from', TEMPLATE_PATH, error);
	}

	return {
		defaultTemplate: null
	};
};
