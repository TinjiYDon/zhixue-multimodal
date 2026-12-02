import test from 'node:test';
import assert from 'node:assert/strict';
import { frameTool } from '../frame.js';
import { createPanel, frameURL } from '../panel.js';

test('frame output uses host image attachment plus overlapping captions', async () => {
  let saved;
  const image = {attachmentId:'123', mediaType:'image/png', bytes:3, width:1, height:1};
  const tool = frameTool('http://localhost:8000', async () => ({
    slides:[{ page:1, image_url:'/static/page.png', t_start:2, t_end:4 }],
    cues:[{t_start:1,t_end:3,text:'相关'}, {t_start:5,t_end:7,text:'其他'}]
  }), () => ({saveImage: async input => { saved = input; return image; }}),
  async () => new Response('png', {headers:{'Content-Type':'image/png'}}));
  const value = await tool.execute({course_id:'course',page:1});
  assert.equal(saved.data.toString(),'png');
  assert.deepEqual(tool.output.render({},value)[1],{type:'image',attachment:image});
  assert.equal(JSON.parse(value.dataJSON).cues.length,1);
  assert.equal(frameURL('http://localhost:8000','https://outside.invalid/static/a.png'),undefined);
  await assert.rejects(tool.execute({course_id:'course',page:3}),/关键帧/);
});

test('a panel URL serves an escaped per-result page and rejects unrelated paths', async () => {
  const panel = createPanel('http://localhost:8000');
  try {
    const url = await panel.publish('图里有什么？',{course_id:'x',answer:'<script>x</script>',evidence:[{text:'课堂引用',page:5,t_start:120,t_end:138}]});
    const response = await fetch(url);
    const html = await response.text();
    assert.match(html,/2:00–2:18 · 第 5 页/);
    assert.match(html,/&lt;script&gt;/);
    assert.doesNotMatch(html,/<script>/);
    assert.equal(response.headers.get('cache-control'),'no-store');
    assert.equal((await fetch(new URL('/other',url))).status,404);
  } finally {panel.close();}
});
