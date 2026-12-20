/**
 * 前后端双形态渲染一致性检查。
 *
 * 背景：为了消除「切换会话闪空状态」和「请求失败导致格式退回裸 Markdown」，
 * 把双形态渲染从前端调接口改成了前端本地实现（utils/dualForm.ts），
 * 后端 app/core/dual_form.py 仍保留（提供 /api/render 接口能力）。
 *
 * 风险：两套实现可能漂移——同一条答案在服务端渲染和在浏览器渲染结果不同，
 * 就会出现「同一条消息两种样子」这种最难解释的问题。
 * 所以这里用同一批输入分别跑：TS 实现（本脚本经 esbuild 转译）
 * 与 Python 实现（对比基准由 scripts/dump_reference.py 产出 JSON）。
 *
 * 用法：
 *   node scripts/check_dual_consistency.mjs
 */
import { execFileSync } from 'node:child_process'
import { readFileSync, writeFileSync, mkdirSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const __dirname = dirname(fileURLToPath(import.meta.url))
const root = join(__dirname, '..')
const feDir = join(root, 'frontend')
const tmp = join(root, 'frontend', '.tmp-check')
mkdirSync(tmp, { recursive: true })

// ---- 测试用例：全部来自线上真实出现过的答案形态 ----
const CASES = {
  numbered: `根据提供的资料，阿司匹林的忌讳人群如下：

1. **对水杨酸类药物过敏者禁用**
   可能引发过敏反应，严重时导致休克 [1, 2]。

2. **活动性消化性溃疡者禁用**
   阿司匹林抑制血小板聚集，增加出血风险 [1, 2]。

3. **儿童及青少年病毒感染时禁用**
   可能诱发瑞氏综合征 [1]。`,

  nested: `根据资料，处理措施如下：

### **一、紧急处理原则**
1. **立即停药**
   发现过量后立即停止服用 [1]。

### **二、针对性处理**
#### **1. 含对乙酰氨基酚的药物**
   - 风险：肝损伤
   - 处理：立即就医

### **三、后续观察**
留意症状变化。`,

  interaction: `## 结论
阿司匹林肠溶片与布洛芬缓释胶囊同服会增加胃肠道出血风险，不建议自行联用。

## 相互作用
两药均抑制胃黏膜保护机制，叠加使消化道出血概率上升。[1]

## 禁忌
胃溃疡活动期、消化道出血史者禁用。

## 特殊人群
妊娠晚期禁用。`,

  plain: `布洛芬属于非甾体抗炎药，建议餐后服用。

避免与其他 NSAIDs 合用。

出现黑便请立即就医。`,
}

// ---- 1. 用 esbuild 的 JS API 把 TS 实现转译成可 import 的 ESM ----
// 不能用 node_modules/.bin/esbuild：Windows 上那是 .cmd 包装脚本，
// 直接 execFileSync 会 ENOENT。走 JS API 跨平台都稳。
const entry = join(feDir, 'src', 'utils', 'dualForm.ts')
const bundle = join(tmp, 'dualForm.bundle.mjs')
const { createRequire } = await import('node:module')
const feRequire = createRequire(join(feDir, 'package.json'))
const esbuild = feRequire('esbuild')
await esbuild.build({
  entryPoints: [entry],
  bundle: true,
  format: 'esm',
  platform: 'node',
  outfile: bundle,
  logLevel: 'silent',
})

// 去掉 `@/types` 的类型导入（esbuild 已处理，但 bundle 里可能留下空 import）
let code = readFileSync(bundle, 'utf8')
code = code.replace(/^import\s*\{[^}]*\}\s*from\s*["']@\/types["'];?$/gm, '')
const modPath = join(tmp, 'dualForm.clean.mjs')
writeFileSync(modPath, code)
const { renderDualForm } = await import(`file://${modPath}`)

// ---- 2. 生成 Python 侧基准 ----
const refFile = join(tmp, 'reference.json')
execFileSync('python', [join(__dirname, 'dump_reference.py'), refFile], {
  stdio: 'pipe',
  cwd: root,
})
const reference = JSON.parse(readFileSync(refFile, 'utf8'))

// ---- 3. 逐项比对 ----
let pass = 0
let fail = 0
const norm = (s) => String(s || '').replace(/\s+/g, ' ').trim()

function cmp(label, a, b) {
  if (norm(a) === norm(b)) {
    pass++
    return true
  }
  fail++
  console.log(`  [不一致] ${label}`)
  console.log(`     前端: ${JSON.stringify(norm(a)).slice(0, 160)}`)
  console.log(`     后端: ${JSON.stringify(norm(b)).slice(0, 160)}`)
  return false
}

console.log('='.repeat(60))
console.log(' 前后端双形态渲染一致性')
console.log('='.repeat(60))

for (const [name, text] of Object.entries(CASES)) {
  const fe = renderDualForm(text, [])
  const be = reference[name]
  if (!be) {
    console.log(`  [跳过] ${name}: 后端无基准`)
    continue
  }
  console.log(`\n--- ${name} ---`)
  cmp(`${name}.pro.headline`, fe.pro.headline, be.pro.headline)
  cmp(`${name}.pro.blocks数`, fe.pro.blocks.length, be.pro.blocks.length)
  cmp(`${name}.lay.headline`, fe.lay.headline, be.lay.headline)
  cmp(`${name}.lay.blocks数`, fe.lay.blocks.length, be.lay.blocks.length)
  cmp(`${name}.lay.need_doctor`, String(fe.lay.need_doctor), String(be.lay.need_doctor))
  cmp(`${name}.risk`, fe.pro.risk_level, be.pro.risk_level)

  // 段落标题序列必须一致（顺序不同也算不一致，因为医生按顺序读）
  const feTitles = fe.pro.blocks.map((b) => b.title).join(' | ')
  const beTitles = be.pro.blocks.map((b) => b.title).join(' | ')
  cmp(`${name}.pro.段落顺序`, feTitles, beTitles)

  // 内容不得丢失
  const feAll = fe.pro.blocks.map((b) => b.text).join(' ')
  const beAll = be.pro.blocks.map((b) => b.text).join(' ')
  cmp(`${name}.pro.内容长度`, String(norm(feAll).length), String(norm(beAll).length))
}

console.log('\n' + '='.repeat(60))
console.log(` 通过 ${pass} 项，失败 ${fail} 项`)
console.log('='.repeat(60))
process.exit(fail ? 1 : 0)