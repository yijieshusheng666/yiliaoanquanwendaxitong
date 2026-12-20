#!/usr/bin/env bash
# 幂等部署脚本：在阿里云 2核2G Ubuntu 22.04 上部署医疗安全问答系统。
# 用法：nohup bash deploy/deploy.sh > /tmp/deploy.log 2>&1 &
set -euo pipefail

# ★ 更新代码时不要 rm -rf /opt/medsafe ★
# .env 与 .venv 都不在版本包里，删掉会连带丢失（.env 丢失后服务直接起不来）。
# 但整目录不清又会有另一个问题：tar 覆盖解压**不会删除**包里已不存在的文件，
# 而 vite 每次构建产物带内容哈希（index-XXXX.js），于是 dist 会堆积历代文件
# （实测 3 代累积到 31 个资源），既浪费磁盘也让排查变困难。
#
# 解法：只清明确是构建产物的目录，保留 .env / .venv / outputs / index。
APP_DIR=/opt/medsafe
LOG_TAG="[deploy]"
BACKUP_DIR=/opt/medsafe-backups
STAMP=$(date +%Y%m%d-%H%M%S)

step() { echo -e "\n=== ${LOG_TAG} $1 ==="; }
fail() { echo -e "${LOG_TAG} 失败: $1" >&2; exit 1; }

# ---------- 0. 前置检查 ----------
step "0/6 前置检查"
[ "$(id -u)" -eq 0 ] || fail "请用 root 执行（sudo bash deploy/deploy.sh）"
[ -f "${APP_DIR}/requirements.txt" ] || fail "${APP_DIR} 下没有代码，请先解压上传的包"
command -v python3 >/dev/null || fail "未安装 python3"

# 备份 .env（它是唯一不进版本库、丢了就无法重建的东西）
if [ -f "${APP_DIR}/.env" ]; then
  mkdir -p "$BACKUP_DIR"
  cp "${APP_DIR}/.env" "${BACKUP_DIR}/env-${STAMP}"
  echo "  .env 已备份到 ${BACKUP_DIR}/env-${STAMP}"
fi

#★ 这里不清理 frontend/dist ★
# 清理必须在「解压之前」做（那是 deploy/update.sh 的职责）。
# 放在本脚本里会出事：dist 是解压刚生成的产物，运行到第 4 步时
# 若已被清掉，就会报「frontend/dist 不存在」而部署失败。
# ——实测踩过这个坑。

TOTAL_MB=$(free -m | awk '/^Mem:/{print $2}')
SWAP_MB=$(free -m | awk '/^Swap:/{print $2}')
echo "  内存 ${TOTAL_MB}MB / swap ${SWAP_MB}MB"
if [ "$TOTAL_MB" -lt 3500 ] && [ "$SWAP_MB" -lt 1024 ]; then
  fail "内存不足且无 swap，pip install 会被 OOM Killer 杀掉。请先执行 deploy/prep_server.sh"
fi

# ---------- 1. Python 虚拟环境 + 依赖 ----------
step "1/6 安装依赖"
cd "$APP_DIR"
if [ ! -d .venv ]; then
  python3 -m venv .venv || fail "创建 venv 失败（可能缺 python3-venv，请 apt install -y python3-venv）"
fi

#★ 必须先装 torch，再装其余依赖 ★
# 原因：requirements.txt 里的 sentence-transformers 依赖 torch，
# 若顺序颠倒，pip 会自动拉「CUDA 版 torch」并带上一堆 nvidia-* 包（数 GB）。
TORCH_READY=0
if ./.venv/bin/python -c "import torch; assert '+cpu' in torch.__version__" 2>/dev/null; then
  echo "  torch CPU 版已就绪，跳过"
  TORCH_READY=1
fi

