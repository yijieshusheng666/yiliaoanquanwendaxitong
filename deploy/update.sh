#!/usr/bin/env bash
# 一体化更新：解压新包 + 运行部署。
#
# ★ 为什么要单独写这个 ★
# 手工更新时通常是：
#     tar -xzf new.tar.gz -C /opt/medsafe && bash deploy/deploy.sh
# 但 **tar 覆盖解压不会删除包里已不存在的文件**。而 vite 产物带内容哈希
# （index-XXXX.js、ChatView-YYYY.js），每次构建都是新文件名——
# 于是 dist 会逐次堆积历代产物。实测部署 3 次后堆到 31 个资源文件。
#
# 后果：既浪费磁盘，也让「线上跑的是哪一版」变得难以确认。
# 所以这里在解压前显式清掉构建产物目录（只清 dist/__pycache__，
# 保留 .env、.venv、outputs、index 这些不能删的东西）。
#
# 用法：
#   bash deploy/update.sh /tmp/medsafe-20261012-143147.tar.gz
set -euo pipefail
# 失败时打印行号与出错命令，别再出现「脚本静默停在某步、看不出原因」的情况。
# 实测踩过：脚本在解压那步之前就停了，dist 被清空却没重新部署，
# 而日志里只有前面几行输出，完全看不出是哪一步断的。
trap 'rc=$?; echo ""; echo "[update.sh] 第 $LINENO 行失败（退出码 $rc）: $BASH_COMMAND" >&2; exit $rc' ERR
[ "$(id -u)" -eq 0 ] || { echo "请用 root：sudo bash deploy/update.sh <包路径>"; exit 1; }

PKG="${1:-}"
APP_DIR=/opt/medsafe
[ -n "$PKG" ] || { echo "用法: bash deploy/update.sh <包路径>"; exit 1; }
[ -f "$PKG" ] || { echo "包不存在: $PKG"; exit 1; }

echo "=== 1/4 清理旧构建产物 ==="
# 只删构建产物；.env / .venv / outputs / index 绝不能动
for d in frontend/dist app/__pycache__ scripts/__pycache__ tests/__pycache__; do
  if [ -d "${APP_DIR}/${d}" ]; then
    n=$(find "${APP_DIR}/${d}" -type f | wc -l | tr -d ' ')
    rm -rf "${APP_DIR:?}/${d:?}"
    echo "  已清 ${d}（${n} 个文件）"
  fi
done
# 注意：这行必须在清空 dist 之后执行，且不能因目录不存在而中断。
# set -e 下 `ls 不存在的目录` 返回非零，会让整个脚本静默退出——
# 实测踩过：加了这行后脚本在第 2 步就停了，dist 被清空却没重新部署。
BEFORE=0
if [ -d "${APP_DIR}/frontend/dist/assets" ]; then
  BEFORE=$(ls "${APP_DIR}/frontend/dist/assets" 2>/dev/null | wc -l | tr -d ' ')
fi

echo "=== 2/4 解压新版本 ==="
tar -xzf "$PKG" -C "$APP_DIR"

# 保险：上一步刚清空过 dist，若解压后仍为空说明包里没有前端产物。
# 不拦住的话，服务会正常起来但页面 404 —— 看起来像"部署成功"实则前端没了。
if [ ! -f "${APP_DIR}/frontend/dist/index.html" ]; then
  echo "  [错误] 解压后仍无 frontend/dist/index.html"
  echo "  请确认打包时本地 dist 存在（先在本地执行 npm run build）"
  exit 1
fi
echo "  前端产物就位"

echo "=== 3/4 运行部署 ==="
cd "$APP_DIR"
bash deploy/deploy.sh

echo "=== 4/4 清理核对 ==="
AFTER=0
if [ -d "${APP_DIR}/frontend/dist/assets" ]; then
  AFTER=$(ls "${APP_DIR}/frontend/dist/assets" 2>/dev/null | wc -l | tr -d ' ')
fi
echo "  dist 资源数：${BEFORE} -> ${AFTER}"
# 阈值要按实际产物构成定：加入自研图标后，正常就有 29 个左右
# （约 14 个 JS/CSS + 15 个图标 PNG）。阈值低于这个会持续误报。
if [ "${AFTER:-0}" -gt 40 ]; then
  echo "  [警告] 资源数明显偏多，可能有历史产物堆积，请检查"
elif [ "${AFTER:-0}" -eq 0 ]; then
  echo "  [警告] dist 为空，前端将无法访问"
fi
rm -f "$PKG"
echo "  已清理上传的安装包"
echo
echo "完成。访问 http://<服务器IP>:8090/"
echo "提示：浏览器可能缓存了旧 JS，请 Ctrl+F5 强制刷新。"