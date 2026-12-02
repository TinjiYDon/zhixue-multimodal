import assert from 'node:assert/strict';
import { mkdtemp, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { createImporter } from '../importer.js';
import { createPanel } from '../panel.js';

test('an import link follows progress into a seekable course', async () => {
  const temp = await mkdtemp(path.join(tmpdir(), 'zhixue-playback-'));
  const file = path.join(temp, 'lecture.mp4');
  const media = Buffer.from('0123456789');
  await writeFile(file, media);
  const panel = createPanel('http://127.0.0.1:1');
  let status = 'running';
  const job = {
    id: 'job',
    status: async () => ({ job_id:'job', status, course_id:'lecture', stage:'正在转写音轨' }),
    timeline: async () => ({
      course_id:'lecture', has_video:true, cues:[{ t_start:6, text:'原文' }], slides:[],
    }),
  };
  try {
    const url = await panel.publishJob(job, async () => {}, async () => ({ file, size:media.length }));
    assert.match(await (await fetch(url)).text(), /正在转写音轨/);
    status = 'done';
    assert.equal(await panel.publishJob(job), url);
    const html = await (await fetch(url)).text();
    assert.match(html, /href="#t=6"/);
    assert.match(html, /<script type="module" src="[^"]+\/player\.js"/);
    const chunk = await fetch(url + '/video', {headers:{ Range:'bytes=2-5' }});
    assert.equal(chunk.status, 206);
    assert.equal(chunk.headers.get('content-range'),'bytes 2-5/10');
    assert.equal(await chunk.text(),'2345');
    assert.equal((await fetch(url + '/video', {headers:{ Range:'bytes=10-' }})).status, 416);
  } finally {
    panel.close();
    await rm(temp,{recursive:true,force:true});
  }
});

test('a failed import remains visible after reopening the course library', async () => {
  const temp = await mkdtemp(path.join(tmpdir(), 'zhixue-import-'));
  const file = path.join(temp,'sample.mp4');
  await writeFile(file,'fixture');
  const config = {coursesDir:temp,python:path.join(temp,'missing-interpreter')};
  try {
    const importer = createImporter(config);
    const job = await importer.start({source:file});
    const result = await importer.status(job.job_id,5000);
    assert.equal(result.status,'failed');
    assert.match(result.error,/Python/);
    assert.deepEqual(await createImporter(config).status(job.job_id),result);
  } finally {
    await rm(temp,{recursive:true,force:true});
  }
});
