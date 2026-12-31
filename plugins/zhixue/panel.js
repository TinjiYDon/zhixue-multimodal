import http from 'node:http';
import { randomUUID } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { serveVideo } from './video.js';

const escape = value => String(value ?? '').replace(/[&<>"']/g, ch =>
  ({ '&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;' })[ch]);
const time = value => {
  const n = Math.max(0, Math.floor(Number(value) || 0));
  return Math.floor(n / 60) + ':' + String(n % 60).padStart(2, '0');
};

export function frameURL(base, raw) {
  if (!raw) return;
  const url = new URL(raw, base);
  if (url.origin === new URL(base).origin && !url.username && !url.password &&
      /^\/static\/[A-Za-z0-9_./%-]+\.(png|jpe?g|webp|gif)$/i.test(url.pathname) && !url.search && !url.hash) return url;
}

function renderPage(base, question, result, css, localPath) {
  const header = '<header class="mast"><strong class="brand"><b>知</b>智学课堂</strong><span>课堂材料</span></header>';
  const card = (heading, content) => '<section class="paper"><h2>' + escape(heading) + '</h2>' + content + '</section>';
  const playable = localPath && result.has_video;
  const timestamp = seconds => {
    const label = escape(time(seconds));
    return playable && Number.isFinite(seconds) && seconds >= 0
      ? '<a href="#t=' + seconds + '" aria-label="跳转到 ' + label + '">' + label + '</a>'
      : label;
  };
  let content = playable
    ? '<video class="player" data-course-player controls playsinline preload="metadata" tabindex="0" src="' + localPath + '/video"></video><script type="module" src="' + localPath + '/player.js"></script>'
    : '';
  if (result.job_id) {
    const label = {running:'导入中', failed:'导入失败', interrupted:'导入中断'};
    const progress = result.progress;
    content += card(label[result.status] || '任务状态', '<p>' + escape(result.stage || label[result.status]) + '</p>'
      + (progress ? '<p>已提取 ' + escape(progress.frames_done) + ' / ' + escape(progress.frames_total) + ' 张画面</p>' : '')
      + (result.error ? '<p role="alert">' + escape(result.error) + '</p>' : ''));
  } else if (result.answer !== undefined) {
    content += card(result.abstained ? '证据不足' : '课堂回答', '<blockquote>' + escape(result.answer) + '</blockquote>');
    if (result.conflicts?.length) content += card('讲解与课件差异', result.conflicts.map(c => '<p>' + escape(c.description ?? JSON.stringify(c)) + '</p>').join(''));
    const evidence = result.evidence || [];
    const frames = new Set();
    for (const item of evidence) {
      const location = time(item.t_start) + '–' + time(item.t_end) + (item.page ? ' · 第 ' + item.page + ' 页' : '');
      const frame = localPath && item.has_image && !frames.has(item.page)
        ? '<details><summary>查看对应画面</summary><img loading="lazy" alt="引用对应的课堂画面" src="' + escape(localPath + '/frame/' + item.page) + '"></details>'
        : '';
      if (frame) frames.add(item.page);
      const jump = playable ? '<p>回看 ' + timestamp(item.t_start) + '</p>' : '';
      content += card(location, jump + '<p>' + escape(item.text) + '</p>' + frame);
    }
  } else if (result.status === 'placeholder') {
    content = card('等待课堂材料', '课程暂未生成可引用的时间轴。');
  } else {
    const slides = result.slides || [];
    const cues = result.cues || [];
    content += '<nav aria-label="内容导航"><a href="#scenes">课堂画面（' + slides.length + '）</a><a href="#captions">课堂字幕（' + cues.length + '）</a></nav><section id="scenes">';
    content += slides.map(s => {
      const src = localPath && s.has_image ? localPath + '/frame/' + s.page : frameURL(base, s.image_url)?.href;
      return card('第 ' + s.page + ' 页 · ' + time(s.t_start), (src ? '<img loading="lazy" alt="课堂关键帧" src="' + escape(src) + '">' : '') + '<h3>' + escape(s.title) + '</h3><p>' + escape(s.summary || s.ocr_text) + '</p>');
    }).join('');
    content += '</section><section id="captions">' + card('课堂字幕', cues.map(c => '<p><span class="time">' + timestamp(c.t_start) + '</span>' + escape(c.text) + '</p>').join('') || '暂无字幕') + '</section>';
  }
  return '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">' + (result.status === 'running' ? '<meta http-equiv="refresh" content="3">' : '') + '<title>智学 · 课堂证据</title><style>' + css + '</style>' + header + '<main class="workspace compact"><header class="intro"><h1>' + escape(question || (result.job_id ? '视频导入' : '课堂时间轴')) + '</h1>' + (result.course_id ? '<p>课程 ' + escape(result.course_title || result.course_id) + '</p>' : '') + '</header>' + content + '</main></html>';
}

export function createPanel(base) {
  const pages = new Map();
  const jobPaths = new Map();
  const css = readFileSync(new URL('./studio.css', import.meta.url), 'utf8');
  const script = readFileSync(new URL('./player.js', import.meta.url), 'utf8');
  const origin = new URL(base).origin;
  let ready, server;

  async function handle(req, res) {
    const route = req.url?.match(/^(\/classroom\/[a-f0-9-]+)(?:\/(video|player\.js|frame\/(\d+)))?$/);
    const page = pages.get(route?.[1]);
    const allowed = req.method === 'GET' || (req.method === 'HEAD' && route?.[2] === 'video');
    if (!allowed || req.headers.host !== '127.0.0.1:' + server.address().port || !page || page.expires < Date.now()) {
      res.writeHead(404).end();
      return;
    }
    try {
      let result = page.result;
      if (page.job) {
        const status = await page.job.status();
        result = status.status === 'done' ? await page.job.timeline(status.course_id) : status;
      }
      switch (route[2]) {
        case 'video':
          if (!result.has_video || !page.video) break;
          await serveVideo(req, res, await page.video(result.course_id));
          return;
        case 'player.js':
          if (!result.has_video || !page.video) break;
          res.writeHead(200, {'Content-Type':'application/javascript; charset=utf-8','X-Content-Type-Options':'nosniff'}).end(script);
          return;
        case undefined: {
          const localPath = page.image ? route[1] : undefined;
          res.writeHead(200, {
            'Content-Type':'text/html; charset=utf-8', 'Cache-Control':'no-store', 'Referrer-Policy':'no-referrer',
            'Content-Security-Policy': "default-src 'none'; style-src 'unsafe-inline'; img-src 'self' " + origin + "; media-src 'self'; script-src 'self'",
          }).end(renderPage(base, page.question, result, css, localPath));
          return;
        }
        default:
          if (!page.image || !result.course_id) break;
          const asset = await page.image(result.course_id, Number(route[3]));
          res.writeHead(200, {'Content-Type':asset.mediaType,'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'}).end(asset.data);
          return;
      }
    } catch {
      if (res.headersSent) {res.destroy(); return;}
    }
    res.writeHead(404).end();
  }

  function listen() {
    if (!ready) {
      server = http.createServer(handle);
      ready = new Promise((resolve, reject) => {
        server.once('error', reject);
        server.listen(0, '127.0.0.1', () => { server.unref(); resolve(); });
      }).catch(error => { ready = undefined; throw error; });
    }
    return ready;
  }

  function save(path, page) {
    while (pages.size >= 32) {
      const key = pages.keys().next().value;
      const id = pages.get(key).job?.id;
      if (id) jobPaths.delete(id);
      pages.delete(key);
    }
    pages.set(path, { ...page, expires: Date.now() + 3600000 });
    return 'http://127.0.0.1:' + server.address().port + path;
  }

  return {
    async publish(question, result, image, video) {
      await listen();
      return save('/classroom/' + randomUUID(), { question, result, image, video });
    },
    async publishJob(job, image, video) {
      await listen();
      const existing = jobPaths.get(job.id);
      if (existing && pages.get(existing)?.expires > Date.now())
        return 'http://127.0.0.1:' + server.address().port + existing;
      if (existing) pages.delete(existing);
      const path = '/classroom/' + randomUUID();
      const url = save(path, { job, image, video });
      jobPaths.set(job.id, path);
      return url;
    },
    close() { pages.clear(); jobPaths.clear(); server?.close(); }
  };
}

