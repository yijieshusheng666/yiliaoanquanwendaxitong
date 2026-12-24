<script setup lang="ts">
import { onMounted, ref } from 'vue'
import AppIcon from '@/components/AppIcon.vue'

defineProps<{
  action: 'restore' | 'unfavorite'
  subject: string
  busy?: boolean
  error?: string
}>()
defineEmits<{ confirm: []; cancel: [] }>()
const dialog = ref<HTMLDialogElement>()
onMounted(() => dialog.value?.showModal())
</script>

<template>
  <Teleport to="body">
    <dialog
      ref="dialog"
      aria-labelledby="action-title"
      aria-describedby="action-subject action-info"
      :aria-busy="busy"
      @cancel.prevent="!busy && dialog?.close()"
      @click.self="!busy && dialog?.close()"
      @close="$emit('cancel')"
    >
      <div class="confirm-body">
        <h2 id="action-title">{{ action === 'restore' ? '恢复这段会话？' : '取消收藏这条回答？' }}</h2>
        <button type="button" class="close" aria-label="关闭" :disabled="busy" @click="dialog?.close()">
          <AppIcon name="close" :size="16" />
        </button>
        <p id="action-subject">{{ subject }}</p>
        <p id="action-info">
          {{ action === 'restore' ? '将打开这段会话，载入历史消息和引用来源。' : '这条回答将从我的收藏中移除，原会话仍会保留。' }}
        </p>
        <p v-if="error" class="error" role="alert">{{ error }}</p>
        <footer>
          <button type="button" class="btn-ghost" autofocus :disabled="busy" @click="dialog?.close()">
            {{ action === 'restore' ? '取消' : '保留收藏' }}
          </button>
          <button type="button" class="btn-black" :disabled="busy" @click="$emit('confirm')">
            {{ action === 'restore' ? '确认恢复' : busy ? '正在移除…' : '确认取消收藏' }}
          </button>
        </footer>
      </div>
    </dialog>
  </Teleport>
</template>

<style scoped>
dialog {
  width: min(420px, calc(100vw - 32px));
  margin: auto;
  padding: 0;
  border: 1px solid var(--line);
  border-radius: 14px;
  background: var(--surface);
  color: var(--ink);
  box-shadow: 0 20px 64px rgb(0 0 0 / 16%);
  overscroll-behavior: contain;
}
dialog::backdrop { background: rgb(23 23 27 / 38%); }
.confirm-body { padding: 24px; }
h2 { font-size: 17px; padding-right: 26px; }
.close {
  position: absolute;
  top: 14px;
  right: 14px;
  display: grid;
  place-items: center;
  width: 34px;
  height: 34px;
  border: 0;
  border-radius: 6px;
  background: transparent;
  cursor: pointer;
}
.close:hover { background: var(--surface-2); }
p { margin-top: 12px; line-height: 1.7; color: var(--ink-2); }
#action-subject {
  background: var(--canvas-2);
  padding: 10px 12px;
  border-radius: 8px;
  color: var(--ink);
  overflow-wrap: anywhere;
  display: -webkit-box;
  -webkit-line-clamp: 3;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.error { color: var(--danger); }
footer { display: flex; justify-content: flex-end; gap: 10px; margin-top: 22px; }
</style>
