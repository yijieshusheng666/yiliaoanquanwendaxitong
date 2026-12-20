<script setup lang="ts">
/**
 * 统一图标组件。
 *
 * 为什么不用 Element Plus 自带的 SVG 图标：
 * 本项目有一套自研图标（医疗安全问答图标包），规范要求
 * 实心紫 #7C5CFF 表示「主动作 / 强调」，线性深灰 #2B2B2B 表示「常规功能」，
 * 同一语义在全站只用一个图标。这套分类与视觉一致性是自带库给不了的。
 *
 * 用法：
 *   <AppIcon name="menu" :size="20" />
 *   <AppIcon name="shield" :size="24" color="#fff" />
 *
 * 所有图标由 scripts/prep_icons.py 从设计稿预处理而来：
 * 去水印 → 白底转透明 → 裁主体 → 缩放到 128px（详见该脚本注释）。
 */
import { computed } from 'vue'

// 显式 import每一个图标，不用 import.meta.glob。
//
// ★ 为什么不�� glob ★
// 最初用的是 import.meta.glob('@/assets/icons/*.png', { eager: true })，
// 编译能过、类型检查也过，但产物里**少了 menu 和 clipboard 两个文件**
// （17 个源文件只输出了 15 个）。原因无法从类型上察觉——
// glob 的匹配与 tree-shaking 由 Vite 内部决定，出问题时没有任何报错。
// 而 menu 是手机端唯一的抽屉入口，缺失会直接导致手机上打不开会话列表。
//
// 改成显式 import 后：缺文件会在构建时立刻报错，多一个没用的图标也会被看到。
// 17 个图标一次性写全，比运行时再按需加载更简单，也避免了首屏异步取图。
import menuIcon from '@/assets/icons/menu.png'
import closeIcon from '@/assets/icons/close.png'
import plusIcon from '@/assets/icons/plus.png'
import deleteIcon from '@/assets/icons/delete.png'
import chatLineSquareIcon from '@/assets/icons/chatlinesquare.png'
import chatDotRoundIcon from '@/assets/icons/chatdotround.png'
import userFilledIcon from '@/assets/icons/userfilled.png'
import promotionIcon from '@/assets/icons/promotion.png'
import uploadIcon from '@/assets/icons/upload.png'
import documentIcon from '@/assets/icons/document.png'
import refreshIcon from '@/assets/icons/refresh.png'
import shieldIcon from '@/assets/icons/shield.png'
import bookIcon from '@/assets/icons/book.png'
import zapIcon from '@/assets/icons/zap.png'
import pillIcon from '@/assets/icons/pill.png'
import pregnantIcon from '@/assets/icons/pregnant.png'
import clipboardIcon from '@/assets/icons/clipboard.png'

/** 图标名 -> 资源 URL。键名即素材文件名（不含扩展名），由 prep_icons.py 统一生成。 */
const registry: Record<string, string> = {
  menu: menuIcon,
  close: closeIcon,
  plus: plusIcon,
  delete: deleteIcon,
  chatlinesquare: chatLineSquareIcon,
  chatdotround: chatDotRoundIcon,
  userfilled: userFilledIcon,
  promotion: promotionIcon,
  upload: uploadIcon,
  document: documentIcon,
  refresh: refreshIcon,
  shield: shieldIcon,
  book: bookIcon,
  zap: zapIcon,
  pill: pillIcon,
  pregnant: pregnantIcon,
  clipboard: clipboardIcon,
}

const props = withDefaults(
  defineProps<{
    /** 图标名，不带扩展名，如 menu / shield / plus */
    name: string
    /** 边长(px)，默认 18 */
    size?: number | string
    /** 覆盖颜色；留空则用图标自身的紫 / 深灰 */
    color?: string
    /** 无障碍描述；不传则视为装饰性图标，对读屏器隐藏 */
    alt?: string
  }>(),
  { size: 18 },
)

const src = computed(() => {
  const url = registry[props.name]
  if (!url) {
    // 开发期能立刻发现拼错；生产环境只提示，不崩页面
    console.warn(`[AppIcon] 未找到图标: ${props.name}。可用: ${Object.keys(registry).join(', ')}`)
    return ''
  }
  return url
})

const boxStyle = computed(() => {
  const s = typeof props.size === 'number' ? `${props.size}px` : props.size
  return { width: s, height: s, ...(props.color ? { filter: 'none' } : {}) }
})
</script>

<template>
  <img
    v-if="src"
    :src="src"
    class="app-icon"
    :style="boxStyle"
    :alt="alt ?? ''"
    :aria-hidden="alt ? undefined : 'true'"
  />
</template>

<style scoped>
.app-icon {
  display: inline-block;
  vertical-align: middle;
  /* 图标自身已是紫色/深灰，不需要额外着色；这里只做尺寸与对齐 */
  object-fit: contain;
  flex-shrink: 0;
}
</style>