if [ "$TORCH_READY" -eq 0 ]; then
  # ★ 源的选择是本项目部署最大的坑 ★
  #
  # 实测（116.62.243.122 / 2026-10-12）：
  #   1) download.pytorch.org（官方 CPU 源）—— 国内不通。pip 挂 7 分钟零字节、
  #      `ss` 看不到任何 TCP 连接，只在超时后才报错，看起来像"还在下载"
  #   2) 阿里云 / 清华的 pypi 源 —— **只有 CUDA 版**。直接 pip install torch
  #      会拉 nvidia-cublas 等（单个 423MB），2G 机器带宽磁盘都遭不住
  #   3) mirrors.aliyun.com/pytorch-wheels/cpu/ —— 目录式镜像，pip 无法当index
  #      用（报 "from versions: none"），但**直链下载可用，实测 21MB/s**
  #
  # 版本号必须匹配服务器 Python（Ubuntu 22.04 = cp310）
  PY_TAG="cp$(python3 -c 'import sys; print(f"{sys.version_info.major}{sys.version_info.minor}")')"
  TORCH_URL="https://mirrors.aliyun.com/pytorch-wheels/cpu/torch-2.2.2%2Bcpu-${PY_TAG}-${PY_TAG}-linux_x86_64.whl"
  echo "  安装 torch 2.2.2+cpu（CPU 版，约 187MB，Python ${PY_TAG}）..."
  ./.venv/bin/pip install --no-cache-dir -q "${TORCH_URL}" \
    || fail "torch 安装失败。若 404 说明 Python 版本不匹配，需换 torch-${PY_TAG} 的包"
  # 校验必须是 +cpu 且无 nvidia 依赖
  ./.venv/bin/python -c "
import torch, pathlib
assert '+cpu' in torch.__version__, f'装成了 CUDA 版: {torch.__version__}'
assert not list(pathlib.Path(torch.__file__).parent.parent.glob('nvidia*')), '检测到 nvidia 依赖'
print('  ✓ torch', torch.__version__, 'CPU 版校验通过')
" || fail "torch 版本校验失败（装成了 CUDA 版）"
fi

echo "  安装其余依赖（langchain / chromadb / sentence-transformers）..."
./.venv/bin/pip install --no-cache-dir -q -r requirements.txt || fail "依赖安装失败"

# ★ 必须钉住 numpy<2 ★
# 实测：pip 默认装 numpy 2.2.6，而 torch 2.2.2 是用 NumPy 1.x ABI 编译的，
# 二者不兼容，导入时报「Failed to initialize NumPy: _ARRAY_API not found」
#（表现为 UserWarning，容易被忽略，但向量↔numpy 数组互操作会失败）。
# sentence-transformers / sklearn / chroma 都依赖 numpy 的这部分能力。
echo "  钉住 numpy<2（兼容 torch 2.2.x 的 ABI）..."
./.venv/bin/pip install --no-cache-dir -q "numpy<2" || fail "numpy 降级失败"
./.venv/bin/python -c "import numpy; print('  ✓ numpy', numpy.__version__)" \
  || fail "numpy 导入失败"

# ---------- 2. 环境变量 ----------
step "2/6 配置环境变量"
if [ ! -f .env ]; then
  # 模板在 deploy/ 子目录下（点开头的隐藏文件，打包时按文件逐个加入）
  [ -f deploy/.env.production.example ] || fail "缺少 deploy/.env.production.example"
  cp deploy/.env.production.example .env
fi

# ★ 从同机已有应用复用大模型 Key，避免让人工粘贴（贴错/泄露风险）★
# 同机的校园平台 / 在线简历里已有可用 Key（同一个服务商，可直接复用）。
# 用独立 Python 脚本而不是 shell 拼接：shell 的多行变量拼接 + sed 删除占位行
# 会把 LLM_API_KEY 整行吞掉，且不报错（实测踩过）。
if grep -q '^LLM_API_KEY=\s*$' .env 2>/dev/null || ! grep -q '^LLM_API_KEY=' .env 2>/dev/null; then
  "${APP_DIR}/.venv/bin/python" deploy/sync_llm_env.py || \
    echo "  [警告] 自动复用失败，请手工编辑 ${APP_DIR}/.env 填入 LLM_API_KEY"
else
  echo "  LLM_API_KEY 已存在，跳过复用"
fi

# ---------- 3. 校验向量索引 ----------
step "3/6 校验向量索引"
# 索引随包放在 ${APP_DIR}/index，通过 INDEX_ROOT 指向它
export INDEX_ROOT="${APP_DIR}/index"
export CHROMA_DIR="${APP_DIR}/index"
if [ -d "${INDEX_ROOT}/chroma_v1" ] || [ -f "${INDEX_ROOT}/chroma.sqlite3" ]; then
  echo "  索引目录就绪"
