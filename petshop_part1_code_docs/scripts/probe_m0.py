"""M0 能力基线探针：验证 SeekDB 嵌入式实例的 SQL / 事务 / 行锁 / 向量能力。

运行：
  PY=/Users/liyanbing/.workbuddy/binaries/python/envs/default/bin/python3
  $PY scripts/probe_m0.py

输出：
  docs/证据/m0_capability.txt
"""
import json
import os
import shutil
import sys
import time
from datetime import datetime

import pymysql
import pylibseekdb as seekdb

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_DIR = os.path.join(ROOT, "data", "seekdb_probe")
EVIDENCE = os.path.join(ROOT, "docs", "证据", "m0_capability.txt")
os.makedirs(os.path.dirname(DB_DIR), exist_ok=True)
shutil.rmtree(DB_DIR, ignore_errors=True)
os.makedirs(DB_DIR)

results = []


def record(name, ok, detail=""):
    results.append((name, "支持" if ok else "不支持", detail))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}: {detail}")


def try_sql(cur, conn, sql, expect_ok=True):
    """执行一条 SQL，返回 (是否成功, 结果/异常文本)。"""
    try:
        cur.execute(sql)
        rows = cur.fetchall() if cur.description else None
        conn.commit()
        return (True, rows)
    except Exception as e:
        conn.rollback()
        return (False, f"{type(e).__name__}: {e}")


