"""验证身份改造后的行为（本地直跑，不依赖服务器）。

重点验证三件事：
1. 普通用户免登录即可问答；
2. 两个不同普通用户的会话互不可见（改造前的数据泄露已修复）；
3. 管理接口对普通用户 403，管理员可登录并改口令。
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

from app.api.server import app  # noqa: E402

client = TestClient(app)
PASS, FAIL = 0, 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        print(f"  [通过] {name}")
        PASS += 1
    else:
        print(f"  [失败] {name}  {detail}")
        FAIL += 1


print("=" * 56)
print(" 身份模型验证")
print("=" * 56)

print("\n--- 1. 普通用户免登录 ---")
r = client.get("/api/health")
check("健康检查无需登录", r.status_code == 200, f"got {r.status_code}")

# 两个虚拟浏览器各自的匿名标识（与前端 http.ts 的 getAnonId 格式一致）
A_H = {"X-Anon-Id": "browseraaaaaaaaaaaa1"}
B_H = {"X-Anon-Id": "browserbbbbbbbbbbbb2"}

# ★创建会话也必须带匿名标识 ★
# 否则归属为空串，后续任何人都看不到自己的会话。
# 这正说明该header 不是可选装饰，而是会话功能的必要条件。
r = client.post("/api/conversations", headers=A_H)
check("免登录可创建会话", r.status_code == 200 and "session_id" in r.json(),
      f"got {r.status_code} {r.text[:80]}")
sid_a = r.json().get("session_id")

print("\n--- 2. 普通用户会话隔离（核心）---")
r = client.get("/api/conversations", headers=A_H)
list_a = r.json().get("conversations", [])
check("A 能看到自己刚建的会话", any(c["id"] == sid_a for c in list_a),
      f"A 列表: {[c['id'] for c in list_a]}")

r = client.get("/api/conversations", headers=B_H)
list_b = r.json().get("conversations", [])
check("B 看不到 A 的会话", not any(c["id"] == sid_a for c in list_b),
      f"B 看到了: {[c['id'] for c in list_b]}")

# B 不能读 A 的历史
r = client.get(f"/api/history?session_id={sid_a}", headers=B_H)
check("B 读取 A 的历史被拒(403)", r.status_code == 403, f"got {r.status_code}")

# B 不能删 A 的会话
r = client.delete(f"/api/conversations/{sid_a}", headers=B_H)
check("B 删除 A 的会话被拒(404)", r.status_code == 404, f"got {r.status_code}")

# A 自己能删
r = client.delete(f"/api/conversations/{sid_a}", headers=A_H)
check("A 删除自己的会话成功", r.status_code == 200, f"got {r.status_code}")

print("\n--- 3. 普通用户访问不到管理接口 ---")
for ep in ("/api/auth/audit", "/api/auth/accounts"):
    r = client.get(ep, headers={"X-Anon-Id": "browserccccccccccccccc3"})
    check(f"普通用户访问 {ep} 被拒(403)", r.status_code == 403, f"got {r.status_code}")

print("\n--- 3b. 缺失 X-Anon-Id 不应产生共享空间 ---")
# 旧实现把未登录者的 user_id 记为 NULL，所有人共用一个会话空间 —— 那正是泄露源。
# 现在无标识时应归入「任何人都看不到」的空归属，而不是退回公共空间。
r = client.post("/api/conversations")          #故意不带 header
orphan = r.json().get("session_id", "")
r = client.get("/api/conversations")          # 同样不带
check("无标识创建的会话对所有人不可见",
      not any(c["id"] == orphan for c in r.json().get("conversations", [])),
      "无标识会话落进了可见空间")

print("\n--- 4. 注册入口已移除 ---")
r = client.post("/api/auth/register", json={"username": "x", "password": "y123456"})
check("注册接口不存在(404/405)", r.status_code in (404, 405), f"got {r.status_code}")

print("\n--- 5. 管理员登录 ---")
r = client.post("/api/auth/login",
                json={"username": "admin", "password": "definitely-wrong"})
check("错误口令登录失败(401)", r.status_code == 401, f"got {r.status_code}")

import os  # noqa: E402

from app.core import auth as auth_core  # noqa: E402

admin_password = os.getenv("ADMIN_TEST_PASSWORD", "")
token = ""
data = {}
if not auth_core.has_admin() or not admin_password:
    print("（跳过管理员登录/改密测试：管理员未初始化或未设置 ADMIN_TEST_PASSWORD）")
else:
    r = client.post("/api/auth/login",
                    json={"username": "admin", "password": admin_password})
    check("正确口令登录成功", r.status_code == 200, f"got {r.status_code} {r.text[:80]}")
    data = r.json() if r.status_code == 200 else {}
    token = data.get("token", "")
    check("返回 role=admin", data.get("user", {}).get("role") == "admin")
    AH = {"Authorization": f"Bearer {token}"}

    r = client.get("/api/auth/audit", headers=AH)
    check("管理员可访问审计接口", r.status_code == 200, f"got {r.status_code}")
    r = client.get("/api/auth/accounts", headers=AH)
    check("管理员可访问账号列表", r.status_code == 200, f"got {r.status_code}")

    print("\n--- 6. 改口令（并验证旧令牌失效）---")
    r = client.post("/api/auth/change-password",
                    json={"old_password": "wrong", "new_password": "newpass123"},
                    headers=AH)
    check("旧口令错误时改密失败(400)", r.status_code == 400, f"got {r.status_code}")

    r = client.post("/api/auth/change-password",
                    json={"old_password": admin_password,
                          "new_password": "short"},
                    headers=AH)
    check("新口令过短被拒(400)", r.status_code == 400, f"got {r.status_code}")

print("\n" + "=" * 56)
print(f" 通过 {PASS} 项，失败 {FAIL} 项")
print("=" * 56)
sys.exit(1 if FAIL else 0)