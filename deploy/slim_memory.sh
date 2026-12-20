#!/usr/bin/env bash
# 内存回收：每一步独立、可回滚。
#   bash slim_memory.sh check    只看会改什么，不动手
#   bash slim_memory.sh swap     扩 swap 到 4G（推荐，最安全）
#   bash slim_memory.sh celery   Celery 并发 4 → 2
#   bash slim_memory.sh mysql    MySQL 再压一点
#   bash slim_memory.sh status   看回收效果
set -uo pipefail
[ "$(id -u)" -eq 0 ] || { echo "请用 root：sudo bash slim_memory.sh <参数>"; exit 1; }
WORKER_SVC=/etc/systemd/system/campus-worker.service

case "${1:-check}" in

check)
  echo "=== 本脚本会做的改动（现在只是预览，不会执行）==="
  echo
  echo "[swap]   当前: $(free -m | awk '/^Swap:/{print $2" MB"}')"
  echo "         计划: 扩到 4G"
  echo "         原理: fallocate 建 /swapfile 并swapon；磁盘余量足够就不花钱"
  echo "         影响: 无服务重启，随时 swapoff 回滚"
  echo "         代价: swap 在磁盘上，首次提问可能慢几秒"
  echo
  echo "[celery] 当前: $(grep -o '\-\-concurrency=[0-9]*' $WORKER_SVC 2>/dev/null || echo '未找到')"
  echo "         计划: 改为 --concurrency=2"
  echo "         影响: 需要 systemctl restart campus-worker（约 3 秒中断）"
  echo "         代价: 简历解析任务排队变慢；任务不丢，只是串行"
  echo "         回滚: 改回 4 再 restart 即可"
  echo
  echo "[mysql]  当前: $(grep -rh 'innodb_buffer_pool_size' /etc/mysql/ 2>/dev/null | head -1 | tr -d ' ' || echo '未找到')"
  echo "         计划: 128M → 64M"
  echo "         影响: 需要 systemctl restart mysql（约 5-10 秒业务中断）"
  echo "         代价: 数据库查询稍慢；数据量小的话感知不到"
  echo "         回滚: 改回 128M 再 restart"
  echo
  echo "建议顺序：swap（零风险）→ celery（有轻微影响）→ mysql 最后再考虑"
  echo "执行：sudo bash slim_memory.sh swap"
  ;;

swap)
  CUR=$(free -m | awk '/^Swap:/{print $2}')
  AVAIL=$(df -m --output=avail / | tail -1)
  if [ "$CUR" -ge 4096 ]; then
    echo "swap 已是 ${CUR}MB，无需扩容"; exit 0
  fi
  echo "=== 扩 swap：当前 ${CUR}MB -> 4096MB ==="
  echo "磁盘可用: ${AVAIL}MB"
  if [ "$AVAIL" -lt 6000 ]; then
    echo "磁盘余量不足 6G，中止（避免把根分区写满导致系统崩溃）"; exit 1
  fi

  # 已有 2G swapfile 就地扩，没就新建
  if grep -q '/swapfile' /etc/fstab; then
    echo "[1/4] 停用旧 swap..."
    swapoff /swapfile 2>/dev/null || true
    echo "[2/4] 删除旧的，重新建 4G..."
    rm -f /swapfile
  else
    echo "[1-2/4] 无旧 swapfile，直接新建"
  fi

  fallocate -l 4G /swapfile || { echo "fallocate 失败"; exit 1; }
  chmod 600 /swapfile
  mkswap /swapfile >/dev/null
  echo "[3/4] 启用..."
  swapon /swapfile
  grep -q '/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab

  #内存紧张时更愿意换出，而不是直接杀进程
  sysctl -q vm.swappiness=60
  sysctl -q vm.vfs_cache_pressure=50

  echo "[4/4] 完成："
  free -h
  echo
  echo "回滚方法：swapoff /swapfile && sed -i '/swapfile/d' /etc/fstab && rm /swapfile"
  ;;

celery)
  grep -q 'concurrency=4' "$WORKER_SVC" || { echo "未找到 --concurrency=4，先手动看配置"; exit 1; }
  echo "=== 备份原配置 ==="
  cp "$WORKER_SVC" "${WORKER_SVC}.bak"
  echo "已备份到 ${WORKER_SVC}.bak"
  echo "=== 改为并发 2 ==="
  sed -i 's/--concurrency=4/--concurrency=2/' "$WORKER_SVC"
  grep -o '\-\-concurrency=[0-9]*' "$WORKER_SVC"
  echo "=== 重启生效（约 3 秒）==="
  systemctl daemon-reload
  systemctl restart campus-worker
  sleep 3
  systemctl --no-pager --lines=5 status campus-worker | head -12
  echo
  echo "回滚方法：cp ${WORKER_SVC}.bak /etc/systemd/system/campus-worker.service && systemctl daemon-reload && systemctl restart campus-worker"
  ;;

mysql)
  CONF=/etc/mysql/mysql.conf.d/zz-app.cnf
  [ -f "$CONF" ] || { echo "未找到 $CONF"; exit 1; }
  cp "$CONF" "${CONF}.bak"
  echo "=== buffer pool 128M -> 64M ==="
  sed -i 's/innodb_buffer_pool_size = 128M/innodb_buffer_pool_size = 64M/' "$CONF"
  echo "=== 重启 MySQL（约 5-10 秒业务中断）==="
  systemctl restart mysql
  sleep 5
  systemctl --no-pager status mysql | head -5
  echo
  echo "回滚方法：cp ${CONF}.bak $CONF && systemctl restart mysql"
  ;;

status)
  echo "=== 当前内存 ==="
  free -h
  echo
  echo "=== TOP 10 进程 ==="
  ps -eo pid,user,rss,comm --sort=-rss | head -11
  echo
  echo "=== Celery 并发 ==="
  grep -o '\-\-concurrency=[0-9]*' "$WORKER_SVC" 2>/dev/null || echo "未知"
  echo
  echo "=== OOM 记录（看有没有进程被杀过）==="
  dmesg 2>/dev/null | grep -i "killed process" | tail -5 || echo "无（需 root 且内核允许）"
  ;;

*)
  echo "用法: bash slim_memory.sh {check|swap|celery|mysql|status}"
  ;;
esac