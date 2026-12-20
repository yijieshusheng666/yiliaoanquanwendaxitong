#!/usr/bin/env python3
"""从同机已有应用复用大模型配置，写入 .env。

为什么需要这个脚本（而不是 sed/awk 拼字符串）：
用 shell 的 $'\\n' 拼接多行再 `sed -i '/^LLM_API_KEY=/d'` 删除占位行时，
换行在某些执行环境下会失效，导致 Key 变量整体丢失 ——
表现为「脚本报告已填入，但 .env 里根本没有 LLM_API_KEY 这一行」，
而 config.py 的 ONLINE_MODE 又只看 Key 是否非空，于是静默退化为离线模板模式。

用 Python 逐行处理，行为确定，且不会把密钥打印到日志。
"""
from __future__ import annotations

import re
import shutil
import sys
from pathlib import Path

APP_ENV = Path("/opt/medsafe/.env")
SOURCES = [Path("/opt/campus/backend/.env"), Path("/opt/online-resume/.env")]
# 从这些源里复用（同一个服务商，Key 通用）
WANTED = ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL")

PLACEHOLDER = re.compile(r"粘贴|your|xxx|placeholder|在这里", re.I)


def read_env(path: Path) -> dict[str, str]:
    """读取 .env，返回 {键: 值}。不做 shell 展开（避免注入与转义问题）。"""
    out: dict[str, str] = {}
    if not path.is_file():
        return out
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, _, v = line.partition("=")
        v = v.strip().strip("'\"")
        out[k.strip()] = v
    return out


def main() -> int:
    if not APP_ENV.is_file():
        print(f"  [错误] {APP_ENV} 不存在")
        return 1

    # 先找可用来源
    donor: dict[str, str] = {}
    donor_name = ""
    for src in SOURCES:
        env = read_env(src)
        key = env.get("LLM_API_KEY", "")
        # 长度过滤掉空值；占位符过滤掉模板残留
        if len(key) >= 20 and not PLACEHOLDER.search(key):
            donor, donor_name = env, src
            break

    if not donor:
        print("  [需手工处理] 未找到可复用的 Key，请手工编辑 /opt/medsafe/.env")
        return 1

    print(f"  从 {donor_name} 复用大模型配置")

    # 备份（可能含密钥，权限收紧到 600）
    backup = APP_ENV.with_suffix(".env.bak")
    shutil.copy2(APP_ENV, backup)
    backup.chmod(0o600)
    APP_ENV.chmod(0o600)

    lines = APP_ENV.read_text(encoding="utf-8").splitlines()
    seen: set[str] = set()
    out: list[str] = []

    for line in lines:
        key = line.split("=", 1)[0].strip() if "=" in line else ""
        if key in WANTED:
            if key in seen:
                # 同一键重复出现，跳过后面的，避免歧义
                continue
            val = donor.get(key, "")
            if val:
                out.append(f"{key}={val}")
                seen.add(key)
            # val 为空则整行丢弃，避免留下空值把 ONLINE_MODE 判成 False
            continue
        out.append(line)

    # 源里有、但模板里没有的键，补到末尾
    for key in WANTED:
        if key not in seen and donor.get(key):
            out.append(f"{key}={donor[key]}")
            seen.add(key)

    APP_ENV.write_text("\n".join(out) + "\n", encoding="utf-8")

    # 校验（只报状态，不打印密钥内容）
    final = read_env(APP_ENV)
    missing = [k for k in WANTED if not final.get(k)]
    if "LLM_API_KEY" in missing:
        print("  [失败] LLM_API_KEY 写入后读不回来，请手工检查 .env")
        return 1

    k = final.get("LLM_API_KEY", "")
    print(f"  ✓ LLM_API_KEY 已填入（前 4 位 {k[:4]}***，长度 {len(k)}）")
    print(f"  ✓ LLM_BASE_URL = {final.get('LLM_BASE_URL', '(缺)')}")
    print(f"  ✓ LLM_MODEL    = {final.get('LLM_MODEL', '(缺)')}")
    if len(missing) > 1:
        print(f"  [警告] 仍缺: {missing}")
    return 0


if __name__ == "__main__":
    sys.exit(main())