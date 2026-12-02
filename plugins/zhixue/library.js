import { mkdir, readdir, readFile, realpath, stat } from 'node:fs/promises';
import path from 'node:path';
import { defaultDirectory } from './importer.js';

const formats = { '.png':'image/png', '.jpg':'image/jpeg', '.jpeg':'image/jpeg', '.webp':'image/webp', '.gif':'image/gif' };


async function child(root, name) {
  const resolved = await realpath(path.join(root, name));
  if (path.dirname(resolved) !== root) throw new Error('课程文件必须位于课程目录中');
  return resolved;
}

function keywords(text) {
  const words = new Set();
  for (const m of text.normalize('NFKC').toLowerCase().matchAll(/[\p{Script=Han}]+|[a-z0-9]+/gu)) {
    const word = m[0];
    if (!/^\p{Script=Han}/u.test(word) || word.length === 1) words.add(word);
    else for (let i=1; i<word.length; i++) words.add(word.slice(i-1,i+1));
  }
  return words;
}

const questionFillers = /请问|请你|请帮我|能否|可以|老师|講師|讲师|在哪[里裡]?|什么地方|怎么|怎麼|如何|什么|什麼|哪些|了什么|有没有|有沒有|告诉我|告訴我|这[门节]课|這[門節]課|视频中|影片中|时间戳|時間戳|请给出|請給出|原文/g;

function findEvidence(course, question) {
  const query = question.replace(questionFillers, ' ').trim();
  const terms = [...keywords(query || question)];
  const candidates = course.cues.map((cue, i) => ({
    ...cue,
    node_id: 'cue-' + i,
    modality: 'asr',
    page: course.slides.find(s => cue.t_start < (s.t_end ?? Infinity) && cue.t_end > s.t_start)?.page ?? null,
  }));
  for (const slide of course.slides) {
    // Generated scene summaries already come from these same subtitles.
    const text = [slide.ocr_text, course.cues.length ? '' : slide.summary].filter(Boolean).join(' · ');
    if (!text) continue;
    candidates.push({
      node_id: 'slide-' + slide.page, modality: 'slide', text, page: slide.page,
      t_start: slide.t_start, t_end: slide.t_end ?? slide.t_start,
    });
  }
  const indexed = candidates.map(e => ({ evidence: e, words: keywords(e.text) }));
  const weights = terms.map(term => {
    const count = indexed.filter(({ words }) => words.has(term)).length;
    return 1 + Math.log((indexed.length + 1) / (count + 1));
  });
  const total = weights.reduce((a, b) => a + b, 0);
  const ranked = indexed.flatMap(({ evidence, words }) => {
    const matches = terms.filter(term => words.has(term));
    if (!matches.length) return [];
    const score = terms.reduce((sum, term, i) => sum + (words.has(term) ? weights[i] : 0), 0) / total;
    if (terms.length >= 4 && score < 0.16 && matches.length === 1) return [];
    return [{ ...evidence, score }];
  }).sort((a, b) => b.score - a.score || a.t_start - b.t_start);
  const pagesWithImages = new Set(course.slides.filter(slide => slide.image).map(slide => slide.page));
  const evidence = ranked.slice(0, 5).map(e => ({ ...e, has_image: pagesWithImages.has(e.page) }));
  return {
    course_id: course.id, course_title: course.title, has_video: Boolean(course.video), retrieval: 'local_keyword', evidence,
    sources: evidence.map(e => e.text), abstained: !evidence.length,
    answer: evidence[0]?.text ?? '本地课程材料未检索到相关证据。请用课程中出现的术语重试。',
  };
}

export function createLibrary(directory = defaultDirectory) {
  async function catalog() {
    await mkdir(directory, {recursive:true});
    const root = await realpath(directory);
    const courses = new Map();
    for (const entry of await readdir(root,{withFileTypes:true})) {
      if (!entry.isDirectory() || entry.name.startsWith('.')) continue;
      const dir = await child(root,entry.name);
      const course = JSON.parse(await readFile(await child(dir,'course.json'),'utf8'));
      if (!course.id || !course.title || !Array.isArray(course.slides) || !Array.isArray(course.cues) || courses.has(course.id))
        throw new Error('课程清单无效或 ID 重复：' + entry.name);
      courses.set(course.id, {course,dir});
    }
    return courses;
  }
  async function get(id) {
    const item = (await catalog()).get(id);
    if (!item) throw new Error('未找到本地课程：' + id);
    return item;
  }
  return {
    async list() {return [...(await catalog()).values()].map(({course:{id,title}})=>({id,title}));},
    async timeline(id) {
      const {course} = await get(id);
      return {course_id:id,course_title:course.title,has_video:Boolean(course.video),status:'ok',duration_sec:course.duration_sec,cues:course.cues,
        slides:course.slides.map(({image,image_url,...slide})=>({...slide,has_image:Boolean(image)}))};
    },
    async ask(id, question) {return findEvidence((await get(id)).course,question);},
    async video(id) {
      const { course, dir } = await get(id);
      if (course.video !== 'lecture.mp4') throw new Error('本课程未保存可播放视频');
      const file = await child(dir, course.video);
      const info = await stat(file);
      if (!info.isFile() || !info.size) throw new Error('课程视频不可用');
      return { file, size: info.size };
    },
    async image(id, page) {
      const {course,dir} = await get(id);
      const filename = course.slides.find(s => s.page === page)?.image;
      if (!filename || !/^[\w.-]+$/.test(filename)) throw new Error('该页没有本地关键帧');
      const mediaType = formats[path.extname(filename).toLowerCase()];
      const file = await child(dir,filename);
      if (!mediaType || (await stat(file)).size > 8*1024*1024) throw new Error('关键帧格式或大小不受支持');
      return {data:await readFile(file), mediaType};
    }
  };
}
