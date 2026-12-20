"""正式知识导入命令（P1-08）：统一校验后原子写入 data/texts，不自动重建索引。

用法：
    python -m app.cli.import_knowledge <目录或txt文件> [--replace]
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import List

from app.config import TEXT_DIR
from app.knowledge.validation import validate_knowledge_document


def _atomic_write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(content, encoding="utf-8")
    os.replace(tmp, path)


def import_paths(source: Path, dest_dir: Path = TEXT_DIR) -> int:
    if source.is_file():
        files = [source]
    elif source.is_dir():
        files = sorted(source.glob("*.txt"))
    else:
        print(f"输入不存在：{source}", file=sys.stderr)
        return 1
    if not files:
        print("未找到可导入的 .txt 文件", file=sys.stderr)
        return 1

    errors: List[str] = []
    valid: List[tuple] = []
    for path in files:
        try:
            content = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            errors.append(f"{path.name}: 文件不是 UTF-8 编码")
            continue
        report = validate_knowledge_document(path.stem, content)
        if not report["valid"]:
            errors.append(f"{path.name}: {'；'.join(report['errors'])}")
        else:
            valid.append((path.stem, content))
    if errors:
        # 原子发布：存在任何非法文档时整批不写入，避免半成品被误认为完整导入
        for err in errors:
            print(f"[失败] {err}", file=sys.stderr)
        print("导入中止：请修正上述问题后重试（本次未写入任何文件）", file=sys.stderr)
        return 1

    for name, content in valid:
        _atomic_write(dest_dir / f"{name}.txt", content)
        print(f"[成功] {name}")
    print(f"共导入 {len(valid)} 份文档；索引未自动重建，请由管理员在后台执行重建或运行索引构建命令")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="导入并校验正式知识文档")
    parser.add_argument("source", help="目录或单个 txt 文件")
    args = parser.parse_args(argv)
    return import_paths(Path(args.source))


if __name__ == "__main__":
    raise SystemExit(main())
