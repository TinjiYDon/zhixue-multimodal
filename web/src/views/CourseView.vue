<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useRoute } from "vue-router";
import {
  askCourse,
  fetchTimeline,
  type AskResponse,
  type TimelineCue,
  type TimelineSlide,
} from "@/api/client";

const route = useRoute();
const courseId = computed(() => String(route.params.id || "demo"));

const question = ref("");
const answer = ref("暂无回答");
const result = ref<AskResponse>();
const token = ref("");
const asking = ref(false);
const loading = ref(false);
const error = ref("");
const apiStatus = ref("");

const cues = ref<TimelineCue[]>([]);
const slides = ref<TimelineSlide[]>([]);
const currentTime = ref(0);
const videoRef = ref<HTMLVideoElement | null>(null);

/** 演示用本地样例；真实上传流可后续接 MinIO URL */
const videoSrc = computed(() => {
  const q = route.query.video;
  if (typeof q === "string" && q) return q;
  return "";
});

const timelineItems = computed(() =>
  cues.value.map((c) => ({
    time: c.t_start,
    end: c.t_end,
    text: c.text,
  })),
);

const currentSubtitle = computed(() => {
  const t = currentTime.value;
  const hit = [...cues.value].reverse().find((c) => c.t_start <= t && t < c.t_end);
  return hit?.text || "暂无字幕";
});

const currentSlide = ref(1);

const activeScene = computed(() => {
  return slides.value.find((s) => s.page === currentSlide.value) || slides.value[0];
});

function play(time: number) {
  currentTime.value = time;
  const slide = [...slides.value].reverse().find((s) => s.t_start <= time);
  currentSlide.value = slide?.page ?? slides.value[0]?.page ?? 1;
  const v = videoRef.value;
  if (v) {
    v.currentTime = time;
    void v.play().catch(() => undefined);
  }
}

function onTimeUpdate() {
  const v = videoRef.value;
  if (!v) return;
  currentTime.value = v.currentTime;
  const slide = [...slides.value].reverse().find((s) => s.t_start <= v.currentTime);
  currentSlide.value = slide?.page ?? slides.value[0]?.page ?? 1;
}

function formatTime(time: number) {
  const m = Math.floor(time / 60);
  const s = Math.floor(time) % 60;
  return `${m}:${s.toString().padStart(2, "0")}`;
}

async function loadTimeline() {
  loading.value = true;
  error.value = "";
  try {
    const tl = await fetchTimeline(courseId.value);
    if (tl.status === "placeholder") {
      apiStatus.value = tl.status;
      cues.value = []; slides.value = [];
      return;
    }
    apiStatus.value = tl.status;
    cues.value = tl.cues || [];
    slides.value = tl.slides || [];
    if (slides.value.length) {
      currentSlide.value = slides.value[0].page;
    }
    if (!cues.value.length) {
      error.value = tl.message || "timeline 仍为空（占位）";
    }
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  } finally {
    loading.value = false;
  }
}

async function ask() {
  if (asking.value || !question.value.trim()) return;
  asking.value = true;
  error.value = "";
  try {
    const res = await askCourse(courseId.value, question.value.trim(), token.value.trim());
    answer.value = res.answer;
    result.value = res;
    question.value = "";
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
    answer.value = "请求失败";
    result.value = undefined;
  } finally {
    asking.value = false;
  }
}

onMounted(() => {
  void loadTimeline();
});
</script>

<template>
  <section>
    <header class="intro"><h1>{{ route.query.title || "课程工作台" }}</h1><p>课堂回看与证据问答</p></header>
    <div class="section-title"><span class="meta">{{ apiStatus === "placeholder" ? "等待课程材料" : cues.length + " 条字幕 · " + slides.length + " 个场景" }}</span>
    <button :disabled="loading" @click="loadTimeline">{{ loading ? "加载中…" : "刷新材料" }}</button></div>
    <p v-if="error" class="err">{{ error }}</p>

    <div class="layout">
      <div class="main">
        <div class="video-box">
          <video v-if="videoSrc"
            ref="videoRef"
            class="player"
            :src="videoSrc"
            controls
            preload="metadata"
            @timeupdate="onTimeUpdate"
          />
        </div>

        <figure v-if="!videoSrc && activeScene?.image_url" class="frame"><img class="scene-img" :src="activeScene.image_url" alt="当前课程关键帧" /><figcaption>第 {{ activeScene.page }} 页 · {{ activeScene.title }}</figcaption></figure>
        <h2>课堂字幕</h2>
        <p>当前时间：{{ formatTime(currentTime) }}</p>
        <div class="subtitle">{{ currentSubtitle }}</div>

        <h2>时间轴</h2>
        <button
          v-for="item in timelineItems"
          :key="item.time + item.text"
          class="timeline-item"
          :class="{ activeTime: item.time <= currentTime && currentTime < item.end }"
          @click="play(item.time)"
        >
          {{ formatTime(item.time) }} - {{ item.text }}
        </button>
        <p v-if="!timelineItems.length" class="hint">
          课程字幕尚未就绪。
        </p>
      </div>

      <div class="side">
        <h2>场景理解</h2>
        <p class="hint">选择场景可查看关键帧及对应讲解。</p>
        <div class="scene-list"><button v-for="slide in slides"
          :key="slide.page"
          class="slide"
          :class="{ active: currentSlide === slide.page }"
          @click="currentSlide = slide.page; play(slide.t_start)"
        >
          <div class="slide-title">第{{ slide.page }}页：{{ slide.title || "(无标题)" }}</div>
          <div v-if="slide.summary" class="slide-summary">{{ slide.summary }}</div>
        </button>
        </div><p v-if="!slides.length" class="hint">暂无场景页</p>

        <div v-if="activeScene" class="scene-detail">
          <h3>当前场景详情</h3>
          <img
            v-if="videoSrc && activeScene.image_url"
            class="scene-img"
            :src="activeScene.image_url"
            alt="关键帧"
          />
          <p v-if="activeScene.ocr_text" class="ocr">
            <strong>画面文字：</strong>{{ activeScene.ocr_text }}
          </p>
          <ul v-if="activeScene.bullets?.length" class="bullets">
            <li v-for="(b, i) in activeScene.bullets" :key="i">{{ b }}</li>
          </ul>
        </div>

        <h2>问答</h2>
        <details><summary>课堂登录令牌</summary><input v-model="token" type="password" autocomplete="off" aria-label="课堂登录令牌" placeholder="需要登录时输入，仅本页使用" /></details>
        <input aria-label="课堂问题" v-model="question" placeholder="请输入问题" @keyup.enter="ask" />
        <button :disabled="asking || !question.trim()" class="primary" @click="ask">
          {{ asking ? "思考中..." : "提问" }}
        </button>
        <div class="answer">{{ answer }}</div>
        <p v-if="result?.abstained" class="hint">课堂证据不足</p>
        <p v-if="result?.conflicts?.length" class="hint">讲解与课件存在差异，请对照原文。</p>
        <button class="citation" v-for="e in result?.evidence" :key="e.node_id" @click="play(e.t_start)"><span class="time">{{ formatTime(e.t_start) }} · {{ e.page ? '第 ' + e.page + ' 页' : '课堂字幕' }}</span>{{ e.text }}</button>
        <ul v-if="!result?.evidence?.length" class="sources"><li v-for="s in result?.sources" :key="s">{{ s }}</li></ul>
      </div>
    </div>
  </section>
</template>



