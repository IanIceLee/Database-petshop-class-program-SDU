"""M1 探针：执行 schema.sql、约束反例、组合唯一键四条、EXPLAIN、删库重跑。

输出：docs/证据/m1_constraints.txt、docs/证据/m1_explain.txt
"""
import os
import re
import sys

import db
import config

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EV_DIR = os.path.join(ROOT, "docs", "证据")
os.makedirs(EV_DIR, exist_ok=True)

results = []
lines = []


def rec(name, ok, detail=""):
    results.append((name, ok, detail))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}: {str(detail)[:110]}")


def sql_file(path):
    with open(path, encoding="utf-8") as f:
        text = f.read()
    # 先去掉以 -- 开头的整行注释（含预留表 DDL 注释块），再按 ; 切分
    lines = [ln for ln in text.splitlines() if not ln.strip().startswith("--")]
    cleaned = "\n".join(lines)
    return [s.strip() for s in cleaned.split(";") if s.strip()]


def try_sql(cur, sql, params=None):
    try:
        cur.execute(sql, params or ())
        return True, None
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"


def main():
    db.init_database()
    conn = db.connect()
    cur = conn.cursor()
    for stmt in sql_file(os.path.join(ROOT, "sql", "schema.sql")):
        ok, err = try_sql(cur, stmt)
        if not ok:
            print("DDL FAIL:", stmt[:90], err)
            rec("schema.sql 执行", False, err)
            break
    else:
        conn.commit()
        rec("schema.sql 一键建表", True, "6 表 + 视图 + 索引全部创建成功")
    cur.close()
    conn.close()

    # 约束反例（在干净库上用测试值，不污染后续业务数据）
    with db.tx() as cur:
        cur.execute("INSERT IGNORE INTO category(category_name) VALUES ('猫'),('狗')")
        cur.execute("SELECT category_id FROM category WHERE category_name='猫'")
        cid = cur.fetchone()["category_id"]
        cur.execute("INSERT INTO breed(breed_name,category_id) VALUES ('测试品种',%s)", (cid,))

    checks = [
        ("负价格被拒", "INSERT INTO pet(pet_id,breed_id,age_months,gender,price) VALUES ('T001',1,12,'公',-1)", False),
        ("非法性别被拒", "INSERT INTO pet(pet_id,breed_id,age_months,gender,price) VALUES ('T002',1,12,'未知',100)", False),
        ("负月龄被拒", "INSERT INTO pet(pet_id,breed_id,age_months,gender,price) VALUES ('T003',1,-2,'公',100)", False),
        ("重复品种名被拒", "INSERT INTO breed(breed_name,category_id) VALUES ('测试品种',1)", False),
        ("不存在 breed_id 被拒", "INSERT INTO pet(pet_id,breed_id,age_months,gender,price) VALUES ('T004',999,12,'公',100)", False),
        ("非法角色被拒", "INSERT INTO sys_user(username,password_hash,role) VALUES ('tmp','x','BOSS')", False),
    ]
    with db.tx() as cur:
        for name, sql, expect_ok in checks:
            ok, err = try_sql(cur, sql)
            rec(name, ok == expect_ok, err or "已成功插入（预期成功）")
        cur.execute("DELETE FROM pet WHERE pet_id LIKE 'T%'")
        cur.execute("DELETE FROM breed WHERE breed_name='测试品种'")

    # uk_order_active 四条
    with db.tx() as cur:
        cur.execute("INSERT IGNORE INTO category(category_name) VALUES ('猫')")
        cur.execute("INSERT IGNORE INTO breed(breed_name,category_id) VALUES ('测试品种2',1)")
        cur.execute("SELECT breed_id FROM breed WHERE breed_name='测试品种2'")
        bid = cur.fetchone()["breed_id"]
        cur.execute("INSERT INTO pet(pet_id,breed_id,age_months,gender,price) VALUES ('TPET',%s,12,'公',1000)", (bid,))
        cur.execute("INSERT INTO sys_user(username,password_hash,role) VALUES ('tmp_order','x','CUSTOMER')")
        cur.execute("SELECT user_id FROM sys_user WHERE username='tmp_order'")
        uid = cur.fetchone()["user_id"]
    base = "INSERT INTO orders(order_no,pet_id,customer_id,amount,status,active_flag) VALUES ('%s','TPET',%d,100,'有效',%s)"

    with db.tx() as cur:
        ok1, err1 = try_sql(cur, base % ("SO-T1", uid, "1"))
        ok2, err2 = try_sql(cur, base % ("SO-T2", uid, "1"))
        rec("有效单第一条成功", ok1, err1 or "ok")
        rec("重复有效单被拒", not ok2, err2)
    with db.tx() as cur:
        ok3, err3 = try_sql(cur, base % ("SO-T3", uid, "NULL"))
        ok4, err4 = try_sql(cur, base % ("SO-T4", uid, "NULL"))
        rec("第一条取消单成功", ok3, err3 or "ok")
        rec("第二条取消单也成功（双 NULL）", ok4, err4 or "ok")
    with db.tx() as cur:
        # 先把第一条有效单取消（模拟真实业务：取消后重购）
        cur.execute("UPDATE orders SET status='已取消', active_flag=NULL WHERE order_no='SO-T1'")
        ok5, err5 = try_sql(cur, base % ("SO-T5", uid, "1"))
        rec("取消后重购成功", ok5, err5 or "ok")
        cur.execute("SELECT COUNT(*) AS n FROM orders WHERE pet_id='TPET'")
        n = cur.fetchone()["n"]
        rec("取消重购循环后结构正确", n == 4, f"orders 共 {n} 条（1 有效 + 3 NULL，重复有效单未插入）")
        cur.execute("DELETE FROM orders WHERE pet_id='TPET'")
        cur.execute("DELETE FROM pet WHERE pet_id='TPET'")
        cur.execute("DELETE FROM sys_user WHERE username='tmp_order'")
        cur.execute("DELETE FROM breed WHERE breed_name='测试品种2'")

    # EXPLAIN
    explains = []
    with db.connect() as conn:
        cur = conn.cursor()
        for label, q in [
            ("主检索（先过滤后排序）", "EXPLAIN SELECT p.pet_id FROM pet p JOIN pet_image i ON i.pet_id=p.pet_id WHERE p.status='在售' ORDER BY l2_distance(i.embedding,'[0.1]') LIMIT 10"),
            ("纯 ANN（证明向量索引）", "EXPLAIN SELECT pet_id FROM pet_image ORDER BY l2_distance(embedding,'[0.1]') APPROXIMATE LIMIT 10"),
            ("价格区间筛选", "EXPLAIN SELECT * FROM pet WHERE status='在售' AND price<5000"),
            ("客户订单查询", "EXPLAIN SELECT * FROM orders WHERE customer_id=1"),
        ]:
            try:
                cur.execute(q)
                rows = cur.fetchall()
                plan = "\n".join(str(next(iter(r.values()))) for r in rows)
            except Exception as e:
                plan = f"{type(e).__name__}: {e}"
            explains.append(f"--- {label} ---\n{plan}\n")
            print(f"[PLAN] {label}: {plan.splitlines()[3] if len(plan.splitlines())>3 else plan[:70]}")
        cur.close()

    with open(os.path.join(EV_DIR, "m1_explain.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(explains))
    with open(os.path.join(EV_DIR, "m1_constraints.txt"), "w", encoding="utf-8") as f:
        f.write("M1 约束实测\n")
        for name, ok, detail in results:
            f.write(f"{'PASS' if ok else 'FAIL'}\t{name}\t{detail}\n")

    fails = [r for r in results if not r[1]]
    print(f"\n总计 {len(results)} 项，失败 {len(fails)} 项")
    return 0 if not fails else 2


if __name__ == "__main__":
    sys.exit(main())
