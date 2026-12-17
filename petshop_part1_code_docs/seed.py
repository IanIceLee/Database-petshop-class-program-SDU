"""种子数据入库（幂等可重跑）+ CLIP 向量生成 + 导出 sql/init_data.sql。

用法：
  PYTHONPATH=. HF_HUB_DISABLE_XET=1 python3 seed.py
"""
import json
import os
import re
import sys

from werkzeug.security import generate_password_hash

import config
import db
import embed

ROOT = os.path.dirname(os.path.abspath(__file__))
META = os.path.join(ROOT, "data", "pets_meta.json")
INIT_SQL = os.path.join(ROOT, "sql", "init_data.sql")


def run_schema():
    text = open(os.path.join(ROOT, "sql", "schema.sql"), encoding="utf-8").read()
    lines = [ln for ln in text.splitlines() if not ln.strip().startswith("--")]
    stmts = [s.strip() for s in "\n".join(lines).split(";") if s.strip()]
    conn = db.connect()
    try:
        with conn.cursor() as cur:
            for s in stmts:
                cur.execute(s)
        conn.commit()
    finally:
        conn.close()


def reset_tables():
    """DROP 重建全部业务表，保证 schema 变更生效且 seed 幂等。"""
    conn = db.connect()
    try:
        with conn.cursor() as cur:
            cur.execute("DROP VIEW IF EXISTS v_pet_full")
            for t in ("orders", "pet_image", "pet", "breed", "category", "sys_user"):
                cur.execute(f"DROP TABLE IF EXISTS {t}")
        conn.commit()
    finally:
        conn.close()


def vec_literal(vec):
    return embed.to_sql_literal(vec)


def seed():
    meta = json.load(open(META, encoding="utf-8"))
    with db.tx() as cur:
        # 分类
        for c in meta["categories"]:
            cur.execute("INSERT INTO category(category_name,note) VALUES (%s,%s)",
                        (c["category_name"], c.get("note")))
        cur.execute("SELECT category_id, category_name FROM category")
        cat_ids = {r["category_name"]: r["category_id"] for r in cur.fetchall()}

        # 品种
        for b in meta["breeds"]:
            cur.execute(
                "INSERT INTO breed(breed_name,category_id,note) VALUES (%s,%s,%s)",
                (b["breed_name"], cat_ids[b["category_name"]], b.get("note")))
        cur.execute("SELECT breed_id, breed_name FROM breed")
        breed_ids = {r["breed_name"]: r["breed_id"] for r in cur.fetchall()}

        # 用户
        for u in meta["users"]:
            cur.execute(
                "INSERT INTO sys_user(username,password_hash,role,real_name) VALUES (%s,%s,%s,%s)",
                (u["username"], generate_password_hash(u["password"]), u["role"], u["real_name"]))
        cur.execute("SELECT user_id, username FROM sys_user")
        user_ids = {r["username"]: r["user_id"] for r in cur.fetchall()}

        # 宠物
        for p in meta["pets"]:
            cur.execute(
                """INSERT INTO pet(pet_id,breed_id,pet_name,age_months,gender,price,health_note,status)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
                (p["pet_id"], breed_ids[p["breed_name"]], p["pet_name"], p["age_months"],
                 p["gender"], p["price"], p["health_note"], p["status"]))

        # 订单（金额取 pet.price；取消单 active_flag=NULL）
        for o in meta["orders"]:
            cur.execute("SELECT price FROM pet WHERE pet_id=%s", (o["pet_id"],))
            price = cur.fetchone()["price"]
            active = 1 if o["status"] == "有效" else None
            cur.execute(
                """INSERT INTO orders(order_no,pet_id,customer_id,amount,status,active_flag,cancelled_at)
                   VALUES (%s,%s,%s,%s,%s,%s,CASE WHEN %s='已取消' THEN NOW() ELSE NULL END)""",
                (o["order_no"], o["pet_id"], user_ids[o["customer"]], price,
                 o["status"], active, o["status"]))
    print("关系数据已入库")

    # 向量（每只宠物一条；编码耗时放在关系事务外）
    count = 0
    for p in meta["pets"]:
        if not p["image_file"]:
            continue
        path = os.path.join(config.PET_IMAGE_DIR, p["image_file"])
        vec = embed.encode_file(path)
        lit = vec_literal(vec)
        with db.tx() as cur:
            cur.execute(
                "INSERT INTO pet_image(pet_id,file_path,embedding) VALUES (%s,%s,%s)",
                (p["pet_id"], "pets/" + p["image_file"], lit))
        count += 1
        if count % 10 == 0:
            print(f"  向量 {count}/29 ...", flush=True)
    print(f"向量已入库 {count} 条")
    return meta


def export_init_sql():
    """从库导出关系数据 SQL（不含向量列），保证与 seed.py 同源。"""
    tables = ["category", "breed", "pet", "sys_user", "orders"]
    out = ["-- 初始化测试数据（由 seed.py 从库导出，向量由 seed.py 重新计算）"]
    with db.connect() as conn:
        with conn.cursor() as cur:
            for t in tables:
                cur.execute(f"SELECT * FROM {t}")
                rows = cur.fetchall()
                if not rows:
                    continue
                cols = list(rows[0].keys())
                out.append(f"\n-- {t}: {len(rows)} 行")
                for r in rows:
                    vals = []
                    for c in cols:
                        v = r[c]
                        if v is None:
                            vals.append("NULL")
                        elif isinstance(v, (int, float)):
                            vals.append(str(v))
                        else:
                            vals.append("'" + str(v).replace("'", "''") + "'")
                    out.append(f"INSERT INTO {t} ({','.join(cols)}) VALUES ({','.join(vals)});")
    open(INIT_SQL, "w", encoding="utf-8").write("\n".join(out) + "\n")
    print(f"已导出 {INIT_SQL}")


def selfcheck():
    checks = {
        "宠物数": ("SELECT COUNT(*) n FROM pet", 30),
        "向量数": ("SELECT COUNT(*) n FROM pet_image", 29),
        "已售数": ("SELECT COUNT(*) n FROM pet WHERE status='已售'", 2),
        "有效订单数": ("SELECT COUNT(*) n FROM orders WHERE status='有效'", 2),
        "取消订单数": ("SELECT COUNT(*) n FROM orders WHERE status='已取消'", 1),
        "用户数": ("SELECT COUNT(*) n FROM sys_user", 13),
    }
    ok = True
    with db.connect() as conn:
        with conn.cursor() as cur:
            for name, (sql, expect) in checks.items():
                cur.execute(sql)
                got = cur.fetchone()["n"]
                flag = got == expect
                ok &= flag
                print(f"[{'PASS' if flag else 'FAIL'}] {name}: {got} (期望 {expect})")
            # 一致性：在售宠物不得有有效订单
            cur.execute("""SELECT COUNT(*) n FROM pet p JOIN orders o ON p.pet_id=o.pet_id
                           WHERE p.status='在售' AND o.status='有效'""")
            bad = cur.fetchone()["n"]
            ok &= bad == 0
            print(f"[{'PASS' if bad==0 else 'FAIL'}] 在售宠物无有效订单: {bad}")
    return ok


def main():
    db.init_database()
    reset_tables()
    run_schema()
    seed()
    export_init_sql()
    if not selfcheck():
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
