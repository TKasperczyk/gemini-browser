#!/usr/bin/env node

import { spawn } from 'node:child_process';
import { mkdir } from 'node:fs/promises';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = dirname(__filename);
const projectRoot = resolve(__dirname, '..');

const args = process.argv.slice(2);

const defaults = {
	template: 'treemap',
	filename: 'analysis.html',
	gzip: true,
	brotli: true,
	open: false
};

const passthrough = [];
const options = { ...defaults };

for (let index = 0; index < args.length; index += 1) {
	const arg = args[index];
	if (!arg || arg === '--') continue;
	const next = args[index + 1];
	if (arg.startsWith('--template=')) {
		options.template = arg.split('=')[1] ?? options.template;
		continue;
	}
	if (arg === '--template' && next) {
		options.template = next;
		index += 1;
		continue;
	}
	if (arg.startsWith('--out=') || arg.startsWith('--output=') || arg.startsWith('--file=')) {
		const [, value] = arg.split('=');
		if (value) options.filename = value;
		continue;
	}
	if ((arg === '--out' || arg === '--output' || arg === '--file') && next) {
		options.filename = next;
		index += 1;
		continue;
	}
	if (arg === '--no-gzip') {
		options.gzip = false;
		continue;
	}
	if (arg === '--gzip') {
		options.gzip = true;
		continue;
	}
	if (arg === '--no-brotli') {
		options.brotli = false;
		continue;
	}
	if (arg === '--brotli') {
		options.brotli = true;
		continue;
	}
	if (arg === '--open') {
		options.open = true;
		continue;
	}
	passthrough.push(arg);
}

const absoluteOutput = resolve(projectRoot, options.filename);
await mkdir(dirname(absoluteOutput), { recursive: true });

if (absoluteOutput.includes(`${projectRoot}/build/`)) {
	console.warn(
		'[analyze] Warning: SvelteKit wipes ./build during each run. Prefer writing reports outside that directory (e.g. --out reports/analysis.html).'
	);
}

const env = {
	...process.env,
	VITE_ANALYZE: 'true',
	VITE_ANALYZE_TEMPLATE: options.template,
	VITE_ANALYZE_FILENAME: absoluteOutput,
	VITE_ANALYZE_OPEN: options.open ? 'true' : 'false',
	VITE_ANALYZE_GZIP: options.gzip ? 'true' : 'false',
	VITE_ANALYZE_BROTLI: options.brotli ? 'true' : 'false'
};

if (!env.NODE_ENV) env.NODE_ENV = 'production';

const packageRunner = process.env.npm_execpath ?? 'pnpm';
const spawnArgs = ['run', 'build'];
if (passthrough.length > 0) {
	spawnArgs.push('--', ...passthrough);
}

const child = spawn(packageRunner, spawnArgs, {
	cwd: projectRoot,
	stdio: 'inherit',
	env
});

child.on('close', (code) => {
	if (code === 0) {
		console.log(`\nBundle analysis written to ${absoluteOutput}`);
		if (options.open) {
			console.log('The report should open automatically; re-run without --open to skip this.');
		}
	} else {
		process.exitCode = code ?? 1;
	}
});