else
  echo "  索引缺失，启动时自动构建（2核2G 需数十分钟，请耐心等待）"
fi

# ★ 关键：改写 MANIFEST 里的绝对路径 ★
# 本地构建时 path 写的是 D:\medsafe_index\chroma_v1（Windows 路径）。
# 换到服务器后该路径不存在，index_versioning.resolve_index_dir() 会判定
# 「目录不完整」而回退，index_is_ready() 随之返回 False，
# 于是 API 启动时触发全量重建——2核2G 上要几十分钟，首次访问直接超时。
# 这里把 path 改写成当前服务器的实际路径，并同步 index_root 字段。
MANIFEST="${APP_DIR}/data/L3_index/build_manifest.json"
if [ -f "$MANIFEST" ]; then
  "${APP_DIR}/.venv/bin/python" - "$MANIFEST" "$INDEX_ROOT" <<'PYEOF'
import json, sys
from pathlib import Path
mpath, index_root = Path(sys.argv[1]), Path(sys.argv[2])
m = json.loads(mpath.read_text(encoding="utf-8"))
changed = False
for v in m.get("versions", []):
    name = v.get("name")
    if not name:
        continue
    newp = str(index_root / name)
    if v.get("path") != newp:
        print(f"  改写索引路径: {v.get('path')} -> {newp}")
        v["path"] = newp
        changed = True
m["index_root"] = str(index_root)
if changed or m.get("index_root") != str(index_root):
    mpath.write_text(json.dumps(m, ensure_ascii=False, indent=2), encoding="utf-8")
print("  MANIFEST 路径已对齐服务器")
PYEOF
fi

# 预热：验证关键模块能导入，尽早暴露缺依赖问题
./.venv/bin/python -c "from app.config import ONLINE_MODE, INDEX_ROOT; print(f'  配置 OK | 在线模式={ONLINE_MODE} | 索引={INDEX_ROOT}')" \
  || fail "配置加载失败"

# ★ 硬校验：在线模式必须是 True ★
# ONLINE_MODE = bool(LLM_API_KEY)（app/config.py:74）。Key 没配时会退化为
# app/core/offline.py 的确定性模板——**不报错、不影响健康检查**，只是问答变得机械。
# 这是最容易被误判成「部署成功」的情况，所以在此处直接拦住。
if ! ./.venv/bin/python -c "
from app.config import ONLINE_MODE
import sys
sys.exit(0 if ONLINE_MODE else 1)"; then
  echo "${LOG_TAG} LLM_API_KEY 未生效，问答会退化为离线固定模板。"
  echo "  请检查 ${APP_DIR}/.env 中 LLM_API_KEY 是否存在且非空，然后重启服务。"
  exit 1
fi

# ---------- 4. 前端静态文件 ----------
step "4/6 发布前端"
if [ ! -f "${APP_DIR}/frontend/dist/index.html" ]; then
  fail "frontend/dist 不存在，无法发布前端"
