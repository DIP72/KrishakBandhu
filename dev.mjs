import { spawn } from 'node:child_process';
import { existsSync } from 'node:fs';
import path from 'node:path';

const root = process.cwd();
const winPython = path.join(root, 'backend', 'venv', 'Scripts', 'python.exe');
const unixPython = path.join(root, 'backend', 'venv', 'bin', 'python');
const pythonBin = existsSync(winPython) ? winPython : existsSync(unixPython) ? unixPython : 'python';

const processes = [
  spawn(pythonBin, ['-m', 'uvicorn', 'app.main:app', '--reload', '--port', '8000'], {
    cwd: path.join(root, 'backend'),
    stdio: 'inherit',
  }),
  spawn(process.platform === 'win32' ? 'npm.cmd' : 'npm', ['run', 'dev'], {
    cwd: path.join(root, 'frontend'),
    stdio: 'inherit',
    shell: process.platform === 'win32',
  }),
];

function shutdown() {
  for (const child of processes) {
    if (!child.killed) child.kill();
  }
  process.exit(0);
}

process.on('SIGINT', shutdown);
process.on('SIGTERM', shutdown);

for (const child of processes) {
  child.on('exit', (code) => {
    if (code && code !== 0) {
      shutdown();
    }
  });
}
