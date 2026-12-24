/**
 * F6 双形态渲染（前端本地实现）
 *
 * ============================================================
 * ★ 为什么放在前端，而不是调后端 /api/render ★
 * ============================================================
 * 最初是每条消息调一次 `/api/render`。带来三个问题（都实际发生过）：
 *
 * 1. **切换会话会闪空状态**：`messages=[]` 之后要等 getHistory 往返，
 *    再等 N 个 render 请求（一个会话 20 条消息就是 20 个请求），
 *    这期间列表为空，页面渲染出「您好，请问有什么用药方面的问题」空态，
 *    然后消息才出来——用户看到的就是明显闪烁。
 *
 * 2. **格式会退回原始 Markdown**：任意一个 render 请求失败
 *    （实测撞到过智谱 429 限流、网络抖动），那条消息就没有 forms，
 *    模板走 `v-else` 分支显示裸文本，看起来像「格式又变回去了」。
 *
 * 3. **浪费请求**：分段逻辑是纯字符串处理，没有任何 I/O，
 *    放在前端可以零延迟、零失败率地完成。
 *
 * 所以这里把它实现为纯函数，和后端 `app/core/dual_form.py` 保持同一套规则。
 * 两处逻辑必须同步修改——后端那份保留是为了提供 `/api/render` 接口能力
 * （便于未来在服务端做统一输出、或给第三方复用）。
 *
 * 规则与后端一致，也是三级「由粗到细」分段：
 *   ① `##` / `###` 标题  ② `1. **xxx**` 编号列表  ③ 空行分段
 */

import type { DualForm, DualForms, FormBlock, Source } from '@/types'

/** 风险词 -> 展示文案。顺序有意为之：先匹配更具体的说法。 */
const RISK_WORDS: Array<[RegExp, string]> = [
  [/(?<!提)(?<!增)(?<!非)高风险|风险等级[：:=]\s*高/, '高风险'],
  [/中度?风险|风险等级[：:=]\s*中/, '中度风险'],
  [/(?<!降)(?<!非)低风险|风险等级[：:=]\s*低/, '低风险'],
  [/者禁用|禁止合用|(?<!不)存在禁忌/, '存在禁忌风险'],
  [/暂无数据|未检索到.*相互作用/, '暂无数据（不等于安全）'],
]

/** 出现这些词说明必须提示就医 —— 需求要求通俗模式强制展示就医指征 */
const SEEK_DOCTOR_HINTS = [
  '过敏', '呼吸困难', '皮疹', '喉头水肿', '意识不清', '昏迷', '大出血',
  '黑便', '呕血', '心悸', '抽搐', '严重腹痛', '休克', '面部肿胀',
  '胸痛', '胸闷', '呼吸急促', '低血压', '心律失常',
]

function extractRisk(text: string): string {
  for (const [word, label] of RISK_WORDS) {
    if (word.test(text)) return label
  }
  return ''
}

/**
 * 把答案切成「标题 -> 正文」的有序条目。
 *
 * 与后端 `_split_sections` 同样的三级策略。这里不能用一个正则粗暴切：
 * 线上出现过 306 字答案只切出 1 块（编号列表没切开）、
 * 1668 字答案切出 27 块（行内加粗被当标题）两种糟糕情况。
 */
