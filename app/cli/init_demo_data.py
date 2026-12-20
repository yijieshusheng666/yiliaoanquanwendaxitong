"""显式初始化演示数据（P1-08：服务启动不再自动生成/覆盖知识库）。

用法：
    python -m app.cli.init_demo_data

演示数据会在 data/ 下写入 DEMO_DATA.json 标记，避免与正式知识库混淆。
"""
from __future__ import annotations

import argparse
import json
import sys
import time

from app.config import DATA_DIR


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="初始化演示数据并构建索引")
    parser.add_argument("--skip-index", action="store_true", help="只生成演示数据，不构建索引")
    args = parser.parse_args(argv)

    from app.data.generate_data import main as gen_data

    gen_data()
    marker = DATA_DIR / "DEMO_DATA.json"
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text(json.dumps({
        "demo": True,
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "note": "演示数据，仅用于本地演示与评测，不得作为正式临床知识库发布",
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[demo] 演示数据已生成并标记: {marker}")

    if not args.skip_index:
        from app.core.retrieval import build_index
        try:
            n = build_index(force=True)
        except RuntimeError as exc:
            print(f"[demo] 索引构建失败：{exc}", file=sys.stderr)
            return 1
        print(f"[demo] 向量索引构建完成：{n} 个分块")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
