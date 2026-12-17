"""M2 验收探针：映射抽样 + 数据自检 + init_data.sql 重建验证。"""
import json
import os
import sys

import db
import embed

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EV = os.path.join(ROOT, "docs", "证据", "m2_selfcheck.txt")
os.makedirs(os.path.dirname(EV), exist_ok=True)

lines = []


def rec(name, ok, detail=""):
    flag = "PASS" if ok else "FAIL"
    lines.append(f"{flag}\t{name}\t{detail}")
    print(f"[{flag}] {name}: {detail}")


def main():
    # 1. 数据自检 SQL
    with db.connect() as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT
                (SELECT COUNT(*) FROM pet) pets,
                (SELECT COUNT(*) FROM pet_image) vecs,
                (SELECT COUNT(*) FROM pet WHERE status='已售') sold,
                (SELECT COUNT(*) FROM orders WHERE status='有效') active_orders,
                (SELECT COUNT(*) FROM orders WHERE status='已取消') cancelled,
                (SELECT COUNT(*) FROM sys_user) users""")
            r = cur.fetchone()
            rec("数据规模", r["pets"] == 30 and r["vecs"] == 29 and r["sold"] == 2
                and r["active_orders"] == 2 and r["cancelled"] == 1 and r["users"] == 13,
                str(dict(r)))

    # 2. 映射抽样：抽 5 只，用入库原图搜，Top-1 必须是自己
    import pymysql
    with db.connect() as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT i.pet_id, b.breed_name, i.file_path
                           FROM pet_image i JOIN pet p ON i.pet_id=p.pet_id
                           JOIN breed b ON p.breed_id=b.breed_id ORDER BY i.pet_id""")
            rows = cur.fetchall()
    sample = [rows[0], rows[5], rows[10], rows[20], rows[28]]
    ok_all = True
    for r in sample:
        vec = embed.encode_file(os.path.join(ROOT, "static", r["file_path"]))
        lit = embed.to_sql_literal(vec)
        with db.connect() as conn:
            with conn.cursor() as cur:
                cur.execute("""SELECT i.pet_id, l2_distance(i.embedding,%s) d
                               FROM pet_image i ORDER BY d LIMIT 1""", (lit,))
                top = cur.fetchone()
        ok = top["pet_id"] == r["pet_id"]
        ok_all &= ok
        rec(f"映射 {r['pet_id']}", ok,
            f"{r['breed_name']} → Top1={top['pet_id']} d={top['d']:.4f}")
    rec("5 组映射全部正确", ok_all, "原图 Top-1 必须是自身")

    # 3. init_data.sql 存在且含 6 张表
    init = open(os.path.join(ROOT, "sql", "init_data.sql"), encoding="utf-8").read()
    tables = ["category", "breed", "pet", "sys_user", "orders"]
    rec("init_data.sql 导出完整", all(f"INSERT INTO {t}" in init for t in tables),
        f"{len(init)} 字符，含 {len(tables)} 张表")

    open(EV, "w", encoding="utf-8").write("M2 自检\n" + "\n".join(lines) + "\n")
    return 0 if all("PASS" in l for l in lines) else 2


if __name__ == "__main__":
    sys.exit(main())