export function splitSections(text: string): Array<{ title: string; body: string }> {
  const src = (text || '').trim()
  if (!src) return []

  // ① 二/三级标题。`(?!#)` 防止把 `####` 的前三个 # 吃掉，
  //    否则四级子标题会顶替三级标题、抢走上一级正文。
  const heads = [...src.matchAll(/^#{2,3}(?!#)\s*(.+?)\s*$/gm)]
  if (heads.length) return splitBy(heads, (m) => m[1])

  // ② 编号列表（要求加粗内容独占一行，避免匹配行内强调）
  const nums = [...src.matchAll(/^[ \t]*\d{1,2}[.、]\s*\*\*(.+?)\*\*\s*$/gm)]
  if (nums.length >= 2) return splitBy(nums, (m) => m[1])

  // ③ 空行分段兜底
  const paras = src.split(/\n\s*\n/).map((p) => p.trim()).filter(Boolean)
  if (paras.length >= 2) {
    return paras.map((p, i) => ({ title: i === 0 ? '概述' : `段${i + 1}`, body: p }))
  }
  return [{ title: '概述', body: src }]
}

function splitBy(
  marks: RegExpMatchArray[],
  titleOf: (m: RegExpMatchArray) => string,
): Array<{ title: string; body: string }> {
  const out: Array<{ title: string; body: string }> = []
  // matchAll 产生的 match 自带 `input`，指向被匹配的原始字符串，
  // 所以不必额外传 text 参数（早先版本用一个模块级变量存原文，
  // 并在函数里访问匹配对象本身，那种写法既绕又容易出错）。
  const src = marks[0].input ?? ''
  const first = marks[0]
  if (first.index !== undefined && first.index > 0) {
    const headText = src.slice(0, first.index).trim()
    if (headText) out.push({ title: '概述', body: headText })
  }
  for (let i = 0; i < marks.length; i++) {
    const m = marks[i]
    const start = (m.index ?? 0) + m[0].length
    const end = i + 1 < marks.length ? marks[i + 1].index ?? src.length : src.length
    const title = (titleOf(m) || '').replace(/[*#\s]/g, '').trim()
    const body = src.slice(start, end).trim()
    if (!title) continue
    // 同名标题合并而非覆盖，否则后段会把前段内容顶掉
    const exist = out.find((x) => x.title === title)
    if (exist) exist.body += '\n' + body
    else out.push({ title, body })
  }
  return out.filter((x) => x.body)
}

/** 截到首句，用于「结论前置」的一句话摘要 */
function clip(text: string, limit = 100): string {
  const t = (text || '').trim()
  if (!t) return ''
  const m = t.match(/^(.+?[。！？\n])/)
  if (m && m[1].length <= limit) return m[1].trim()
  if (t.length <= limit) return t
  return t.slice(0, limit).replace(/[，,、;；]$/, '') + '…'
}

/** 风险等级 -> 色彩语义（前端用于上色） */
export function riskTone(risk: string): 'high' | 'mid' | 'low' | 'unknown' | 'none' {
  if (!risk) return 'none'
  if (/暂无数据|未检索到/.test(risk)) return 'unknown'
  if (/禁忌|严重|高风险/.test(risk)) return 'high'
  if (/中度/.test(risk)) return 'mid'
  if (/低风险/.test(risk)) return 'low'
  return 'mid'
}

/**
 * 把同一份答案渲染为专业 / 通俗两种形态。
 *
 * 纯函数：不读网络、不读 localStorage、不依赖时间，相同入参必然相同输出。
 * 这正是「切换形态不触发重新检索、仅改变渲染层」的实现基础。
 */
export function renderDualForm(
  answer: string,
  sources: Source[] = [],
  riskLevel = '',
): DualForms {
  const text = (answer || '').trim()
  const sections = splitSections(text)
  const risk = riskLevel || extractRisk(text)
  const needDoctor = SEEK_DOCTOR_HINTS.some((h) => text.includes(h))
  const srcs = sources || []

  // 与后端同序。只把明确的结论提到开头，补充信息交由卡片按需展开。
  const lead = sections.find((s) => s.title.includes('结论')) ?? sections[0]
  const hasConclusion = lead?.title.includes('结论')
  const core = lead && !hasConclusion && lead.title !== '概述'
    ? `【${lead.title}】${lead.body}`
    : lead?.body ?? ''
  const ordered = lead ? [lead, ...sections.filter((s) => s !== lead)] : []
  const pro: DualForm = {
    audience: 'pro',
    label: '专业模式',
    headline: (hasConclusion ? '【结论】' : '') + clip(core),
    risk_level: risk,
    blocks: ordered.map(({ title, body }) => ({
      title,
      text: title === '概述' ? body : `【${title}】${body}`,
    })),
    citation: srcs,
    need_doctor: needDoctor,
  }

  const layBlocks: FormBlock[] = ordered.map((s) =>
    s === lead ? { title: '结论', text: core } : { title: s.title, text: s.body },
  )
  layBlocks.push(
    needDoctor
      ? {
          title: '出现以下情况请立即就医',
          text:
            '出现过敏、呼吸困难、皮疹、面部肿胀、胸痛、大出血、意识改变等症状时，' +
            '请立即停药并就医，不要等待症状自行缓解。',
        }
      : {
          title: '什么情况下必须就医',
          text:
            '服药后若出现呼吸困难、面部或咽喉肿胀、全身皮疹、持续呕吐、' +
            '黑便或意识异常，请立即就医。',
        },
  )

  const lay: DualForm = {
    audience: 'lay',
    label: '通俗模式',
    headline: clip(core),
    risk_level: risk,
    blocks: layBlocks,
    citation: [],
    need_doctor: needDoctor,
    doctor_note: buildDoctorNote(risk, srcs, needDoctor),
  }

  return { pro, lay }
}

/** 生成可给医生查看的摘要（需求 F6：通俗模式末尾附此摘要） */
function buildDoctorNote(risk: string, sources: Source[], needDoctor: boolean): string {
  const lines = ['【来自医疗用药查询系统 · 患者自述摘要】']
  if (risk) lines.push(`风险等级：${risk}`)
  const names = [...new Set(sources.map((s) => s.drug).filter(Boolean))]
  if (names.length) lines.push(`涉及药品：${names.join('、')}`)
  lines.push(`数据来源：知识库检索，引用 ${sources.length} 处`)
  lines.push(`就医指征：${needDoctor ? '有' : '无明确指征，但需继续观察'}`)
  lines.push('（本摘要由系统自动生成，最终判断请以临床查体与最新说明书为准）')
  return lines.join('\n')
}