def main():
    lines = []
    lines.append(f"M0 能力清单  时间={datetime.now().isoformat(timespec='seconds')}")
    lines.append(f"Python={sys.version.split()[0]}")
    import platform
    lines.append(f"ARCH={platform.machine()}")
    lines.append("")

    inst = seekdb.open(db_dir=DB_DIR)
    opts = inst.connection_options()
    lines.append(f"connection_options={json.dumps(opts, ensure_ascii=False)}")

    def connect():
        return pymysql.connect(
            unix_socket=opts["unix_socket"],
            user=opts["user"],
            database="test",
            autocommit=False,
        )

    c1 = connect()
    cur = c1.cursor()

    # 1. 建表 + DML
    ok, _ = try_sql(cur, c1, "CREATE TABLE probe (id INT PRIMARY KEY, v VARCHAR(32))")
    record("基础 DDL", ok, "CREATE TABLE probe")
    ok, _ = try_sql(cur, c1, "INSERT INTO probe VALUES (1,'a'),(2,'b')")
    record("基础 DML", ok, "INSERT 两行")
    ok, rows = try_sql(cur, c1, "SELECT * FROM probe ORDER BY id")
    record("基础查询", ok and rows == ((1, "a"), (2, "b")), str(rows))

    # 2. CHECK
    ok, _ = try_sql(cur, c1, "CREATE TABLE chk (id INT PRIMARY KEY, price DECIMAL(10,2) CHECK (price>0))")
    ok2, msg2 = try_sql(cur, c1, "INSERT INTO chk VALUES (1,-5)")
    record("CHECK 约束", ok and not ok2, f"负价格被拒: {str(msg2)[:90]}")

    # 3. 外键
    ok, _ = try_sql(cur, c1, "CREATE TABLE parent (id INT PRIMARY KEY)")
    try_sql(cur, c1, "INSERT INTO parent VALUES (1)")
    ok, _ = try_sql(cur, c1, "CREATE TABLE child (id INT PRIMARY KEY, pid INT, FOREIGN KEY(pid) REFERENCES parent(id))")
    ok2, msg2 = try_sql(cur, c1, "INSERT INTO child VALUES (1,999)")
    record("外键约束", ok and not ok2, f"不存在父键被拒: {str(msg2)[:90]}")

    # 4. VIEW
    ok, msg = try_sql(cur, c1, "CREATE VIEW v_probe AS SELECT id,v FROM probe")
    record("VIEW", ok, f"CREATE VIEW: {str(msg)[:90]}")

    # 5. 事务提交与回滚（注意：这里必须绕开 try_sql 的自动 commit）
    cur.execute("INSERT INTO probe VALUES (3,'commit')")
    c1.commit()
    cur.execute("SELECT COUNT(*) FROM probe WHERE id=3")
    committed = cur.fetchone()[0]
    cur.execute("INSERT INTO probe VALUES (4,'rollback')")
    c1.rollback()
    cur.execute("SELECT COUNT(*) FROM probe WHERE id=4")
    rolled = cur.fetchone()[0]
    record("事务 COMMIT/ROLLBACK", committed == 1 and rolled == 0,
           f"提交后 count={committed}, 回滚后 count={rolled}")

    # 6. 行锁 FOR UPDATE（两个独立连接）
    cur.execute("UPDATE probe SET v='lockbase' WHERE id=2")
    c1.commit()
    c2 = connect()
    cur2 = c2.cursor()
    lock_detail = []
    try:
        c1.begin()
        cur1 = c1.cursor()
        cur1.execute("SELECT v FROM probe WHERE id=2 FOR UPDATE")
        lock_detail.append("A 已持有 FOR UPDATE 行锁")
        c2.begin()
        cur2.execute("SET innodb_lock_wait_timeout=2")
        t0 = time.time()
        try:
            cur2.execute("UPDATE probe SET v='B-write' WHERE id=2")
            blocked = False
            lock_detail.append("B 在 2 秒内写入成功（未阻塞）")
        except Exception as e:
            blocked = True
            lock_detail.append(f"B 被阻塞/超时 ({time.time()-t0:.1f}s): {type(e).__name__}: {str(e)[:110]}")
        c2.rollback()
        c1.rollback()
        record("行锁 FOR UPDATE（双连接）", blocked, " | ".join(lock_detail))
    except Exception as e:
        try: c1.rollback()
        except Exception: pass
        record("行锁 FOR UPDATE（双连接）", False, f"探针异常 {type(e).__name__}: {e}")
    finally:
        c2.close()

    # 7. 组合唯一键多条 NULL（订单方案前提）
    ok, _ = try_sql(cur, c1,
        "CREATE TABLE ord_probe (id INT PRIMARY KEY, pet_id VARCHAR(8), active_flag TINYINT NULL, "
        "UNIQUE KEY uk (pet_id, active_flag))")
    r1, _ = try_sql(cur, c1, "INSERT INTO ord_probe VALUES (1,'P001',1)")
    r2, msg2 = try_sql(cur, c1, "INSERT INTO ord_probe VALUES (2,'P001',1)")
    r3, _ = try_sql(cur, c1, "INSERT INTO ord_probe VALUES (3,'P001',NULL)")
    r4, _ = try_sql(cur, c1, "INSERT INTO ord_probe VALUES (4,'P001',NULL)")
    record("唯一键双 1 被拒", r1 and not r2, str(msg2)[:90])
    record("唯一键双 NULL 允许", r3 and r4, "两条 active_flag=NULL 均插入成功")
    cur.execute("SELECT COUNT(*) FROM ord_probe")
    record("取消重购可循环", cur.fetchone()[0] == 3, "表内 3 条：1 有效 + 2 条 NULL（重复有效单被拒）")

    # 8. 向量表 / 索引 / 检索 / 增删改
    ok, _ = try_sql(cur, c1, "CREATE TABLE vec_probe (id INT PRIMARY KEY, emb VECTOR(4) NOT NULL)")
    ok_i, msg_i = try_sql(cur, c1,
        "CREATE VECTOR INDEX idx_vec_probe ON vec_probe (emb) WITH (distance=l2, type=hnsw, lib=vsag)")
    record("向量表 VECTOR(512) 同类语法", ok, "VECTOR(4) 探针（512 维语法同构）")
    record("向量索引 HNSW", ok_i, str(msg_i)[:90])
    try_sql(cur, c1, "INSERT INTO vec_probe VALUES (1,'[0.1,0.2,0.3,0.4]')")
    cur.execute("SELECT id, l2_distance(emb,'[0.1,0.2,0.3,0.4]') AS d FROM vec_probe ORDER BY d")
    d0 = cur.fetchall()
    try_sql(cur, c1, "UPDATE vec_probe SET emb='[0.9,0.1,0.2,0.1]' WHERE id=1")
    cur.execute("SELECT id, l2_distance(emb,'[0.1,0.2,0.3,0.4]') AS d FROM vec_probe ORDER BY d")
    d1 = cur.fetchall()
    try_sql(cur, c1, "DELETE FROM vec_probe WHERE id=1")
    cur.execute("SELECT COUNT(*) FROM vec_probe")
    cnt = cur.fetchone()[0]
    record("向量新增/替换/删除", d0[0][1] == 0 and d1[0][1] > 0 and cnt == 0,
           f"新增 d={d0[0][1]:.4f}, 替换后 d={d1[0][1]:.4f}, 删除后 count={cnt}")

    # 9. ANN + EXPLAIN
    try_sql(cur, c1, "INSERT INTO vec_probe VALUES (2,'[0.1,0.2,0.3,0.4]')")
    try_sql(cur, c1, "INSERT INTO vec_probe VALUES (3,'[0.9,0.1,0.2,0.1]')")
    cur.execute("EXPLAIN SELECT id, l2_distance(emb,'[0.1,0.2,0.3,0.4]') AS d FROM vec_probe ORDER BY d APPROXIMATE LIMIT 2")
    plan = "\n".join(str(r[0]) for r in cur.fetchall())
    record("纯 ANN 走向量索引", "VECTOR INDEX SCAN" in plan, plan.splitlines()[3] if len(plan.splitlines()) > 3 else plan[:90])

    # 10. 聚合 + JOIN（主链路会用到）
    ok, rows = try_sql(cur, c1,
        "SELECT p.id, o.id FROM probe p LEFT JOIN ord_probe o ON p.id=o.id ORDER BY p.id")
    record("JOIN", ok, f"{len(rows or [])} rows")
    ok, rows = try_sql(cur, c1, "SELECT active_flag, COUNT(*) FROM ord_probe GROUP BY active_flag")
    record("聚合 GROUP BY", ok, str(rows))

    # 11. CLIP（如已安装）
    try:
        import numpy as np
        import torch
        from transformers import CLIPModel, CLIPProcessor
        from PIL import Image
        model = CLIPModel.from_pretrained("openai/clip-vit-base-patch32")
        proc = CLIPProcessor.from_pretrained("openai/clip-vit-base-patch32")
        img = Image.new("RGB", (224, 224), (120, 130, 140))
        inputs = proc(images=img, return_tensors="pt")
        with torch.no_grad():
            v = model.get_image_features(**inputs).numpy()
        ok = v.shape == (1, 512)
        record("CLIP 512 维", ok, f"shape={v.shape}")
        if ok:
            lines.append(f"CLIP dtype={v.dtype}, norm={float(np.linalg.norm(v)):.4f}")
    except Exception as e:
        record("CLIP 512 维", False, f"未安装或模型不可用: {type(e).__name__}: {str(e)[:120]}")

    c1.close()
    inst.close()

    lines.append("")
    for name, status, detail in results:
        lines.append(f"{status}\t{name}\t{detail}")
    os.makedirs(os.path.dirname(EVIDENCE), exist_ok=True)
    with open(EVIDENCE, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(f"\n证据已写入 {EVIDENCE}")
    fails = [r for r in results if r[1] == "不支持"]
    print(f"总计 {len(results)} 项，不支持 {len(fails)} 项")
    return 0 if not fails else 2


if __name__ == "__main__":
    sys.exit(main())
