// Runs Python from the project's own .venv. `npm run setup` creates it and installs requirements.txt.
import { spawnSync } from 'node:child_process';
import { existsSync } from 'node:fs';
import { pathToFileURL } from 'node:url';

export const python = process.platform === 'win32' ? '.venv\\Scripts\\python.exe' : '.venv/bin/python';

const run = (command, args) => {
  const { status, error } = spawnSync(command, args, { stdio: 'inherit' });
  if (status !== 0) process.exit(status ?? (console.error(error?.message), 1));
};

if (import.meta.url === pathToFileURL(process.argv[1]).href) {
  const args = process.argv.slice(2);
  if (args[0] === '--setup') {
    if (!existsSync(python)) run(process.platform === 'win32' ? 'python' : 'python3', ['-m', 'venv', '.venv']);
    run(python, ['-m', 'pip', 'install', '-q', '-r', 'requirements.txt']);
  } else {
    if (!existsSync(python)) { console.error('Run `npm run setup` first.'); process.exit(1); }
    run(python, args);
  }
}
