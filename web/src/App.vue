<script setup lang="ts">
import { RouterLink, RouterView } from "vue-router";
import "./studio.css";
</script>
<template>
<header class="mast"><RouterLink to="/" class="brand"><b>知</b>智学课堂</RouterLink><RouterLink to="/">课程库 ↗</RouterLink></header>
<main class="workspace"><RouterView :key="$route.fullPath" /></main>
</template>
