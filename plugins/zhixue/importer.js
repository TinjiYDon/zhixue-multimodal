import { spawn } from 'node:child_process';
import { createHash, randomUUID } from 'node:crypto';
import { existsSync } from 'node:fs';
import { mkdir, readFile, realpath, rename, rm, stat, writeFile } from 'node:fs/promises';
import { homedir } from 'node:os';
import path from 'node:path';
import { createInterface } from 'node:readline';
import { fileURLToPath } from 'node:url';

export const defaultDirectory = path.join(homedir(), '.zhixue', 'courses');
const script = fileURLToPath(new URL('./import_video.py', import.meta.url));
const jobPattern = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/;

function python(config) {
  if (config.python || process.env.ZHIXUE_PYTHON) return config.python || process.env.ZHIXUE_PYTHON;
  const suffix = process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python';
  for (const location of [path.join(homedir(), '.zhixue/runtime', suffix),
    path.resolve(path.dirname(script), '../../backend/.venv', suffix)]) {
    if (existsSync(location)) return location;
  }
  return process.platform === 'win32' ? 'python' : 'python3';
}

function runWorker(command, args, update) {
  return new Promise((resolve, reject) => {
    const proc = spawn(command, ['-u', script, ...args], {
      windowsHide: true, stdio: ['ignore','pipe','pipe'], env: { ...process.env, PYTHONUTF8: '1' },
    });
    let error = '';
    createInterface({ input: proc.stdout }).on('line', line => {
      try {
        const event = JSON.parse(line);
        if (typeof event.stage === 'string') update(event);
      } catch { /* Downloader and model libraries may emit their own output. */ }
    });
    proc.stderr.setEncoding('utf8').on('data', text => { error = (error + text).slice(-3000); });
    proc.once('error', err => {
      reject(err.code === 'ENOENT' ? new Error('找不到 Python，请运行 setup.ps1 或配置 python 路径') : err);
    });
    proc.once('close', code => {
      if (code === 0) resolve();
      else reject(new Error((error.trim().split('\n').pop() || '视频处理失败').replace(/https?:\/\/\S+/g, '[链接]')));
    });
  });
}

async function sourceIdentity(source, title) {
  if (/^https?:\/\//i.test(source)) {
    const url = new URL(source);
    if (url.username || url.password) throw new Error('请使用不含账号密码的链接');
    return JSON.stringify([url.href, title]);
  }
  if (!path.isAbsolute(source)) throw new Error('请选择本机可读取的视频文件');
  const file = await realpath(source).catch(() => null);
  const info = file && await stat(file).catch(() => null);
  if (!info?.isFile()) throw new Error('找不到视频文件，请检查附件路径或重新选择文件');
  return JSON.stringify([file, info.size, info.mtimeMs, title]);
}

function waitForProgress(completion, ms, signal) {
  if (!ms || signal?.aborted) return;
  return new Promise(resolve => {
    const finish = () => {
      clearTimeout(timer);
      signal?.removeEventListener('abort', finish);
      resolve();
    };
    const timer = setTimeout(finish, ms);
    signal?.addEventListener('abort', finish, { once: true });
    completion.then(finish);
  });
}

export function createImporter(config) {
  const root = path.resolve(config.coursesDir ?? defaultDirectory);
  const jobDir = path.join(root, '.jobs');
  const jobs = new Map();
  const active = new Map();

  async function save(state) {
    await mkdir(jobDir, { recursive: true });
    const file = path.join(jobDir, state.job_id + '.json');
    const temporary = file + '.' + randomUUID() + '.tmp';
    try {
      await writeFile(temporary, JSON.stringify({ ...state, owner_pid: process.pid }), 'utf8');
      await rename(temporary, file);
    } finally {
      await rm(temporary, { force: true }).catch(() => {});
    }
  }

  return {
    async start({ source, title }) {
      if (typeof source !== 'string' || !source.trim() || source.length > 8192)
        throw new Error('请提供视频附件的绝对文件路径或视频链接');
      if (title !== undefined && (typeof title !== 'string' || title.length > 200))
        throw new Error('课程名称最多 200 字');
      source = source.trim();
      const identity = await sourceIdentity(source, title?.trim() ?? '');
      const key = createHash('sha256').update(identity).digest('hex');
      if (active.has(key)) return { ...active.get(key).state, reused: true };

      const id = randomUUID();
      const staging = path.join(root, '.import-' + id);
      const state = { job_id: id, status: 'running', stage: '准备读取视频' };
      const job = { state };
      jobs.set(id, job);
      active.set(key, job);

      job.completion = (async () => {
        let outcome;
        try {
          await save(state);
          await mkdir(staging, { recursive: true });
          const args = ['--source=' + source, '--output', staging, '--id', id];
          if (config.retainVideo === false) args.push('--skip-video');
          if (title?.trim()) args.push('--title=' + title.trim());
          await runWorker(python(config), args, event => Object.assign(state, event));
          await rename(staging, path.join(root, id));
          outcome = { status: 'done', stage: '课程已就绪', course_id: id };
        } catch (err) {
          await rm(staging, { recursive: true, force: true }).catch(() => {});
          outcome = { status: 'failed', stage: '导入失败', error: err.message };
        }
        await save({ job_id: id, ...outcome }).catch(() => {});
        delete state.progress;
        Object.assign(state, outcome);
        active.delete(key);
      })();
      return { ...state };
    },

    async status(id, waitMs = 0, signal) {
      if (typeof id !== 'string' || !jobPattern.test(id)) throw new Error('任务编号无效');
      const job = jobs.get(id);
      if (job) {
        if (job.state.status === 'running') await waitForProgress(job.completion, waitMs, signal);
        return { ...job.state };
      }
      try {
        await stat(path.join(root, id, 'course.json'));
        return { job_id: id, status: 'done', stage: '课程已就绪', course_id: id };
      } catch (error) { if (error.code !== 'ENOENT') throw error; }
      let stored;
      try { stored = JSON.parse(await readFile(path.join(jobDir, id + '.json'), 'utf8')); }
      catch (error) {
        if (error.code !== 'ENOENT') throw error;
        throw new Error('未找到此任务，请重新导入');
      }
      const { owner_pid, ...state } = stored;
      if (state.status === 'running') {
        try {
          if (Number.isSafeInteger(owner_pid) && owner_pid > 0 && owner_pid !== process.pid) {
            process.kill(owner_pid, 0);
            return state;
          }
        } catch (error) { if (error.code === 'EPERM') return state; }
        return { ...state, status: 'interrupted', stage: '导入进程已退出，请重新提交原视频或链接' };
      }
      return state;
    },
  };
}
