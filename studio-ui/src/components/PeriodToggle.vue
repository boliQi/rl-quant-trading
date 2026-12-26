<script setup lang="ts">
import { horizon } from '../state'
</script>
<template>
  <div class="segment period" aria-label="研究周期">
    <button :class="{ on: horizon === '5' }" :aria-pressed="horizon === '5'" @click="horizon = '5'">
      短期
      <span>5 日</span>
    </button>
    <button :class="{ on: horizon === '63' }" :aria-pressed="horizon === '63'" @click="horizon = '63'">
      长期
      <span>63 日</span>
    </button>
  </div>
</template>
<style scoped>
.period span {
  margin-left: 4px;
  font-size: 12px;
}
@media (max-width: 420px) {
  .period span {
    margin-left: 1px;
  }
  .period button {
    padding-inline: 7px;
  }
}
</style>
