#!/usr/bin/env node
import { readdirSync, statSync, readFileSync } from 'node:fs';
import { join, relative } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = fileURLToPath(new URL('..', import.meta.url));
const SOURCE_DIRS = ['src'];
const functionLiteralPattern =
	/\$derived\s*\(\s*(?:async\s+)?(?:function\b|(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*=>)/g;
const identifierPattern = /\$derived\s*\(\s*([A-Za-z_$][\w$]*)\s*\)/g;

const offenders = [];

for (const dir of SOURCE_DIRS) {
	const absolute = join(ROOT, dir);
	walk(absolute);
}

if (offenders.length > 0) {
	console.error('\nFound invalid $derived usages (use $derived.by for function bodies):');
	for (const { file, line } of offenders) {
		console.error(`  - ${file}:${line}`);
	}
	console.error('\nFix the entries above to unblock the check.');
	process.exit(1);
}

function walk(dir) {
	for (const entry of readdirSync(dir)) {
		const fullPath = join(dir, entry);
		const stats = statSync(fullPath);
		if (stats.isDirectory()) {
			walk(fullPath);
			continue;
		}
		if (!fullPath.endsWith('.svelte') && !fullPath.endsWith('.svelte.ts')) {
			continue;
		}
		const content = readFileSync(fullPath, 'utf8');
		let match;
		while ((match = functionLiteralPattern.exec(content)) !== null) {
			const preceding = content.slice(0, match.index);
			const line = preceding.split('\n').length;
			offenders.push({
				file: relative(ROOT, fullPath),
				line
			});
		}
		while ((match = identifierPattern.exec(content)) !== null) {
			const name = match[1];
			if (!isFunctionIdentifier(content, name)) {
				continue;
			}
			const preceding = content.slice(0, match.index);
			const line = preceding.split('\n').length;
			offenders.push({
				file: relative(ROOT, fullPath),
				line
			});
		}
	}
}

function isFunctionIdentifier(content, name) {
	const funcDecl = new RegExp(`function\\s+${name}\\b`);
	if (funcDecl.test(content)) {
		return true;
	}
	const assignedArrow = new RegExp(
		`(?:const|let|var)\\s+${name}\\s*=\\s*(?:async\\s+)?(?:\\([^)]*\\)|[A-Za-z_$][\\w$]*)\\s*=>`
	);
	if (assignedArrow.test(content)) {
		return true;
	}
	const assignedFunction = new RegExp(
		`(?:const|let|var)\\s+${name}\\s*=\\s*(?:async\\s+)?function\\b`
	);
	return assignedFunction.test(content);
}
