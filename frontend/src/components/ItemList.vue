<template>
  <div v-if="items?.length">
    <div class="field-label">{{ label }}</div>
    <ul class="item-list">
      <li v-for="(it, i) in items" :key="i">
        {{ typeof it === 'string' ? it : it.content }}
        <el-tag v-if="it.certainty && it.certainty !== 'explicit'" size="small" :type="CERTAINTY[it.certainty]?.tag"
                effect="plain" class="ml">{{ CERTAINTY[it.certainty]?.label }}</el-tag>
      </li>
    </ul>
  </div>
</template>

<script setup>
import { CERTAINTY } from '../utils/labels'
defineProps({ label: String, items: Array })
</script>

<style scoped>
.ml { margin-left: 6px; }
</style>
