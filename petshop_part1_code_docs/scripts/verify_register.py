"""注册与客户录入校验的端到端验证。

覆盖：注册页可用、注册成功并自动登录、重复用户名 409、用户名规则（数字/中文/过短）、
密码规则（不一致/过短）、角色注入仍为 CUSTOMER、后台新增重复客户 409。
输出：docs/证据/m8_register.txt

注意：脚本自行清理测试用户，用户数保持 13，不影响 verify_m2 的断言。
"""
import os
import sys
from datetime import datetime

from werkzeug.security import check_password_hash

from app import create_app
import db

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EV = os.path.join(ROOT, "docs", "证据", "m8_register.txt")
TEST_USERS = ["register_test", "admin_role_test"]
lines = []


def rec(name, ok, detail=""):
    flag = "PASS" if ok else "FAIL"
    lines.append(f"{flag}\t{name}\t{detail}")
    print(f"[{flag}] {name}: {detail}")


def create_user(client, username, password="secret123", password2=None, **extra):
    data = {
        "username": username,
        "password": password,
        "password2": password if password2 is None else password2,
        "real_name": extra.get("real_name", ""),
        "phone": extra.get("phone", ""),
    }
    for k, v in extra.items():
        if k not in ("real_name", "phone"):
            data[k] = v
    return client.post("/register", data=data)


def user_row(username):
    with db.connect() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM sys_user WHERE username=%s", (username,))
            return cur.fetchone()


def cleanup():
    with db.tx() as cur:
        for name in TEST_USERS:
            cur.execute("DELETE FROM sys_user WHERE username=%s", (name,))


def main():
    app = create_app()
    app.config["TESTING"] = True
    c = app.test_client()

    try:
        # 1. 注册页可访问
        r = c.get("/register")
        rec("注册页可访问", r.status_code == 200 and b"h_username" in r.data,
            f"status={r.status_code}")

        # 2. 合法注册 + 自动登录
        r = create_user(c, "register_test", real_name="端到端", phone="13800000000")
        rec("合法注册返回 302", r.status_code == 302, f"status={r.status_code}")

        row = user_row("register_test")
        ok = (row is not None and row["role"] == "CUSTOMER"
              and row["status"] == "正常" and row["real_name"] == "端到端"
              and row["phone"] == "13800000000"
              and check_password_hash(row["password_hash"], "secret123"))
        rec("入库字段正确且密码为哈希", ok,
            f"role={row['role'] if row else None} status={row['status'] if row else None}")

        with c.session_transaction() as sess:
            session_user = sess.get("username")
            session_role = sess.get("role")
        rec("注册后自动登录", session_user == "register_test" and session_role == "CUSTOMER",
            f"session.username={session_user} role={session_role}")

        r = c.get("/me")
        rec("自动登录后可访问个人资料", r.status_code == 200 and b"register_test" in r.data,
            f"status={r.status_code}")

        # 3. 已登录访问注册页 → 跳个人资料
        r = c.get("/register")
        rec("已登录访问注册页跳 /me", r.status_code == 302 and r.headers.get("Location", "").endswith("/me"),
            f"status={r.status_code} location={r.headers.get('Location')}")

        c.get("/logout")

        # 4. 重复用户名
        r = create_user(c, "register_test")
        rec("重复用户名被拒 409", r.status_code == 409 and "已被注册".encode() in r.data,
            f"status={r.status_code}")

        # 5~7. 用户名规则
        for username, label in [("abc123", "含数字"), ("小明", "含中文"), ("a", "过短")]:
            r = create_user(c, username)
            rec(f"用户名{label}被拒 400", r.status_code == 400 and user_row(username) is None,
                f"status={r.status_code}")

        # 8. 两次密码不一致
        r = create_user(c, "mismatch_test", password="secret123", password2="secret456")
        rec("两次密码不一致被拒 400", r.status_code == 400 and user_row("mismatch_test") is None,
            f"status={r.status_code}")

        # 9. 密码过短
        r = create_user(c, "short_pwd_test", password="12345")
        rec("密码过短被拒 400", r.status_code == 400 and user_row("short_pwd_test") is None,
            f"status={r.status_code}")

        # 10. 角色注入
        r = create_user(c, "admin_role_test", role="ADMIN")
        row = user_row("admin_role_test")
        rec("表单注入 role=ADMIN 仍落库 CUSTOMER", r.status_code == 302 and row and row["role"] == "CUSTOMER",
            f"status={r.status_code} role={row['role'] if row else None}")

        # 11. 后台新增客户：重复用户名不裸 500
        c.get("/logout")
        c.post("/login", data={"username": "admin", "password": "admin123"})
        r = c.post("/admin/customers", data={"username": "bob", "password": "123456"})
        rec("后台新增重复客户返回 409", r.status_code == 409 and b"E4001" in r.data,
            f"status={r.status_code}")

        # 12. 后台编辑客户资料
        alice_before = user_row("alice")
        alice_id = alice_before["user_id"]
        r = c.post(f"/admin/customers/{alice_id}/edit",
                   data={"real_name": "爱丽丝改", "phone": "13900000000"},
                   follow_redirects=True)
        row = user_row("alice")
        rec("后台编辑客户资料成功", row["real_name"] == "爱丽丝改" and row["phone"] == "13900000000",
            f"real_name={row['real_name']} phone={row['phone']}")
        # 还原 alice 资料，保持演示数据原样
        c.post(f"/admin/customers/{alice_id}/edit",
               data={"real_name": alice_before["real_name"] or "", "phone": alice_before["phone"] or ""})
    finally:
        cleanup()

    with db.connect() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) n FROM sys_user")
            n = cur.fetchone()["n"]
    rec("清理后用户数复原为 13", n == 13, f"users={n}")

    os.makedirs(os.path.dirname(EV), exist_ok=True)
    header = f"注册与客户录入验证  时间={datetime.now().isoformat(timespec='seconds')}\n"
    open(EV, "w", encoding="utf-8").write(header + "\n".join(lines) + "\n")
    fails = [l for l in lines if l.startswith("FAIL")]
    print(f"\n共 {len(lines)} 项，失败 {len(fails)} 项")
    return 0 if not fails else 2


if __name__ == "__main__":
    sys.exit(main())
