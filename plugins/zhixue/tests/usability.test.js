import assert from 'node:assert/strict';
import test from 'node:test';
import { mkdtemp, mkdir, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { createTools } from '../index.js';
import { createPanel } from '../panel.js';

test('long timelines retain all evidence in the panel and accept a bounded model query', async () => {
  const root = await mkdtemp(path.join(tmpdir(), 'zhixue-timeline-'));
  const directory = path.join(root, 'course');
  await mkdir(directory);
  const cues = Array.from({ length: 60 }, (_, i) => ({
    t_start: i * 15, t_end: i * 15 + 10,
    text: i === 35 ? '用卷积核提取图像特征' : '老师在这里继续讲解其他内容 ' + i,
  }));
  const slides = cues.map(({ t_start, text }, i) => ({ page: i + 1, t_start, summary: text }));
  await writeFile(path.join(directory, 'course.json'), JSON.stringify({
    id: 'course', title: '合成测试课程', duration_sec: 900, cues, slides,
  }));
  const panel = createPanel('http://127.0.0.1:8000');
  try {
    const tools = createTools({ coursesDir: root }, () => { throw new Error('unexpected network'); }, { panel });
    const args = { course_id: 'course' };
    const timeline = await tools[1].execute(args);
    const rendered = JSON.parse(tools[1].output.render(args, timeline)[0].text.split('\n')[0]);
    assert.equal(rendered.cue_count, 60);
    assert.ok(rendered.cues.length <= 8);
    assert.match(await (await fetch(timeline.panelURL)).text(), /其他内容 59/);
    const subset = JSON.parse((await tools[1].execute({ ...args, start_sec: 527, end_sec: 535 })).dataJSON);
    assert.equal(subset.cues.length, 1);
    assert.equal(subset.slides[0].page, 36);
    await assert.rejects(tools[1].execute({ ...args, start_sec: 10, end_sec: 5 }), /时间范围/);
    const answer = JSON.parse((await tools[2].execute({ ...args, question: '请问老师在哪里提到卷积核？' })).dataJSON);
    assert.equal(answer.evidence[0].t_start, 525);
    assert.equal(answer.evidence.length, 1);
  } finally { panel.close(); }
});
