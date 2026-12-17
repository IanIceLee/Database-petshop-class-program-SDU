"""公开页面：首页、宠物列表与详情。"""
import math

from flask import Blueprint, render_template, request

import config
import db
from errors import BizError

bp = Blueprint("public", __name__)


def build_filters(args, role=None):
    """构造筛选 WHERE 与参数；CUSTOMER/访客强制在售，STAFF 可按状态筛。"""
    where, params = [], []
    status = args.get("status", "在售")
    if role not in ("STAFF", "ADMIN"):
        status = "在售"
    if status and status != "全部":
        where.append("p.status = %s")
        params.append(status)
    for key, col in [("breed_id", "p.breed_id"), ("category_id", "p.category_id")]:
        v = args.get(key)
        if v and v.isdigit():
            where.append(f"{col} = %s")
            params.append(int(v))
    for key, col, op in [("min_price", "p.price", ">="), ("max_price", "p.price", "<="),
                         ("min_age", "p.age_months", ">="), ("max_age", "p.age_months", "<=")]:
        v = args.get(key)
        if v:
            try:
                params.append(float(v))
            except ValueError:
                raise BizError("E3001", f"{key} 必须是数字")
            where.append(f"{col} {op} %s")
    return where, params, status


@bp.route("/")
def index():
    with db.connect() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM v_pet_full WHERE status='在售' ORDER BY pet_id LIMIT 8")
            pets = cur.fetchall()
    return render_template("index.html", pets=pets)


@bp.route("/pets")
def pets():
    from security import current_user
    u = current_user()
    role = u["role"] if u else None
    where, params, status = build_filters(request.args, role)
    clause = (" WHERE " + " AND ".join(where)) if where else ""
    page = max(1, int(request.args.get("page", 1) or 1))
    with db.connect() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) n FROM v_pet_full p" + clause, params)
            total = cur.fetchone()["n"]
            cur.execute("SELECT * FROM v_pet_full p" + clause +
                        " ORDER BY p.pet_id LIMIT %s OFFSET %s",
                        params + [config.PAGE_SIZE, (page-1)*config.PAGE_SIZE])
            rows = cur.fetchall()
            cur.execute("SELECT breed_id, breed_name, category_id FROM breed ORDER BY breed_id")
            breeds = cur.fetchall()
            cur.execute("SELECT * FROM category ORDER BY category_id")
            cats = cur.fetchall()
    return render_template("pets/list.html", pets=rows, breeds=breeds, cats=cats,
                           total=total, pages=math.ceil(total/config.PAGE_SIZE) or 1,
                           page=page, status=status, role=role, args=request.args)


@bp.route("/pets/<pet_id>")
def detail(pet_id):
    from security import current_user
    u = current_user()
    role = u["role"] if u else None
    with db.connect() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM v_pet_full WHERE pet_id=%s", (pet_id,))
            pet = cur.fetchone()
            cur.execute("SELECT COUNT(*) n FROM orders WHERE pet_id=%s AND status='有效'", (pet_id,))
            has_order = cur.fetchone()["n"] > 0
    if not pet:
        raise BizError("E1001", "该宠物不存在", 404)
    if role not in ("STAFF", "ADMIN") and pet["status"] != "在售":
        raise BizError("E1001", "该宠物不存在或已下架", 404)
    return render_template("pets/detail.html", pet=pet, role=role, has_order=has_order)
