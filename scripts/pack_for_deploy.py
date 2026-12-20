#!/usr/bin/env python3
"""本地裁剪打包：把部署必需文件打成一个小包，排除占空间的大文件。

背景（实测体积，见README）：
  models/bge-reranker-base     1.1G  → 排除（config.py 默认 RERANK_ENABLED=0，可透明降级）
  frontend/node_modules        147M  → 排除（本地已构建 dist，服务器不需要 Node）
  models/.../pytorch_model.bin  92M  → 排除（与 model.safetensors 二选一即可）
  D:/medsafe_index              47M  → 必须带上（config.py 的 INDEX_ROOT 默认指向项目外）

产出：deploy/medsafe-<时间戳>.tar.gz
用法：python scripts/pack_for_deploy.py
"""
from __future__ import annotations

import os
import sys
import tarfile
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
DEPLOY_DIR = BASE / "deploy"
# 向量索引在项目外（D:/medsafe_index），这是最容易漏掉的一项
INDEX_SRC = Path(os.getenv("INDEX_SRC", "D:/medsafe_index"))

# 整个目录不要
EXCLUDE_DIRS = {
    "node_modules", "__pycache__", ".git", ".pytest_cache", ".idea", ".vscode",
    "bge-reranker-base",  # 1.1G，默认关闭
    # Chroma 构建索引时的临时目录，与正式目录内容重复（各约 23M），只发正式目录
    ".tmp_chroma_v1", "chroma_v1.tmp",
    "_probe",  # 索引就绪探测留下的空壳，无用
}
EXCLUDE_SUFFIX = {".pyc", ".pyo", ".log"}
# 单文件不要
EXCLUDE_FILES = {"pytorch_model.bin", ".DS_Store"}
# 前端只发构建产物，不发源码
FRONTEND_ONLY_DIST = True


def human(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.1f}{unit}"
        n /= 1024
    return f"{n:.1f}TB"


def add(tar: tarfile.TarFile, src: Path, arc: str) -> int:
    """加入单个文件，返回原始字节数。"""
    if not src.is_file():
        print(f"  [跳过] 不存在: {src}")
        return 0
    tar.add(src, arcname=arc)
    size = src.stat().st_size
    print(f"  [加入] {human(size):>9}  {arc}")
    return size


def add_tree(tar: tarfile.TarFile, src_dir: Path, arc_prefix: str) -> int:
    """递归加入目录，应用排除规则。"""
    if not src_dir.is_dir():
        print(f"  [跳过] 目录不存在: {src_dir}")
        return 0
    total = 0
    for root, dirs, files in os.walk(src_dir):
        dirs[:] = [d for d in dirs if d not in EXCLUDE_DIRS]
        for f in sorted(files):
            if f in EXCLUDE_FILES or Path(f).suffix in EXCLUDE_SUFFIX:
                continue
            p = Path(root) / f
            arc = f"{arc_prefix}/{p.relative_to(src_dir).as_posix()}"
            total += add(tar, p, arc)
    return total


def main() -> int:
    DEPLOY_DIR.mkdir(exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    out = DEPLOY_DIR / f"medsafe-{stamp}.tar.gz"

    # tar 打开后用 "w|gz" 流式写，避免在内存里缓存 150M
    with tarfile.open(str(out), "w:gz", compresslevel=6) as tar:
        total = 0
        print("打包后端代码...")
        total += add_tree(tar, BASE / "app", "app")
        total += add_tree(tar, BASE / "scripts", "scripts")
        total += add_tree(tar, BASE / "tests", "tests")
        for f in ("requirements.txt", "run.py", "README.md", "docker-compose.yml"):
            total += add(tar, BASE / f, f)

        print("\n打包前端构建产物（不含 node_modules）...")
        dist = BASE / "frontend" / "dist"
        if dist.is_dir():
            total += add_tree(tar, dist, "frontend/dist")
            # 前端不需要源码，但保留 package.json 便于日后在服务器重建
            total += add(tar, BASE / "frontend" / "package.json", "frontend/package.json")
        else:
            print("  [警告] frontend/dist 不存在！需先在本地执行 npm run build")

        print("\n打包知识库数据...")
        total += add_tree(tar, BASE / "data", "data")

        print("\n打包嵌入模型（仅 safetensors）...")
        total += add_tree(tar, BASE / "models" / "bge-small-zh-v1.5", "models/bge-small-zh-v1.5")

        print("\n打包向量索引（项目外目录，最易漏）...")
        if INDEX_SRC.is_dir():
            total += add_tree(tar, INDEX_SRC, "index")
        else:
            print(f"  [警告] 索引目录不存在: {INDEX_SRC}")
            print("         服务器首次启动会自动重建，但 2核2G 上会花数十分钟。")

        print("\n打包部署脚本...")
        # 逐个指定，绝不能 add_tree(DEPLOY_DIR)——那会把本脚本刚生成的 tar.gz
        # 自己也打进包里（递归套娃，每跑一次包就大一圈）
        for f in sorted(DEPLOY_DIR.iterdir()):
            if f.is_file() and f.suffix not in (".gz", ".log"):
                total += add(tar, f, f"deploy/{f.name}")

    packed = out.stat().st_size
    print("\n" + "=" * 52)
    print(f"原始内容合计: {human(total)}")
    print(f"打包产物:     {human(packed)}  ->  {out}")
    print("=" * 52)
    print("\n下一步：")
    print(f"  scp \"{out}\" root@<服务器IP>:/tmp/")
    return 0


if __name__ == "__main__":
    sys.exit(main())