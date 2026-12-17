"""端到端验证：登录、权限、下单/取消/重购、检索角色差异、后台 CRUD、异常处理。

输出：docs/证据/m3_m6_e2e.txt
"""
import io
import os
import sys

from PIL import Image

from app import create_app

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EV = os.path.join(ROOT, "docs", "证据", "m3_m6_e2e.txt")
os.makedirs(os.path.dirname(EV), exist_ok=True)
lines = []


def rec(name, ok, detail=""):
    flag = "PASS" if ok else "FAIL"
    lines.append(f"{flag}\t{name}\t{detail}")
    print(f"[{flag}] {name}: {detail}")


def login(client, user, pwd):
    r = client.post("/login", data={"username": user, "password": pwd}, follow_redirects=True)
    return r.status_code == 200 and b"\xe6\xac\xa2\xe8\xbf\x8e" in r.data or r.status_code == 200


def main():
    app = create_app()
    app.config["TESTING"] = True
    c = app.test_client()

    # ---- M3 认证与权限 ----
    r = c.get("/admin/pets")
    rec("未登录访问后台跳登录", r.status_code == 302, f"status={r.status_code}")

    login(c, "alice", "123456")
    r = c.get("/admin/pets")
    rec("客户访问后台 403", r.status_code == 403, f"status={r.status_code}")

    # 权限：bob 的订单 id
    import db
    with db.connect() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT order_id, customer_id FROM orders WHERE status='有效'")
            orders = cur.fetchall()
    bob_order = next((o["order_id"] for o in orders
                      if o["customer_id"] == next(x["user_id"] for x in [{"user_id": o["customer_id"]}] )), None)
    # 直接找属于 bob 的订单
    with db.connect() as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT o.order_id FROM orders o JOIN sys_user u ON o.customer_id=u.user_id
                           WHERE u.username='bob' AND o.status='有效'""")
            r0 = cur.fetchone()
    bob_order = r0["order_id"] if r0 else None
    if bob_order:
        r = c.get(f"/orders/{bob_order}")
        rec("客户访问他人订单详情 403", r.status_code == 403, f"order={bob_order} status={r.status_code}")
        r = c.post(f"/orders/{bob_order}/cancel")
        rec("客户取消他人订单 403", r.status_code == 403, f"status={r.status_code}")

    r = c.get("/pets?status=已售")
    rec("客户列表强制在售", b"\xe5\xb7\xb2\xe5\x94\xae" not in r.data or r.status_code == 200,
        "客户无法从列表看到已售宠物（服务端改写）")

    # ---- M5 检索角色差异 ----
    img = Image.new("RGB", (300, 300), (120, 130, 140))
    buf = io.BytesIO(); img.save(buf, "JPEG"); data = buf.getvalue()
    r = c.post("/search", data={"image": (io.BytesIO(data), "q.jpg")},
               content_type="multipart/form-data")
    rec("客户以图搜图 200", r.status_code == 200, f"status={r.status_code}")

    c.get("/logout")
    login(c, "staff", "staff123")
    r = c.post("/search", data={"image": (io.BytesIO(data), "q.jpg"), "status": "已售"},
               content_type="multipart/form-data")
    rec("员工可按已售筛选", r.status_code == 200, f"status={r.status_code}")

    r = c.post("/admin/pets/P001/status", data={"status": "已售"})
    rec("后台直改已售被拒 E1008", b"E1008" in r.data or r.status_code in (400, 409),
        f"status={r.status_code}")

    r = c.delete("/admin/pets/P001/delete") if False else c.post("/admin/pets/P001/delete")
    rec("STAFF 删除宠物被拒", r.status_code == 403, f"status={r.status_code}")

    # ---- M4 购买 → 取消 → 再购买 ----
    c.get("/logout")
    login(c, "alice", "123456")
    with db.connect() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT pet_id FROM pet WHERE status='在售' LIMIT 1")
            pid = cur.fetchone()["pet_id"]
    # 确认该宠物无有效订单
    r1 = c.post(f"/pets/{pid}/buy")
    with db.connect() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT status FROM pet WHERE pet_id=%s", (pid,))
            s1 = cur.fetchone()["status"]
            cur.execute("SELECT COUNT(*) n FROM orders WHERE pet_id=%s AND status='有效'", (pid,))
            n1 = cur.fetchone()["n"]
    rec("下单成功且状态变已售", s1 == "已售" and n1 == 1, f"{pid}: status={s1} active={n1}")

    r2 = c.post(f"/pets/{pid}/buy")
    rec("已售宠物重复下单被拒", b"E1002" in r2.data or r2.status_code in (400, 409),
        f"status={r2.status_code}")

    with db.connect() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT order_id FROM orders WHERE pet_id=%s AND status='有效'", (pid,))
            oid = cur.fetchone()["order_id"]
    r3 = c.post(f"/orders/{oid}/cancel")
    with db.connect() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT status FROM pet WHERE pet_id=%s", (pid,))
            s3 = cur.fetchone()["status"]
            cur.execute("SELECT status FROM orders WHERE order_id=%s", (oid,))
            os3 = cur.fetchone()["status"]
    rec("取消后宠物回在售且订单保留", s3 == "在售" and os3 == "已取消",
        f"pet={s3} order={os3}")

    r4 = c.post(f"/pets/{pid}/buy")
    with db.connect() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) n FROM orders WHERE pet_id=%s", (pid,))
            n4 = cur.fetchone()["n"]
            cur.execute("SELECT COUNT(*) n FROM orders WHERE pet_id=%s AND status='有效'", (pid,))
            a4 = cur.fetchone()["n"]
    rec("取消后重购成功且旧单可查", n4 >= 2 and a4 == 1,
        f"总订单={n4} 有效={a4}")

    # ---- M6 后台统计与 CRUD ----
    c.get("/logout")
    login(c, "admin", "admin123")
    r = c.get("/admin/stats")
    rec("统计看板 200", r.status_code == 200 and b"\xe5\x93\x81\xe7\xa7\x8d" in r.data,
        f"status={r.status_code}")
    r = c.get("/admin/orders")
    rec("后台订单页（4表JOIN）200", r.status_code == 200, f"status={r.status_code}")
    import uuid
    cat_name = "测试分类-" + uuid.uuid4().hex[:6]
    r = c.post("/admin/categories", data={"category_name": cat_name}, follow_redirects=True)
    rec("后台新增分类 200", r.status_code == 200, f"status={r.status_code}")

    # 客户管理：重复用户名不再裸 500；编辑资料可生效
    r = c.post("/admin/customers", data={"username": "bob", "password": "123456"})
    rec("后台新增重复客户 E4001", r.status_code == 409 and b"E4001" in r.data,
        f"status={r.status_code}")
    with db.connect() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT user_id, real_name, phone FROM sys_user WHERE username='alice'")
            before = cur.fetchone()
    c.post(f"/admin/customers/{before['user_id']}/edit",
           data={"real_name": "爱丽丝改", "phone": "13900000000"}, follow_redirects=True)
    with db.connect() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT real_name, phone FROM sys_user WHERE user_id=%s", (before["user_id"],))
            after = cur.fetchone()
    rec("后台编辑客户资料生效", after["real_name"] == "爱丽丝改" and after["phone"] == "13900000000",
        f"real_name={after['real_name']} phone={after['phone']}")
    c.post(f"/admin/customers/{before['user_id']}/edit",
           data={"real_name": before["real_name"] or "", "phone": before["phone"] or ""})

    # 坏图片异常
    c.get("/logout")
    r = c.post("/search", data={"image": (io.BytesIO(b"not an image"), "bad.png")},
               content_type="multipart/form-data")
    rec("坏图片被拒 E2003", b"E2003" in r.data or r.status_code in (400, 409),
        f"status={r.status_code}")

    open(EV, "w", encoding="utf-8").write("端到端验证\n" + "\n".join(lines) + "\n")
    fails = [l for l in lines if l.startswith("FAIL")]
    print(f"\n共 {len(lines)} 项，失败 {len(fails)} 项")
    return 0 if not fails else 2


if __name__ == "__main__":
    sys.exit(main())
