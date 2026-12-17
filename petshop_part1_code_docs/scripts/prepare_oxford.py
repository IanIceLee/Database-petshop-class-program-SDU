"""Oxford-IIIT Pet → 30 只宠物图片 + pets_meta.json。

取 12 个品种（猫 6 / 狗 6），每品种 2~3 只，统一转 224×224 RGB JPG，
命名 P001.jpg ~ P030.jpg；P030 故意不配图（测「图片缺失」）。
另从同品种的**其他**图片里抽 6 张，作为未入库的检索测试集。
"""
import json
import os
import random
import shutil
from PIL import Image

import config

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW_IMAGES = os.path.join(ROOT, "data", "raw", "images")
TEST_DIR = os.path.join(ROOT, "data", "test_queries")
META_PATH = os.path.join(ROOT, "data", "pets_meta.json")

# (Oxford 目录名前缀, 中文品种, 分类, 最低价, 最高价, 计划只数)
BREEDS = [
    ("Ragdoll", "布偶猫", "猫", 5000, 9000, 3),
    ("British_Shorthair", "英国短毛猫", "猫", 3000, 6000, 3),
    ("Maine_Coon", "缅因猫", "猫", 6000, 12000, 2),
    ("Persian", "波斯猫", "猫", 4000, 8000, 2),
    ("Siamese", "暹罗猫", "猫", 2000, 4000, 3),
    ("Bengal", "孟加拉豹猫", "猫", 6000, 15000, 2),
    ("beagle", "比格犬", "狗", 2000, 4000, 3),
    ("pug", "巴哥犬", "狗", 2500, 5000, 2),
    ("samoyed", "萨摩耶", "狗", 3000, 6000, 3),
    ("pomeranian", "博美犬", "狗", 2000, 4500, 3),
    ("shiba_inu", "柴犬", "狗", 4000, 8000, 2),
    ("chihuahua", "吉娃娃", "狗", 2000, 4000, 2),
]
HEALTH_NOTES = ["疫苗齐全", "已驱虫", "轻微皮肤病已治愈", "健康", "需定期复查"]
NAMES = ["团团", "豆豆", "可乐", "米粒", "小宝", "毛球", "阿福", "糖糖", "皮皮", "点点"]


def center_crop_224(img):
    img = img.convert("RGB")
    w, h = img.size
    scale = 256.0 / min(w, h)
    nw, nh = round(w * scale), round(h * scale)
    img = img.resize((nw, nh), Image.Resampling.LANCZOS)
    left, top = (nw - 224) // 2, (nh - 224) // 2
    return img.crop((left, top, left + 224, top + 224))


def main():
    rnd = random.Random(20261125)
    os.makedirs(config.PET_IMAGE_DIR, exist_ok=True)
    os.makedirs(TEST_DIR, exist_ok=True)

    pets = []
    breeds = []
    categories = []
    seq = 0
    test_seq = 0

    for cat_name in ("猫", "狗"):
        categories.append({"category_name": cat_name, "note": f"{cat_name}类宠物"})
    cat_ids = {"猫": 1, "狗": 2}

    for idx, (prefix, zh, cat, pmin, pmax, count) in enumerate(BREEDS, start=1):
        breeds.append({"breed_name": zh, "category_name": cat, "note": f"Oxford: {prefix}"})
        # Oxford 文件名：<prefix>_<num>.jpg，猫大写狗小写
        candidates = sorted(
            f for f in os.listdir(RAW_IMAGES)
            if f.startswith(prefix + "_") and f.lower().endswith(".jpg")
        )
        if len(candidates) < count + 1:
            raise RuntimeError(f"{prefix}: 图片数量不足 {count}+1，实际 {len(candidates)}")
        picked = rnd.sample(candidates, count + 1)  # 多取 1 张作未入库测试图

        for j, fname in enumerate(picked[:count]):
            seq += 1
            pet_id = f"P{seq:03d}"
            src = os.path.join(RAW_IMAGES, fname)
            with Image.open(src) as im:
                out = center_crop_224(im)
                out.save(os.path.join(config.PET_IMAGE_DIR, f"{pet_id}.jpg"),
                         "JPEG", quality=88)
            # P030 不配图：最后一只（seq=30）不生成 pet_image
            has_image = seq != 30
            price = round(rnd.uniform(pmin, pmax), 2)
            age = rnd.choice([3, 6, 9, 12, 18, 24, 36])
            pets.append({
                "pet_id": pet_id,
                "breed_name": zh,
                "pet_name": rnd.choice(NAMES),
                "age_months": age,
                "gender": "公" if seq % 2 else "母",
                "price": price,
                "health_note": rnd.choice(HEALTH_NOTES),
                "status": "在售",
                "image_file": f"{pet_id}.jpg" if has_image else None,
            })

        # 未入库的同品种测试图
        test_fname = picked[count]
        test_seq += 1
        with Image.open(os.path.join(RAW_IMAGES, test_fname)) as im:
            center_crop_224(im).save(
                os.path.join(TEST_DIR, f"q{test_seq:02d}_{prefix}.jpg"), "JPEG", quality=88)

    # 状态编排：2 只已售（P003、P012）、1 只下架（P020）、P030 无图
    by_id = {p["pet_id"]: p for p in pets}
    by_id["P003"]["status"] = "已售"
    by_id["P012"]["status"] = "已售"
    by_id["P020"]["status"] = "下架"

    users = []
    # 3 个业务角色
    users.append({"username": "admin", "password": "admin123", "role": "ADMIN", "real_name": "店长"})
    users.append({"username": "staff", "password": "staff123", "role": "STAFF", "real_name": "小李"})
    customers = ["alice", "bob", "carol", "dave", "erin", "frank", "grace", "heidi", "ivan", "judy", "kate"]
    for name in customers:
        users.append({"username": name, "password": "123456", "role": "CUSTOMER", "real_name": name})

    # 3 笔订单：2 有效（对应 2 只已售）+ 1 取消（alice 的历史单，宠物仍在售）
    orders = [
        {"order_no": "SO20261125-0001", "pet_id": "P003", "customer": "bob", "status": "有效"},
        {"order_no": "SO20261125-0002", "pet_id": "P012", "customer": "carol", "status": "有效"},
        {"order_no": "SO20261124-0003", "pet_id": "P005", "customer": "alice", "status": "已取消"},
    ]

    meta = {
        "categories": categories,
        "breeds": breeds,
        "pets": pets,
        "users": users,
        "orders": orders,
    }
    with open(META_PATH, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)

    assert len(pets) == 30, len(pets)
    assert sum(1 for p in pets if p["image_file"]) == 29
    assert sum(1 for p in pets if p["status"] == "已售") == 2
    assert len(orders) == 3
    print(f"OK: {len(pets)} 只宠物, 29 张图, {len(breeds)} 品种, {len(users)} 用户, 3 订单")
    print(f"图片目录: {config.PET_IMAGE_DIR}")
    print(f"测试图: {TEST_DIR} ({test_seq} 张)")
    print(f"元数据: {META_PATH}")


if __name__ == "__main__":
    main()
