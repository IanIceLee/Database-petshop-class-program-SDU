"""M7 现场验收演练（8 步），计时并输出证据。"""
import io
import os
import sys
import time

from PIL import Image

from app import create_app
from scripts.verify_app import login

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EV = os.path.join(ROOT, "docs", "证据", "m7_drill.md")


def main():
    app = create_app(); app.config["TESTING"] = True
    c = app.test_client()
    lines = ["# M7 现场验收演练（8 步）", ""]
    t0 = time.time()

    def step(n, title, ok, detail=""):
        lines.append(f"{n}. **{title}** — {'通过' if ok else '失败'}  {detail}")
        print(f"[{n}] {title}: {'OK' if ok else 'FAIL'} {detail}")

    # 1 首页与筛选
    r = c.get("/"); r2 = c.get("/pets?min_price=3000&max_price=6000")
    step(1, "首页 + 条件筛选", r.status_code == 200 and r2.status_code == 200,
         f"home={r.status_code}, filtered={r2.status_code}")

    # 2 客户搜图下单
    login(c, "alice", "123456")
    img = Image.new("RGB", (300, 300), (125, 135, 145)); buf = io.BytesIO(); img.save(buf, "JPEG")
    r = c.post("/search", data={"image": (io.BytesIO(buf.getvalue()), "q.jpg")},
               content_type="multipart/form-data")
    import db
    with db.connect() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT pet_id FROM pet WHERE status='在售' LIMIT 1")
            pid = cur.fetchone()["pet_id"]
    rb = c.post(f"/pets/{pid}/buy")
    step(2, "客户以图搜图 → 详情 → 下单", r.status_code == 200 and rb.status_code in (200, 302),
         f"search={r.status_code}, buy={rb.status_code}, pet={pid}")

    # 3 数据库变化
    with db.connect() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT status FROM pet WHERE pet_id=%s", (pid,))
            st = cur.fetchone()["status"]
            cur.execute("SELECT COUNT(*) n FROM orders WHERE pet_id=%s AND status='有效'", (pid,))
            n = cur.fetchone()["n"]
    step(3, "数据库实际变化", st == "已售" and n == 1, f"pet.status={st}, 有效订单={n}")

    # 4 权限隔离
    r1 = c.get("/orders/1"); r2 = c.get("/admin/pets")
    step(4, "切换角色验证权限", r1.status_code == 403 and r2.status_code == 403,
         f"他人订单={r1.status_code}, 后台={r2.status_code}")

    # 5 取消 → 再购买
    with db.connect() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT order_id FROM orders WHERE pet_id=%s AND status='有效'", (pid,))
            oid = cur.fetchone()["order_id"]
    c.post(f"/orders/{oid}/cancel")
    rb2 = c.post(f"/pets/{pid}/buy")
    with db.connect() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) n FROM orders WHERE pet_id=%s", (pid,))
            total = cur.fetchone()["n"]
    step(5, "购买 → 取消 → 再购买", rb2.status_code in (200, 302) and total >= 2,
         f"订单总数={total}")

    # 6 异常与事务
    c.get("/logout"); login(c, "staff", "staff123")
    r = c.post(f"/admin/pets/{pid}/status", data={"status": "已售"})
    c.get("/logout"); login(c, "alice", "123456")
    r2 = c.post(f"/pets/{pid}/buy")  # 此时已售
    step(6, "业务异常 + 事务一致性", r.status_code == 409 and r2.status_code == 409,
         f"后台直改={r.status_code}, 已售下单={r2.status_code}")

    # 7 后台与统计
    c.get("/logout"); login(c, "admin", "admin123")
    r1 = c.get("/admin/pets"); r2 = c.get("/admin/stats")
    step(7, "后台管理 + 统计看板", r1.status_code == 200 and r2.status_code == 200,
         f"pets={r1.status_code}, stats={r2.status_code}")

    # 8 SQL 与设计解释（直接跑 queries.sql）
    sql = open(os.path.join(ROOT, "sql", "queries.sql"), encoding="utf-8").read()
    stmts = [s.strip() for s in "\n".join(
        ln for ln in sql.splitlines() if not ln.strip().startswith("--")
    ).split(";") if s.strip()]
    import db as _db
    counts = []
    for s in stmts[:4]:
        with _db.connect() as conn:
            with conn.cursor() as cur:
                cur.execute(s); counts.append(len(cur.fetchall()))
    step(8, "JOIN / 聚合查询实测", len(counts) == 4, f"Q1~Q4 返回行数={counts}")

    elapsed = time.time() - t0
    lines.append("")
    lines.append(f"演练总耗时：{elapsed:.1f} 秒（脚本模拟点击，非人工操作计时）")
    lines.append("说明：第 2/5 步会改变演示数据；演练后请重跑 `seed.py` 恢复初始状态。")
    open(EV, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    print(f"\n演练完成，耗时 {elapsed:.1f}s，证据 {EV}")


if __name__ == "__main__":
    main()
