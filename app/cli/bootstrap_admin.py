"""管理员初始化命令（P1-01）。

用法：
    set ADMIN_BOOTSTRAP_ALLOWED=true   （PowerShell: $env:ADMIN_BOOTSTRAP_ALLOWED="true"）
    python -m app.cli.bootstrap_admin --username admin

安全约束：
- 未显式开启 ADMIN_BOOTSTRAP_ALLOWED=true 时拒绝执行；
- 交互输入并二次确认口令，长度不少于 12 位；
- 已存在管理员时拒绝（不覆盖既有账号）；
- 初始化完成后应立即关闭 ADMIN_BOOTSTRAP_ALLOWED。
"""
from __future__ import annotations

import argparse
import getpass
import os
import sys

from app.core import auth


def _bootstrap_allowed() -> bool:
    return os.getenv("ADMIN_BOOTSTRAP_ALLOWED", "").strip().lower() == "true"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="初始化管理员账号（独立授权命令）")
    parser.add_argument("--username", default=auth.ADMIN_USERNAME)
    args = parser.parse_args(argv)

    if auth.has_admin():
        print("管理员已经初始化，禁止重复创建", file=sys.stderr)
        return 1
    if not _bootstrap_allowed():
        print("未开启管理员初始化权限：请先设置 ADMIN_BOOTSTRAP_ALLOWED=true（初始化后立即关闭）",
              file=sys.stderr)
        return 1

    password = getpass.getpass("管理员密码（至少 12 位）：")
    confirm = getpass.getpass("确认密码：")
    if password != confirm:
        print("两次输入口令不一致", file=sys.stderr)
        return 1
    try:
        auth.bootstrap_admin(args.username, password, allowed=True)
    except (ValueError, PermissionError) as exc:
        print(f"初始化失败：{exc}", file=sys.stderr)
        return 1
    print("管理员初始化成功（请立即关闭 ADMIN_BOOTSTRAP_ALLOWED）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
