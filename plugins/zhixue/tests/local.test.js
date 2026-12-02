import {fileURLToPath} from 'node:url';
import test from 'node:test';
import assert from 'node:assert/strict';
import { createTools } from '../index.js';
import { createPanel } from '../panel.js';

test('standalone course, evidence, frame and sidebar work with backend transport disabled', async () => {
  const panel = createPanel('http://127.0.0.1:1');
  const attachments = () => ({saveImage: async ({data,mediaType}) => {
    assert.equal(data.readUInt32BE(0),0x89504e47);
    return {attachmentId:'test',mediaType,bytes:data.length};
  }});
  const tools = createTools({coursesDir:fileURLToPath(new URL('./fixtures/',import.meta.url))}, () => {throw Error('unexpected remote request');}, {panel,attachments});
  try {
    const courses = JSON.parse((await tools[0].execute({})).dataJSON);
    const args = {course_id:courses[0].id};
    const timeline = await tools[1].execute(args);
    const html = await (await fetch(timeline.panelURL)).text();
    const src = html.match(/<img[^>]+src="([^"]+)"/)[1];
    const img = await fetch(new URL(src,timeline.panelURL));
    assert.equal(img.headers.get('content-type'),'image/png');
    assert.ok((await img.arrayBuffer()).byteLength > 200);
    const cited = await tools[2].execute({...args,question:'椭圆轨道'});
    const answer = JSON.parse(cited.dataJSON);
    const evidenceHTML = await (await fetch(cited.panelURL)).text();
    assert.match(evidenceHTML, /查看对应画面/);
    const citedFrame = evidenceHTML.match(/<img[^>]+src="([^"]+)"/)[1];
    assert.equal((await fetch(new URL(citedFrame, cited.panelURL))).headers.get('content-type'),'image/png');
    assert.ok(answer.evidence.length && !answer.abstained);
    assert.ok(JSON.parse((await tools[2].execute({...args,question:'拓扑同胚'})).dataJSON).abstained);
    const frame = await tools[3].execute({...args,page:1});
    assert.equal(tools[3].output.render(args,frame)[1].type,'image');
    await assert.rejects(tools[1].execute({course_id:'missing'}),/未找到/);
  } finally {panel.close();}
});
