#!/usr/bin/env bash
# 上线验收：逐项检查并输出通过/失败。
set -uo pipefail
PASS=0; FAIL=0
# 判定只做「实际值 vs 阈值」的成功/失败，展示文案由调用方自己 echo。
# 早期版本把带说明的文案（如 "1507（已加载）"）当实际值传给 chk，
# 与期望串做相等比较，导致全部误报——字符串比较不适合数值断言。
ok()   { printf "  [通过] %s\n" "$1"; PASS=$((PASS+1)); }
bad()  { printf "  [失败] %s\n" "$1"; FAIL=$((FAIL+1)); }
chk()  { if [ "$2" = "$3" ]; then ok "$1 = $3"; else bad "$1：期望 $2，实际 ${3:-空}"; fi; }
# num_ge <描述> <实际值> <阈值>
num_ge() { if [ "${2:-0}" -ge "$3" ] 2>/dev/null; then ok "$1 = $2（阈值 ≥$3）"; else bad "$1：$2（阈值 ≥$3）"; fi; }
echo "=========================================="
echo " 医疗安全问答系统 —— 上线验收"
echo "=========================================="

echo
echo "--- 1. 后端健康检查 ---"
H=$(curl -fsS --max-time 20 http://127.0.0.1:8000/api/health 2>/dev/null || echo "")
echo "  响应: ${H:-无}"
case "$H" in *'"status":"ok"'*) chk "健康检查" ok ok;; *) chk "健康检查" ok "${H:-无响应}";; esac
# 1507 这样的向量数才是「索引真的加载了」的证据
V=$(echo "$H" | grep -oE '"vector_docs":[0-9]+' | cut -d: -f2)
case "${V:-}" in ''|*[!0-9]*) bad "向量索引：未取到 vector_docs";; *) num_ge "向量索引 chunk 数" "$V" 1000;; esac

echo
echo "--- 2. 在线模式（Key 是否生效）---"
cd /opt/medsafe
OM=$(./.venv/bin/python -c "from app.config import ONLINE_MODE; print(ONLINE_MODE)" 2>/dev/null)
chk "ONLINE_MODE=True" "True" "${OM:-读取失败}"
[ "$OM" = "True" ] && echo "         （False 会退化为离线固定模板，问答机械）" || true

echo
echo "--- 3. Nginx 反代（SSE 关键）---"
code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 15 http://127.0.0.1:8090/ 2>/dev/null)
chk "前端首页经 Nginx" "200" "${code:-000}"
code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 15 http://127.0.0.1:8090/api/health 2>/dev/null)
chk "健康检查经 Nginx" "200" "${code:-000}"
code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 15 http://127.0.0.1:8090/docs 2>/dev/null)
chk "接口文档经 Nginx" "200" "${code:-000}"
# SSE 必须关缓冲：curl -I 只发 HEAD，对 POST 接口无效，必须用 -D- 实发一次请求
# 只看头不下载正文（-o /dev/null），但服务端已开始流式输出，几秒即可拿够头部
SSE_HDR=$(curl -s -D- -o /dev/null --max-time 45 -X POST http://127.0.0.1:8090/api/chat \
          -H 'Content-Type: application/json' -d '{"question":"布洛芬"}' 2>/dev/null | tr -d '\r')
echo "  SSE 响应头:"
echo "$SSE_HDR" | grep -iE 'HTTP/|content-type|transfer-encoding|x-accel' | sed 's/^/    /'
case "$SSE_HDR" in
  *text/event-stream*) chk "SSE Content-Type" "text/event-stream" "text/event-stream" ;;
  *) chk "SSE Content-Type" "text/event-stream" "${SSE_HDR%%$'\n'*}" ;;
esac
case "$SSE_HDR" in
  *chunked*) chk "流式传输未缓冲" chunked chunked ;;
  *) chk "流式传输未缓冲" chunked "未确认" ;;
esac

echo
echo "--- 4. 端到端问答（真实调用大模型）---"
echo "  发起请求，可能需要 10-30 秒..."
ANS=$(curl -s --max-time 120 -X POST http://127.0.0.1:8090/api/chat \
      -H 'Content-Type: application/json' \
      -d '{"question":"布洛芬的用法和禁忌"}' 2>/dev/null)
LEN=$(printf '%s' "$ANS" | wc -c | tr -d ' ')
# 注意：SSE 响应体本身就是「多行 data: {...}」，是正常形态，
# 不能用 grep -q 对多行输入做整体判断（grep 按行匹配）。
num_ge "问答响应长度(字节)" "$LEN" 200
# 判据1：是否走了在线大模型（"mode":"online"）
case "$ANS" in
  *'"mode": "online"'*|*'"mode":"online"'*) ok "大模型在线模式 = online" ;;
  *) bad "大模型在线模式：未检出 mode=online（可能走了离线固定模板）" ;;
esac
# 判据2：是否真的流式返回了 token（这正是 SSE 缓冲配置到位的证据）
NT=$(printf '%s' "$ANS" | grep -c '"type": "token"' || true)
num_ge "流式返回 token 数" "$NT" 5
# 判据3：是否带引用标记 [1] [2]，这是 RAG 命中知识库的证据
NREF=$(printf '%s' "$ANS" | grep -oE '\[[0-9]+\]' | sort -u | wc -l | tr -d ' ')
num_ge "RAG 引用来源数" "$NREF" 1

echo
echo "--- 5. 三个应用共存状态 ---"
for s in campus-api campus-worker online-resume mysql nginx redis-server medsafe-api; do
  st=$(systemctl is-active $s 2>/dev/null)
  chk "$s" active "${st}"
done

echo
echo "--- 6. 资源占用 ---"
free -h | sed 's/^/  /'
echo
echo "  医疗系统内存（上限 900M）:"
systemctl show medsafe-api -p MemoryCurrent --value 2>/dev/null | awk '{printf "    当前 %.0f MB\n", $1/1024/1024}'
echo "  磁盘:"
df -h / | tail -1 | awk '{print "    "$0}'

echo
echo "--- 7. 最近日志（查异常）---"
# 过滤掉 chroma 匿名遥测的已知噪音（chromadb 0.5.23 与 posthog 新版签名不兼容，
# 只影响上报、不影响功能），否则真正的错误会被淹没。
ERRS=$(journalctl -u medsafe-api --since '15 min ago' --no-pager 2>/dev/null \
        | grep -iE 'error|exception|traceback|failed' \
        | grep -viE 'telemetry|posthog' | tail -5 || true)
if [ -n "$ERRS" ]; then
  echo "$ERRS" | sed 's/^/  /'
  bad "日志中存在异常（见上）"
else
  ok "日志无真实异常（已排除 chroma 遥测噪音）"
fi

echo
echo "=========================================="
echo " 通过 $PASS 项，失败 $FAIL 项"
echo "=========================================="
[ "$FAIL" -eq 0 ] && echo "全部通过 ✓" || echo "有 $FAIL 项需要处理"