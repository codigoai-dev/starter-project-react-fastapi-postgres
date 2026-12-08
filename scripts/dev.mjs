// npm run dev: builds the wiring, keeps it current, and runs Vite (scripts) beside the Python server (pages, API).
import { spawn } from 'node:child_process';
import { existsSync, watch } from 'node:fs';
import { python } from './py.mjs';
import { register } from './registry.mjs';

if (!existsSync(python)) { console.error('Run `npm run setup` first.'); process.exit(1); }
const refresh = () => register().catch(e => console.error(e.message));
await refresh();
let timer;
for (const dir of ['core', 'features']) {
  watch(dir, { recursive: true }, () => {
    clearTimeout(timer);
    timer = setTimeout(refresh, 300);
  });
}
const children = [
  spawn(process.execPath, ['node_modules/vite/bin/vite.js', '--logLevel', 'warn'], { stdio: 'inherit' }),
  spawn(python, ['-m', 'uvicorn', 'app.backend.main:app', '--port', process.env.PORT ?? '3000', '--reload', '--reload-dir', 'app',
    '--reload-dir', 'core', '--reload-dir', 'features', '--reload-include', '*.json'],
  { stdio: 'inherit', env: { ...process.env, APP_DEV: '1' } }),
];
const stop = code => { for (const child of children) child.kill(); process.exit(code ?? 0); };
for (const child of children) child.on('exit', stop);
process.on('SIGINT', () => stop(0));
process.on('SIGTERM', () => stop(0));
