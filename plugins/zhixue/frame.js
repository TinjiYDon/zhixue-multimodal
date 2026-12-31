import { frameURL } from './panel.js';

export function frameTool(base, readTimeline, attachments, fetchImpl, localImage) {
  return {
    name: 'zhixue_frame',
    description: '查看指定课程页的真实关键帧。用于图表、颜色、板书、画面问题；结合图像与所附时间和字幕回答。',
    parameters: { type: 'object', additionalProperties: false, required: ['course_id','page'], properties: {
      course_id: { type:'string' }, page: { type:'integer', minimum:1 }
    } },
    output: {
      schema: { type:'object', properties:{ dataJSON:{type:'string'}, image:{type:'object'} }, required:['dataJSON','image'] },
      render: (_args, value) => [{ type:'text', text:value.dataJSON }, { type:'image', attachment:value.image }]
    },
    async execute({ course_id, page }, exec = {}) {
      if (!course_id?.trim() || course_id.length > 200 || !Number.isSafeInteger(page) || page < 1) throw new Error('请选择有效课程和页码');
      const store = attachments();
      if (!store?.saveImage) throw new Error('当前宿主未启用图片附件服务');
      const timeline = await readTimeline(course_id, exec.signal);
      const slide = timeline.slides?.find(s => s.page === page);
      const url = frameURL(base, slide?.image_url);
      if (timeline.status === 'placeholder' || !(localImage ? slide?.has_image : url)) throw new Error('本页没有可读取的真实关键帧');
      const timeout = AbortSignal.timeout(30000);
      const asset = localImage && await localImage(course_id, page);
      const response = asset ? new Response(asset.data, {headers:{'Content-Type':asset.mediaType}}) : await fetchImpl(url, { redirect:'error', signal:exec.signal ? AbortSignal.any([exec.signal,timeout]) : timeout });
      const mediaType = response.headers.get('content-type')?.split(';')[0];
      if (!response.ok || !['image/png','image/jpeg','image/webp','image/gif'].includes(mediaType)) throw new Error('关键帧不可用');
      const chunks = [];
      let size = 0;
      const limit = Math.min(store.imageLimits?.maxImageBytes ?? Infinity, 8 * 1024 * 1024);
      for await (const chunk of response.body) {
        size += chunk.length;
        if (size > limit) throw new Error('关键帧超过附件大小限制');
        chunks.push(chunk);
      }
      const image = await store.saveImage({ data:Buffer.concat(chunks), mediaType, name:'page-' + page + '.' + mediaType.split('/')[1] });
      const end = slide.t_end ?? timeline.slides.find(s => s.t_start > slide.t_start)?.t_start ?? timeline.duration_sec;
      const cues = (timeline.cues ?? []).filter(c => c.t_end > slide.t_start && c.t_start < end).slice(0, 20);
      return { dataJSON: JSON.stringify({ course_id,page,t_start:slide.t_start,t_end:end,title:slide.title,cues }), image };
    }
  };
}
