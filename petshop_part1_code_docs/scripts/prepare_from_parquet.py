"""从 HuggingFace parquet 镜像提取 Oxford-IIIT Pet 图片（备用快速路径）。

数据列：image (dict: bytes/path), label (int), image_id (str), label_cat_dog (int)。
输出与 prepare_oxford.py 完全一致：static/pets/P001.jpg... + data/pets_meta.json + data/test_queries/
"""
import io
import json
import os
import random

import pyarrow.parquet as pq
from PIL import Image

import config

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PARQUET = os.path.join(ROOT, "data", "raw", "hf_train.parquet")
TEST_DIR = os.path.join(ROOT, "data", "test_queries")
META_PATH = os.path.join(ROOT, "data", "pets_meta.json")

LABELS = ['abyssinian','american_bulldog','american_pit_bull_terrier','basset_hound','beagle',
'bengal','birman','bombay','boxer','british_shorthair','chihuahua','egyptian_mau',
'english_cocker_spaniel','english_setter','german_shorthaired','great_pyrenees','havanese',
'japanese_chin','keeshond','leonberger','maine_coon','miniature_pinscher','newfoundland',
'persian','pomeranian','pug','ragdoll','russian_blue','saint_bernard','samoyed',
'scottish_terrier','shiba_inu','siamese','sphynx','staffordshire_bull_terrier',
'wheaten_terrier','yorkshire_terrier']

BREEDS = [
    ('ragdoll', '布偶猫', '猫', 5000, 9000, 3),
    ('british_shorthair', '英国短毛猫', '猫', 3000, 6000, 3),
    ('maine_coon', '缅因猫', '猫', 6000, 12000, 2),
    ('persian', '波斯猫', '猫', 4000, 8000, 2),
    ('siamese', '暹罗猫', '猫', 2000, 4000, 3),
    ('bengal', '孟加拉豹猫', '猫', 6000, 15000, 2),
    ('beagle', '比格犬', '狗', 2000, 4000, 3),
    ('pug', '巴哥犬', '狗', 2500, 5000, 2),
    ('samoyed', '萨摩耶', '狗', 3000, 6000, 3),
    ('pomeranian', '博美犬', '狗', 2000, 4500, 3),
    ('shiba_inu', '柴犬', '狗', 4000, 8000, 2),
    ('chihuahua', '吉娃娃', '狗', 2000, 4000, 2),
]
HEALTH = ['疫苗齐全','已驱虫','轻微皮肤病已治愈','健康','需定期复查']
NAMES = ['团团','豆豆','可乐','米粒','小宝','毛球','阿福','糖糖','皮皮','点点']


def crop224(img):
    img = img.convert('RGB')
    w, h = img.size
    s = 256.0 / min(w, h)
    nw, nh = round(w*s), round(h*s)
    img = img.resize((nw, nh), Image.Resampling.LANCZOS)
    l, t = (nw-224)//2, (nh-224)//2
    return img.crop((l, t, l+224, t+224))


def main():
    rnd = random.Random(20261125)
    os.makedirs(config.PET_IMAGE_DIR, exist_ok=True)
    os.makedirs(TEST_DIR, exist_ok=True)

    table = pq.read_table(PARQUET, columns=['image','label','image_id'])
    by_label = {}
    for row in table.to_pylist():
        lab = row['label']
        by_label.setdefault(lab, []).append(row)
    print('parquet rows', table.num_rows, 'labels', len(by_label))

    pets, breeds, categories = [], [], []
    for c in ('猫','狗'):
        categories.append({'category_name': c, 'note': f'{c}类宠物'})
    seq = tq = 0

    for prefix, zh, cat, pmin, pmax, count in BREEDS:
        li = LABELS.index(prefix)
        breeds.append({'breed_name': zh, 'category_name': cat, 'note': f'Oxford: {prefix}'})
        rows = by_label[li]
        if len(rows) < count + 1:
            raise RuntimeError(f'{prefix}: 仅 {len(rows)} 张')
        picked = rnd.sample(rows, count + 1)

        for r in picked[:count]:
            seq += 1
            pet_id = f'P{seq:03d}'
            im = Image.open(io.BytesIO(r['image']['bytes']))
            crop224(im).save(os.path.join(config.PET_IMAGE_DIR, f'{pet_id}.jpg'), 'JPEG', quality=88)
            has_image = seq != 30
            pets.append({
                'pet_id': pet_id, 'breed_name': zh, 'pet_name': rnd.choice(NAMES),
                'age_months': rnd.choice([3,6,9,12,18,24,36]),
                'gender': '公' if seq % 2 else '母',
                'price': round(rnd.uniform(pmin, pmax), 2),
                'health_note': rnd.choice(HEALTH), 'status': '在售',
                'image_file': f'{pet_id}.jpg' if has_image else None,
            })
        # 未入库测试图
        tq += 1
        r = picked[count]
        im = Image.open(io.BytesIO(r['image']['bytes']))
        crop224(im).save(os.path.join(TEST_DIR, f'q{tq:02d}_{prefix}.jpg'), 'JPEG', quality=88)

    for pid in ('P003','P012'):
        next(p for p in pets if p['pet_id']==pid)['status'] = '已售'
    next(p for p in pets if p['pet_id']=='P020')['status'] = '下架'

    users = [
        {'username':'admin','password':'admin123','role':'ADMIN','real_name':'店长'},
        {'username':'staff','password':'staff123','role':'STAFF','real_name':'小李'},
    ]
    for n in ['alice','bob','carol','dave','erin','frank','grace','heidi','ivan','judy','kate']:
        users.append({'username':n,'password':'123456','role':'CUSTOMER','real_name':n})

    orders = [
        {'order_no':'SO20261125-0001','pet_id':'P003','customer':'bob','status':'有效'},
        {'order_no':'SO20261125-0002','pet_id':'P012','customer':'carol','status':'有效'},
        {'order_no':'SO20261124-0003','pet_id':'P005','customer':'alice','status':'已取消'},
    ]
    meta = {'categories':categories,'breeds':breeds,'pets':pets,'users':users,'orders':orders}
    json.dump(meta, open(META_PATH,'w',encoding='utf-8'), ensure_ascii=False, indent=2)

    assert len(pets)==30 and sum(1 for p in pets if p['image_file'])==29
    print(f'OK: {len(pets)} pets, 29 images, {len(breeds)} breeds, {len(users)} users, 3 orders')
    print(f'test queries: {tq}')


if __name__ == '__main__':
    main()
