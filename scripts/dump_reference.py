"""导出后端双形态渲染基准，供前后端一致性检查使用。

配套脚本：scripts/check_dual_consistency.mjs
前端改成本地渲染后，必须保证与后端 app/core/dual_form.py 的结果一致，
否则同一条答案会出现「服务端渲染一个样、浏览器渲染另一个样」。
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.dual_form import render_dual_form  # noqa: E402

# 与 check_dual_consistency.mjs 的 CASES 保持一致（键名、内容）
CASES = {
    "numbered": """根据提供的资料，阿司匹林的忌讳人群如下：

1. **对水杨酸类药物过敏者禁用**
   可能引发过敏反应，严重时导致休克 [1, 2]。

2. **活动性消化性溃疡者禁用**
   阿司匹林抑制血小板聚集，增加出血风险 [1, 2]。

3. **儿童及青少年病毒感染时禁用**
   可能诱发瑞氏综合征 [1]。""",
    "nested": """根据资料，处理措施如下：

### **一、紧急处理原则**
1. **立即停药**
   发现过量后立即停止服用 [1]。

### **二、针对性处理**
#### **1. 含对乙酰氨基酚的药物**
   - 风险：肝损伤
   - 处理：立即就医

### **三、后续观察**
留意症状变化。""",
    "interaction": """## 结论
阿司匹林肠溶片与布洛芬缓释胶囊同服会增加胃肠道出血风险，不建议自行联用。

## 相互作用
两药均抑制胃黏膜保护机制，叠加使消化道出血概率上升。[1]

## 禁忌
胃溃疡活动期、消化道出血史者禁用。

## 特殊人群
妊娠晚期禁用。""",
    "plain": """布洛芬属于非甾体抗炎药，建议餐后服用。

避免与其他 NSAIDs 合用。

出现黑便请立即就医。""",
}


def main() -> int:
    out_path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("reference.json")
    result = {}
    for name, text in CASES.items():
        result[name] = render_dual_form(text, [])
    out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2),
                        encoding="utf-8")
    print(f"已导出 {len(result)} 个基准 -> {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())