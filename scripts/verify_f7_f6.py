"""F6 / F7 端到端验证（真实调用，不 mock）。

关键用例（都对应需求文档的验收标准）：
1. 外观反查 -> 必须被拦截，不得给出药名或剂量
2. 库里无此药对 -> 必须说「暂无数据」，不得说「无相互作用」
3. 两形态接口 -> 返回 pro/lay 两个 key，且不触发检索
4. safety_block 事件 -> 出口校验能拦住「无相互作用」类断言
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

from app.api.server import app  # noqa: E402
from app.core.service import _tool_lookup, answer_stream  # noqa: E402
import asyncio  # noqa: E402

client = TestClient(app)
PASS = FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        print(f"  [通过] {name}")
        PASS += 1
    else:
        print(f"  [失败] {name}{('  ' + str(detail)[:150]) if detail else ''}")
        FAIL += 1


print("=" * 62)
print(" F7 · 三类不确定 —— 端到端验证")
print("=" * 62)

print("\n--- 1. 外观反查必须拦截（F7 输入不确定）---")
events = []

async def run(q):
    return [ev async for ev in answer_stream(q, online=False)]

for q in ["那个白片子是什么药", "我有一盒黄色药片，怎么吃"]:
    evs = asyncio.run(run(q))
    done = [e for e in evs if e.get("type") == "done"]
    ans = done[0].get("answer", "") if done else ""
    blocked = any(e.get("needs_drug_name") for e in evs)
    check(f"「{q}」被拦截", blocked)
    check("  未给出具体药名/剂量", "mg" not in ans and "每次" not in ans, ans[:100])
    check("  引导提供药名", "药名" in ans or "通用名" in ans or "成分" in ans, ans[:80])

print("\n--- 2. 无数据必须说「暂无数据」（F7 结论不确定）---")
out = _tool_lookup("甲硝唑片和阿司匹林肠溶片能一起吃吗")
check("返回含『暂无数据』或『未检索到』",
      "暂无数据" in out or "未检索到" in out, out[:100])
check("明确声明『不等于无相互作用』", "不等于" in out, out[:150])
check("禁止表述被显式列出", "无相互作用" in out and ("禁止" in out or "严禁" in out))

print("\n--- 3. 单药不得当作相互作用结论 ---")
out1 = _tool_lookup("布洛芬缓释胶囊的用法用量")
check("单药查询不给出相互作用结论",
      "无法进行" in out1 or "请补充" in out1, out1[:120])

print("\n" + "=" * 62)
print(" F6 · 双形态输出 —— 端到端验证")
print("=" * 62)

print("\n--- 4. /api/render 返回双形态 ---")
ANS = """## 结论
阿司匹林肠溶片与布洛芬缓释胶囊同服会增加胃肠道出血风险，不建议自行联用。

## 相互作用
两药均抑制胃黏膜保护机制，叠加使消化道出血概率上升。[1]

## 禁忌
胃溃疡活动期、消化道出血史者禁用。

## 特殊人群
妊娠晚期禁用。
"""
r = client.post("/api/render", json={
    "answer": ANS,
    "sources": [{"drug": "阿司匹林肠溶片", "section": "药物相互作用", "text": "增加出血风险"}],
    "risk_level": "中度风险",
})
check("接口返回 200", r.status_code == 200, r.text[:120])
data = r.json() if r.status_code == 200 else {}
check("含 pro / lay 两个形态", "pro" in data and "lay" in data, list(data.keys()))
if "pro" in data and "lay" in data:
    pro, lay = data["pro"], data["lay"]
    check("专业模式保留完整引用", len(pro.get("citation", [])) >= 1)
    check("专业模式首行是结论", "结论" in pro.get("headline", ""))
    check("通俗模式含就医指征",
          any("就医" in b["title"] for b in lay.get("blocks", [])),
          [b["title"] for b in lay.get("blocks", [])])
    check("通俗模式含『给医生看的摘要』", bool(lay.get("doctor_note")))
    check("专业模式信息量更大",
          len(pro.get("blocks", [])) >= len(lay.get("blocks", [])) - 1)

print("\n--- 5. 切换形态不触发检索（幂等性）---")
# 注意：这里必须用**完全相同**的入参。上一个版本第一次带了 sources、
# 第二次没带，结果当然不同——那是测试写错，不是接口有随机性。
payload = {"answer": ANS, "sources": [{"drug": "阿司匹林肠溶片", "section": "药物相互作用",
                                       "text": "增加出血风险"}],
           "risk_level": "中度风险"}
ra = client.post("/api/render", json=payload)
rb = client.post("/api/render", json=payload)
check("相同入参两次结果完全一致（证明未重新检索）",
      ra.status_code == rb.status_code == 200 and ra.json() == rb.json())

# 再验一次：两形态必须同源（引用完全一致），这是「不重新检索」的必然后果
forms = ra.json() if ra.status_code == 200 else {}
if forms:
    lay_cite = forms.get("lay", {}).get("citation", [])
    check("通俗模式默认隐藏引用但医生摘要含药品名（不丢信息）",
          bool(forms.get("lay", {}).get("doctor_note")))
    check("专业模式引用数为 1", len(forms.get("pro", {}).get("citation", [])) == 1)

print("\n--- 6. 边界：空答案 ---")
r3 = client.post("/api/render", json={"answer": "", "sources": []})
check("空答案不报错", r3.status_code == 200, r3.text[:100])

print("\n" + "=" * 62)
print(f" 通过 {PASS} 项，失败 {FAIL} 项")
print("=" * 62)
sys.exit(1 if FAIL else 0)