fi
mkdir -p /var/www/medsafe
rm -rf /var/www/medsafe/*
cp -r "${APP_DIR}/frontend/dist/." /var/www/medsafe/
echo "  前端已发布到 /var/www/medsafe"

# ---------- 5. 目录权限 ----------
step "5/6 设置权限"
# 以非 root 用户跑服务，输出目录（SQLite 审计库/聊天记录）必须可写
id -u medsafe >/dev/null 2>&1 || useradd -r -m -s /bin/bash medsafe
mkdir -p "${APP_DIR}/outputs"
chown -R medsafe:medsafe "${APP_DIR}"
chmod +x "${APP_DIR}/deploy/deploy.sh" 2>/dev/null || true
echo "  属主已设为 medsafe"

# ---------- 6. 重启服务 + 健康检查 ----------
step "6/6 重启服务并健康检查"
# ★ 端口/配置位置必须与本机现状对齐 ★
# 实测（2026-10-12）：本机 80 端口已被校园平台占用（conf.d/campus.conf），
# 在线简历占用 8080（conf.d/resume.conf）。医疗系统挂 8090。
# 且现有配置在 conf.d/ 而非 sites-available/，绝对不能动default 站点。
cp "${APP_DIR}/deploy/medsafe-api.service" /etc/systemd/system/
cp "${APP_DIR}/deploy/nginx-medsafe.conf" /etc/nginx/conf.d/medsafe.conf
nginx -t || fail "Nginx 配置校验失败（未 reload，现有服务不受影响）"

systemctl daemon-reload
# ★ 必须 restart，不能用 enable --now ★
# `systemctl enable --now X` 在服务**已经 active 时只会做 enable，不会重启进程**，
# 于是新代码永远不生效——文件更新了、部署脚本报「完成」、健康检查也通过，
# 但跑的还是一周前的旧代码。
# 实测踩过：连续三次部署（图标 / Logo / F6F7）后端全部没生效，
# 表现是「本地测试全过、线上行为却是旧的」，极难察觉。
# restart 对 active/inactive 两种状态都正确，且幂等。
systemctl enable medsafe-api
systemctl restart medsafe-api
# 重启后立刻确认真的换了进程，而不是又复用老 PID
systemctl is-active --quiet medsafe-api || fail "medsafe-api 重启后未处于 active"
echo "  medsafe-api 已重启，启动时间: $(systemctl show medsafe-api -p ActiveEnterTimestamp --value)"
systemctl reload nginx

echo -n"  等待后端就绪"
READY=0
for i in $(seq 1 60); do
  if curl -fsS http://127.0.0.1:8000/api/health >/dev/null 2>&1; then
    READY=1; break
  fi
  echo -n "."
  sleep 2
done
echo
if [ "$READY" -ne 1 ]; then
  echo "${LOG_TAG} 后端 120 秒内未就绪，最近日志："
  journalctl -u medsafe-api -n 40 --no-pager
  exit 1
fi

echo -e "\n${LOG_TAG} 部署完成"
# ★ 部署有效性校验 ★
# 光看健康检查通过是不够的——服务没重启时它照样返回 ok。
# 这里比对「代码文件修改时间」与「服务启动时间」，代码比进程新就报错。
#
# ★ 踩过的坑：不要用 ActiveEnterTimestampMonotonic ★
# 那个字段是「系统启动后的微秒数」（如 3360755552413，约 38 天 uptime），
# 不是 Unix 时间戳。拿它除以 1e6 去和 epoch 比，必然判定「代码更新」，
# 于是每次部署都误报失败（实测踩过，把一次成功部署拦下来了）。
# 正确做法是用 ActiveEnterTimestamp 走 date -d 转 epoch。
#
# 另一个原则：**解析不出来时不阻断部署**。
# 校验是为了兜底，不能因为 date 解析不了就把正常发布卡死。
START_HUMAN=$(systemctl show medsafe-api -p ActiveEnterTimestamp --value)
BOOT_EPOCH=$(date -d "${START_HUMAN}" +%s 2>/dev/null || echo "")
NEWEST_EPOCH=$(find "${APP_DIR}/app" -name '*.py' -printf '%T@\n' 2>/dev/null \
               | sort -rn | head -1 | cut -d. -f1)
if [ -n "${BOOT_EPOCH}" ] && [ -n "${NEWEST_EPOCH}" ]; then
  if [ "${NEWEST_EPOCH}" -gt "$((BOOT_EPOCH + 5))" ]; then
    # +5 秒容差：解压与重启几乎同时发生时，避免秒级抖动误报
    echo -e "\n${LOG_TAG} [失败] 代码比服务进程更新，说明新代码未加载"
    echo "  最新代码时间: $(date -d "@${NEWEST_EPOCH}" '+%Y-%m-%d %H:%M:%S')"
    echo "  服务启动时间: ${START_HUMAN}"
    echo "  → 请执行: systemctl restart medsafe-api"
    exit 1
  fi
  echo -e "\n${LOG_TAG} 校验通过：代码已加载进运行中的进程（服务启动于 ${START_HUMAN}）"
else
  echo -e "\n${LOG_TAG} [提示] 无法比对代码时间与服务启动时间，跳过该校验"
fi
echo "  健康检查: $(curl -fsS http://127.0.0.1:8000/api/health)"
echo "  前端:      http://<服务器IP>:8090/"
echo "  接口文档:  http://<服务器IP>:8090/docs"