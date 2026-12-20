#!/usr/bin/env bash
# 内存体检：只读，不改任何东西。放心跑。
# 目的：在装医疗问答系统之前，搞清楚内存到底被谁吃了、还剩多少余量。
set -uo pipefail
# 注意：故意不加 set -e，因为 free/df 在某些容器环境会返回非0，不该中断脚本

echo "=========================================="
echo " 1. 内存总览"
echo "=========================================="
free -h

echo
echo "=========================================="
echo " 2. 内存占用 TOP 15进程（按实际驻留内存排）"
echo "=========================================="
# RSS = 实际占用的物理内存。VSZ（虚拟内存）会虚高很多，别看它。
ps -eo pid,user,rss,comm --sort=-rss | head -16 | awk 'NR==1{printf "%-8s %-10s %-12s %s\n","PID","用户","占用(MB)","进程"; next}
{printf "%-8s %-10s %-12.1f %s\n", $1, $2, $3/1024, $4}'

echo
echo "=========================================="
echo " 3. 按服务归类统计"
echo "=========================================="
for svc in mysql redis-server nginx campus-api campus-worker uvsicorn celery python3; do
  used=$(ps -eo rss,comm | grep -w "$svc" | awk '{s+=$1} END {printf "%.0f", s/1024}')
  [ -n "$used" ] && [ "$used" -gt 0 ] && printf "  %-16s %s MB\n" "$svc" "$used"
done

echo
echo "=========================================="
echo " 4. 当前启动的服务"
echo "=========================================="
systemctl list-units --type=service --state=running --no-pager --no-legend \
  | awk '{printf "  %s\n", $1}'

echo
echo "=========================================="
echo " 5. Redis 内存与淘汰策略"
echo "=========================================="
if redis-cli ping 2>/dev/null | grep -q PONG; then
  redis-cli info memory 2>/dev/null | grep -E "used_memory_human|maxmemory_human|maxmemory_policy"
  echo "  --- key 数量 ---"
  redis-cli dbsize 2>/dev/null | awk '{print "  keys: "$1}'
else
  echo "  Redis 未运行或未安装"
fi

echo
echo "=========================================="
echo " 6. 磁盘余量（判断能不能扩 swap）"
echo "=========================================="
df -h /

echo
echo "=========================================="
echo " 7. swap 现状"
echo "=========================================="
swapon --show 2>/dev/null || echo "  未启用 swap"
echo
echo "  若上面 Mem 一行 available 少于 700MB，装医疗系统会 OOM。"
echo "  把完整输出发我，我给你算还能挤出多少。"