import { test } from 'node:test';
import assert from 'node:assert/strict';
import http from 'node:http';
import { createTools, apply } from '../index.js';

test('HTTP integration preserves evidence and auth; uses published endpoints', async () => {
  const calls = [];
  const server = http.createServer(async (req, res) => {
    let body = ''; for await (const part of req) body += part;
    calls.push({ url: req.url, token: req.headers.authorization, body });
    res.setHeader('Content-Type', 'application/json');
    res.end(JSON.stringify({ abstained: true, confidence: 0.2, evidence: [{ page: 3, t_start: 12 }], conflicts: [] }));
  });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  process.env.ZHIXUE_TEST_TOKEN = 'test-session';
  try {
    const tools = createTools({ baseURL: `http://127.0.0.1:${server.address().port}`, tokenEnv: 'ZHIXUE_TEST_TOKEN' });
    await tools[0].execute({});
    await tools[1].execute({ course_id: 'a/b' });
    const value = JSON.parse((await tools[2].execute({ course_id: 'abc', question: '课堂结论？' })).dataJSON);
    assert.equal(calls[0].url, '/api/v1/courses');
    assert.equal(calls[1].url, '/api/v1/courses/a%2Fb/timeline');
    assert.equal(calls[2].url, '/api/v1/courses/abc/ask');
    assert.equal(calls[2].token, 'Bearer test-session');
    assert.equal(JSON.parse(calls[2].body).answer_mode, 'ecg');
    assert.equal(value.abstained, true);
    assert.equal(value.evidence[0].page, 3);
  } finally { delete process.env.ZHIXUE_TEST_TOKEN; server.closeAllConnections(); await new Promise(resolve => server.close(resolve)); }
});

test('reject invalid input, missing login, and report HTTP failures', async () => {
  const tools = createTools({ tokenEnv: 'ZHIXUE_TEST_MISSING' }, async () => ({ ok: false, status: 401 }));
  await assert.rejects(tools[2].execute({ course_id: 'a', question: 'q' }), /需要登录/);
  await assert.rejects(tools[2].execute({ course_id: 'a', question: '' }), /question/);
  await assert.rejects(tools[1].execute({}), /Missing/);
  await assert.rejects(tools[0].execute({}), /401/);
  assert.throws(() => createTools({ baseURL: 'file:///tmp' }), /HTTP/);
});

test('host registration exposes six tools and disposal functions', () => {
  const tools = [], effects = [];
  apply({ tools: { register: tool => { tools.push(tool); return () => {}; } }, effect: fn => effects.push(fn()) });
  assert.equal(tools.length, 6);
  assert.ok(effects.every(fn => typeof fn === 'function'));
});
