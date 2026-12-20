#!/usr/bin/env bash
# 服务器首次准备：换源 + 装基础软件 + 加 swap。只需跑一次。
# 适用：阿里云 ECS Ubuntu 22.04，2核2G。
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "请用 root 执行：sudo bash prep_server.sh"; exit 1; }

echo "=== 1. 配置阿里云镜像源 ==="
sed -i 's|//.*archive.ubuntu.com|//mirrors.aliyun.com|g; s|//.*security.ubuntu.com|//mirrors.aliyun.com|g' /etc/apt/sources.list
cat > /etc/pip.conf <<'EOF'
[global]
index-url = https://mirrors.aliyun.com/pypi/simple/
timeout = 120
retries = 5
EOF
# torch 走官方 CPU 源，不受 pip.conf 影响；这里仅加速其余依赖
export NEEDRESTART_MODE=a
apt update

echo "=== 2. 安装基础软件 ==="
# python3-venv 必须装：Ubuntu 把 venv 模块拆出去了，缺它会报 ensurepip is not available
apt install -y --no-install-recommends \
  nginx python3 python3-venv python3-pip curl ca-certificates

echo "=== 3. 配置 swap（2G 内存机器的关键步骤）==="
# 不加 swap，装依赖和构建索引时会被 OOM Killer 直接杀掉，只留一句 Killed
# 同机还跑着校园综合服务平台时，2G 可能不够，这里按需给到 4G。
# 用磁盘换内存：40G 系统盘通常只用了 8G 左右，扩 swap 不额外花钱。
TARGET_SWAP_MB=4096
CUR_SWAP_MB=$(free -m | awk '/^Swap:/{print $2}')
AVAIL_MB=$(df -m --output=avail / | tail -1 | tr -d ' ')

if [ "$CUR_SWAP_MB" -ge "$TARGET_SWAP_MB" ]; then
  echo "  swap 已 ${CUR_SWAP_MB}MB，够用，跳过"
else
  echo "  当前 swap ${CUR_SWAP_MB}MB -> 目标 ${TARGET_SWAP_MB}MB（磁盘可用 ${AVAIL_MB}MB）"
  # 预留 6G 给系统，避免把根分区写满导致系统崩溃
  if [ "$AVAIL_MB" -lt 6000 ]; then
    echo "  [警告] 磁盘余量不足 6G，保持现状不扩容"
  else
    swapoff /swapfile 2>/dev/null || true
    rm -f /swapfile
    fallocate -l $((TARGET_SWAP_MB / 1024))G /swapfile
    chmod 600 /swapfile
    mkswap /swapfile >/dev/null
    swapon /swapfile
    grep -q '/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
    echo "  swap 已扩到 ${TARGET_SWAP_MB}MB"
  fi
fi
# 内存紧张时更倾向把页面换到磁盘，而不是直接杀进程
sysctl -q vm.swappiness=60
sysctl -q vm.vfs_cache_pressure=50

echo "=== 4. 放行端口 ==="
echo "  需在阿里云控制台安全组放行：22(SSH)、80(HTTP)。8000 不要放行。"
echo "  应用只监听 127.0.0.1，公网入口统一走 Nginx。"

echo -e "\n完成。当前内存/swap 状态："
free -h
echo -e "\n下一步："
echo "  1) scp 上传打包产物到 /tmp/"
echo "  2) 解压：mkdir -p /opt/medsafe && tar -xzf /tmp/medsafe-*.tar.gz -C /opt/medsafe"
echo "  3) 编辑 /opt/medsafe/.env 填入 LLM_API_KEY"
echo "  4) sudo bash /opt/medsafe/deploy/deploy.sh"