"""M5 检索效果量化：12 张未入库同品种图，统计 Top-3 同品种命中率 + 并发下单验证。"""
import glob
import os
import sys

import db
import embed
from services import search_service
from services import order_service
from errors import BizError

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EV = os.path.join(ROOT, "docs", "证据", "m5_recall.csv")
os.makedirs(os.path.dirname(EV), exist_ok=True)


def main():
    # 建立 file_path → breed_name 映射
    with db.connect() as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT i.file_path, b.breed_name FROM pet_image i
                           JOIN pet p ON i.pet_id=p.pet_id JOIN breed b ON p.breed_id=b.breed_id""")
            fp2breed = {r["file_path"]: r["breed_name"] for r in cur.fetchall()}

    qs = sorted(glob.glob(os.path.join(ROOT, "data", "test_queries", "*.jpg")))
    rows, hits = [], 0
    for q in qs:
        true_name = os.path.basename(q).split("_", 1)[1].replace(".jpg", "")
        # Oxford 英文名 → 中文
        try:
            from scripts.prepare_from_parquet import BREEDS
            zh = next(z for e, z, *_ in BREEDS if e == true_name)
        except Exception:
            zh = true_name
        vec = embed.encode_file(q)
        res = search_service.search(vec, role="ADMIN", status="全部")
        top3 = res[:3]
        same = sum(1 for r in top3 if r["breed_name"] == zh)
        ok = same >= 1
        hits += ok
        rows.append((os.path.basename(q), zh, "|".join(r["breed_name"] for r in top3), same, ok))
        print(f"[{'HIT' if ok else 'MISS'}] {os.path.basename(q)} 真实={zh} Top3={[r['breed_name'] for r in top3]}")

    rate = hits / len(qs) if qs else 0
    with open(EV, "w", encoding="utf-8") as f:
        f.write("query,true_breed,top3_breeds,same_in_top3,hit\n")
        for r in rows:
            f.write(",".join(str(x) for x in r) + "\n")
        f.write(f"# Top-3 同品种命中率: {hits}/{len(qs)} = {rate:.1%}\n")
    print(f"\n命中率 {hits}/{len(qs)} = {rate:.1%}")

    # 并发下单：找一只在售宠物，模拟两个事务同时抢
    import threading
    with db.connect() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT pet_id FROM pet WHERE status='在售' LIMIT 1")
            pid = cur.fetchone()["pet_id"]
    results = []
    def buyer():
        try:
            order_service.create_order(1, pid)
            results.append("OK")
        except Exception as e:
            results.append(f"FAIL:{type(e).__name__}:{str(e)[:60]}")
    ts = [threading.Thread(target=buyer) for _ in range(2)]
    for t in ts: t.start()
    for t in ts: t.join()
    with db.connect() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) n FROM orders WHERE pet_id=%s AND status='有效'", (pid,))
            n = cur.fetchone()["n"]
    print(f"并发下单: {results}, 有效订单数={n}")
    with open(EV, "a", encoding="utf-8") as f:
        f.write(f"# 并发下单 pet={pid}: {results}, 有效订单数={n}\n")
    return 0 if n == 1 else 2


if __name__ == "__main__":
    sys.exit(main())
