<script setup lang="ts">
import { ref, onMounted } from "vue";
import { fetchCourses } from "@/api/client";
const courses = ref<Awaited<ReturnType<typeof fetchCourses>>>([]);
const loading = ref(true);
const error = ref("");
async function load() {
  loading.value = true;
  error.value = "";
  try { courses.value = await fetchCourses(); }
  catch { error.value = "课程库暂时无法连接。请确认智学服务已启动。"; }
  finally { loading.value = false; }
}
onMounted(load);
</script>
<template>
<section class="intro"><h1>我的课程</h1><p>打开课程，回看讲解、课件和回答所引用的片段。</p></section>
<div class="section-title"><h2>课程库</h2><button @click="load" :disabled="loading">刷新</button></div>
<p v-if="loading" role="status">正在读取课程…</p>
<p v-else-if="error" role="alert">{{ error }}</p>
<p v-else-if="!courses.length">还没有课程。</p>
<div v-else class="shelf"><RouterLink class="course-card" v-for="c in courses" :key="c.id" :to="{ name:'course',params:{id:c.id},query:{title:c.title} }">
<span class="book" aria-hidden="true">▤</span><h2>{{ c.title }}</h2><span>进入课堂 →</span>
</RouterLink></div>
</template>
