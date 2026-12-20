"""一键启动：启动前只做检查，不自动生成/覆盖知识库（P1-08）。

用法：
  python -m app.cli.init_demo_data          # 首次本地演示：显式生成演示数据并构建索引
  python -m app.cli.import_knowledge <dir>  # 生产：显式导入正式知识
  python run.py                             # 启动 API + 前端开发服务器（需已初始化数据/索引）
  python run.py --api-only                  # 仅启动 FastAPI（前端用 dist 静态产物）
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import threading


def preflight() -> bool:
    """检查配置/数据/索引/模型是否就绪；缺失时报告错误并退出，不自动生成演示数据。"""
    errors = []
    warnings = []

    from app.config import BASE_DIR, ONLINE_MODE, PDF_DIR, TEXT_DIR
    from app.core.index_versioning import index_is_ready

    if not TEXT_DIR.exists() or not list(TEXT_DIR.glob("*.txt")):
        errors.append(
            "知识文档缺失：请先运行 python -m app.cli.init_demo_data（演示数据）"
            "或 python -m app.cli.import_knowledge <目录>（正式知识）")
    if not index_is_ready():
        errors.append(
            "向量索引未就绪：请运行 python -m app.cli.init_demo_data，"
            "或启动后在管理后台显式重建索引")
    demo_marker = BASE_DIR / "data" / "DEMO_DATA.json"
    if demo_marker.exists():
        warnings.append("当前知识库标记为演示数据（data/DEMO_DATA.json），不得作为正式临床知识库发布")
    if not ONLINE_MODE:
        warnings.append("未配置 LLM_API_KEY，将使用离线确定性模板（不支持附件智能分析）")

    for w in warnings:
        print(f"[警告] {w}")
    if errors:
        for e in errors:
            print(f"[错误] {e}", file=sys.stderr)
        return False
    print("[检查] 数据与索引就绪")
    return True


def start_vite():
    """启动 Vue 开发服务器（后台线程）。"""
    from app.config import BASE_DIR
    frontend = BASE_DIR / "frontend"
    if not (frontend / "node_modules").exists():
        print("[3/3] frontend/node_modules 缺失，先执行 npm install ...")
        subprocess.run(["npm", "install"], cwd=frontend, check=True)
    npm = "npm.cmd" if sys.platform == "win32" else "npm"
    print("[3/3] Vue 开发服务器启动中: http://localhost:5173")
    subprocess.run([npm, "run", "dev"], cwd=frontend)


def start_api():
    import uvicorn
    from app.config import API_PORT
    print(f"[3/3] FastAPI 启动中: http://127.0.0.1:{API_PORT}/docs")
    uvicorn.run("app.api.server:app", host="0.0.0.0", port=API_PORT, log_level="info")


def main():
    parser = argparse.ArgumentParser(description="医疗安全问答系统一键启动")
    parser.add_argument("--api-only", action="store_true", help="仅启动 FastAPI（不带前端 dev server）")
    args = parser.parse_args()

    if not preflight():
        sys.exit(1)

    if args.api_only:
        start_api()
    else:
        threading.Thread(target=start_vite, daemon=True).start()
        start_api()


if __name__ == "__main__":
    main()
