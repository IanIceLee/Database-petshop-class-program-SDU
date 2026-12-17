"""后台管理：分类/品种/宠物/客户/订单/统计。"""
import os
import uuid

from flask import Blueprint, flash, redirect, render_template, request, url_for
from PIL import Image
from pymysql.err import IntegrityError as DBIntegrityError
from werkzeug.security import generate_password_hash

import config
import db
import embed
import validators
from errors import BizError
from security import require_role

bp = Blueprint("admin", __name__)


@bp.route("/admin")
@require_role("STAFF", "ADMIN")
def dashboard():
    with db.connect() as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT (SELECT COUNT(*) FROM pet) pets,
                           (SELECT COUNT(*) FROM pet WHERE status='在售') avail,
                           (SELECT COUNT(*) FROM orders WHERE status='有效') orders,
                           (SELECT COALESCE(SUM(amount),0) FROM orders WHERE status='有效') sales""")
            stats = cur.fetchone()
    return render_template("admin/dashboard.html", stats=stats)


# ---------- 分类 ----------
@bp.route("/admin/categories", methods=["GET", "POST"])
@require_role("STAFF", "ADMIN")
def categories():
    if request.method == "POST":
        name = (request.form.get("category_name") or "").strip()
        if not name:
            raise BizError("E3001", "分类名不能为空")
        with db.tx() as cur:
            cur.execute("INSERT INTO category(category_name,note) VALUES (%s,%s)",
                        (name, request.form.get("note")))
        flash("分类已新增")
        return redirect(url_for("admin.categories"))
    with db.connect() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM category ORDER BY category_id")
            rows = cur.fetchall()
    return render_template("admin/categories.html", rows=rows)


@bp.route("/admin/categories/<int:cid>/delete", methods=["POST"])
@require_role("STAFF", "ADMIN")
def category_delete(cid):
    with db.tx() as cur:
        cur.execute("SELECT COUNT(*) n FROM breed WHERE category_id=%s", (cid,))
        if cur.fetchone()["n"] > 0:
            raise BizError("E1006", "该分类下还有品种，不能删除", 409)
        cur.execute("DELETE FROM category WHERE category_id=%s", (cid,))
    flash("分类已删除")
    return redirect(url_for("admin.categories"))


# ---------- 品种 ----------
@bp.route("/admin/breeds", methods=["GET", "POST"])
@require_role("STAFF", "ADMIN")
def breeds():
    if request.method == "POST":
        name = (request.form.get("breed_name") or "").strip()
        cid = request.form.get("category_id")
        if not name or not cid:
            raise BizError("E3001", "品种名与分类不能为空")
        with db.tx() as cur:
            cur.execute("INSERT INTO breed(breed_name,category_id,note) VALUES (%s,%s,%s)",
                        (name, int(cid), request.form.get("note")))
        flash("品种已新增")
        return redirect(url_for("admin.breeds"))
    with db.connect() as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT b.*, c.category_name FROM breed b
                           JOIN category c ON b.category_id=c.category_id ORDER BY b.breed_id""")
            rows = cur.fetchall()
            cur.execute("SELECT * FROM category ORDER BY category_id")
            cats = cur.fetchall()
    return render_template("admin/breeds.html", rows=rows, cats=cats)


@bp.route("/admin/breeds/<int:bid>/delete", methods=["POST"])
@require_role("STAFF", "ADMIN")
def breed_delete(bid):
    with db.tx() as cur:
        cur.execute("SELECT COUNT(*) n FROM pet WHERE breed_id=%s", (bid,))
        if cur.fetchone()["n"] > 0:
            raise BizError("E1006", "该品种下还有宠物，不能删除", 409)
        cur.execute("DELETE FROM breed WHERE breed_id=%s", (bid,))
    flash("品种已删除")
    return redirect(url_for("admin.breeds"))


# ---------- 宠物 ----------
@bp.route("/admin/pets")
@require_role("STAFF", "ADMIN")
def pets():
    with db.connect() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM v_pet_full ORDER BY pet_id")
            rows = cur.fetchall()
    return render_template("admin/pets.html", rows=rows)


def _save_image(file_storage):
    """校验并保存到新路径，返回相对路径与向量；调用方负责失败时清理。"""
    if not file_storage or not file_storage.filename:
        return None, None
    ext = os.path.splitext(file_storage.filename)[1].lower()
    if ext not in config.ALLOWED_IMAGE_EXT:
        raise BizError("E2001", "仅支持 JPG/PNG 图片")
    data = file_storage.read()
    if len(data) > config.MAX_UPLOAD_BYTES:
        raise BizError("E2002", "图片过大，请压缩后重试")
    from io import BytesIO
    try:
        img = Image.open(BytesIO(data))
        img.verify()
    except Exception:
        raise BizError("E2003", "图片文件已损坏")
    with Image.open(BytesIO(data)) as im:
        vec = embed.encode_image(im)
    name = f"{uuid.uuid4().hex}{ext}"
    path = os.path.join(config.PET_IMAGE_DIR, name)
    with open(path, "wb") as out:
        out.write(data)
    return "pets/" + name, vec


@bp.route("/admin/pets/new", methods=["GET", "POST"])
@require_role("STAFF", "ADMIN")
def pet_new():
    with db.connect() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM breed ORDER BY breed_id")
            breeds = cur.fetchall()
    if request.method == "POST":
        pid = (request.form.get("pet_id") or "").strip()
        try:
            age = int(request.form.get("age_months"))
            price = float(request.form.get("price"))
        except (TypeError, ValueError):
            raise BizError("E3001", "月龄与价格必须是数字")
        if not pid or age < 0 or price <= 0:
            raise BizError("E3001", "编号/月龄/价格填写不合法")
        rel, vec = _save_image(request.files.get("image"))
        with db.tx() as cur:
            cur.execute("""INSERT INTO pet(pet_id,breed_id,pet_name,age_months,gender,price,health_note,status)
                           VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
                        (pid, int(request.form["breed_id"]), request.form.get("pet_name"),
                         age, request.form.get("gender"), price,
                         request.form.get("health_note"), request.form.get("status", "在售")))
            if rel and vec is not None:
                cur.execute("INSERT INTO pet_image(pet_id,file_path,embedding) VALUES (%s,%s,%s)",
                            (pid, rel, embed.to_sql_literal(vec)))
        flash("宠物已新增，检索数据已同步")
        return redirect(url_for("admin.pets"))
    return render_template("admin/pet_form.html", pet=None, breeds=breeds)


@bp.route("/admin/pets/<pet_id>/edit", methods=["GET", "POST"])
@require_role("STAFF", "ADMIN")
def pet_edit(pet_id):
    with db.connect() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM pet WHERE pet_id=%s", (pet_id,))
            pet = cur.fetchone()
            cur.execute("SELECT * FROM breed ORDER BY breed_id")
            breeds = cur.fetchall()
            cur.execute("SELECT file_path FROM pet_image WHERE pet_id=%s", (pet_id,))
            img = cur.fetchone()
    if not pet:
        raise BizError("E1001", "宠物不存在", 404)
    if request.method == "POST":
        try:
            age = int(request.form.get("age_months"))
            price = float(request.form.get("price"))
        except (TypeError, ValueError):
            raise BizError("E3001", "月龄与价格必须是数字")
        if age < 0 or price <= 0:
            raise BizError("E3001", "月龄/价格不合法")
        # 换图：先写新路径，提交成功后删旧图；失败则删新图
        new_rel, vec = _save_image(request.files.get("image"))
        old_rel = img["file_path"] if img else None
        try:
            with db.tx() as cur:
                cur.execute("""UPDATE pet SET breed_id=%s,pet_name=%s,age_months=%s,gender=%s,
                               price=%s,health_note=%s WHERE pet_id=%s""",
                            (int(request.form["breed_id"]), request.form.get("pet_name"), age,
                             request.form.get("gender"), price, request.form.get("health_note"), pet_id))
                if new_rel and vec is not None:
                    cur.execute("""INSERT INTO pet_image(pet_id,file_path,embedding)
                                   VALUES (%s,%s,%s)
                                   ON DUPLICATE KEY UPDATE file_path=VALUES(file_path),
                                   embedding=VALUES(embedding), updated_at=NOW()""",
                                (pet_id, new_rel, embed.to_sql_literal(vec)))
        except Exception:
            if new_rel:
                os.remove(os.path.join(config.ROOT, "static", new_rel))
            raise
        if new_rel and old_rel and new_rel != old_rel:
            os.remove(os.path.join(config.ROOT, "static", old_rel))
        flash("宠物已更新，检索数据已同步")
        return redirect(url_for("admin.pets"))
    pet["image_path"] = img["file_path"] if img else None
    return render_template("admin/pet_form.html", pet=pet, breeds=breeds)


@bp.route("/admin/pets/<pet_id>/status", methods=["POST"])
@require_role("STAFF", "ADMIN")
def pet_status(pet_id):
    target = request.form.get("status")
    if target not in ("在售", "下架"):
        raise BizError("E1008", "已售状态由订单驱动，请通过取消订单恢复在售", 409)
    with db.tx() as cur:
        cur.execute("SELECT status FROM pet WHERE pet_id=%s FOR UPDATE", (pet_id,))
        p = cur.fetchone()
        if not p:
            raise BizError("E1001", "宠物不存在", 404)
        if p["status"] == "已售":
            raise BizError("E1008", "已售状态由订单驱动，请通过取消订单恢复在售", 409)
        if target == "下架":
            cur.execute("SELECT COUNT(*) n FROM orders WHERE pet_id=%s AND status='有效'", (pet_id,))
            if cur.fetchone()["n"] > 0:
                raise BizError("E1007", "该宠物已有有效订单，请先取消订单再下架", 409)
        cur.execute("UPDATE pet SET status=%s WHERE pet_id=%s", (target, pet_id))
    flash(f"状态已改为 {target}")
    return redirect(url_for("admin.pets"))


@bp.route("/admin/pets/<pet_id>/delete", methods=["POST"])
@require_role("ADMIN")
def pet_delete(pet_id):
    with db.tx() as cur:
        cur.execute("SELECT COUNT(*) n FROM orders WHERE pet_id=%s", (pet_id,))
        if cur.fetchone()["n"] > 0:
            raise BizError("E1006", "该宠物有关联订单，不能删除", 409)
        cur.execute("SELECT file_path FROM pet_image WHERE pet_id=%s", (pet_id,))
        img = cur.fetchone()
        cur.execute("DELETE FROM pet_image WHERE pet_id=%s", (pet_id,))
        cur.execute("DELETE FROM pet WHERE pet_id=%s", (pet_id,))
    if img:
        os.remove(os.path.join(config.ROOT, "static", img["file_path"]))
    flash("宠物及其检索数据已删除")
    return redirect(url_for("admin.pets"))


# ---------- 客户 ----------
@bp.route("/admin/customers", methods=["GET", "POST"])
@require_role("STAFF", "ADMIN")
def customers():
    if request.method == "POST":
        uname = (request.form.get("username") or "").strip()
        pwd = request.form.get("password") or ""
        real_name = (request.form.get("real_name") or "").strip()
        phone = (request.form.get("phone") or "").strip()
        msg = (validators.validate_username(uname)
               or validators.validate_password(pwd)
               or validators.validate_real_name(real_name)
               or validators.validate_phone(phone))
        if msg:
            raise BizError("E3001", msg)
        try:
            with db.tx() as cur:
                cur.execute("""INSERT INTO sys_user(username,password_hash,role,real_name,phone)
                               VALUES (%s,%s,'CUSTOMER',%s,%s)""",
                            (uname, generate_password_hash(pwd),
                             real_name or None, phone or None))
        except DBIntegrityError as e:
            if e.args and e.args[0] == 1062:
                raise BizError("E4001", "该用户名已被注册", 409)
            raise
        flash("客户已新增")
        return redirect(url_for("admin.customers"))
    kw = request.args.get("kw", "")
    with db.connect() as conn:
        with conn.cursor() as cur:
            if kw:
                cur.execute("""SELECT * FROM sys_user WHERE role='CUSTOMER'
                               AND (username LIKE %s OR phone LIKE %s) ORDER BY user_id""",
                            (f"%{kw}%", f"%{kw}%"))
            else:
                cur.execute("SELECT * FROM sys_user WHERE role='CUSTOMER' ORDER BY user_id")
            rows = cur.fetchall()
    return render_template("admin/customers.html", rows=rows, kw=kw)


@bp.route("/admin/customers/<int:uid>/edit", methods=["POST"])
@require_role("STAFF", "ADMIN")
def customer_edit(uid):
    real_name = (request.form.get("real_name") or "").strip()
    phone = (request.form.get("phone") or "").strip()
    msg = validators.validate_real_name(real_name) or validators.validate_phone(phone)
    if msg:
        raise BizError("E3001", msg)
    with db.tx() as cur:
        cur.execute("UPDATE sys_user SET real_name=%s, phone=%s WHERE user_id=%s AND role='CUSTOMER'",
                    (real_name or None, phone or None, uid))
    flash("客户资料已更新")
    return redirect(url_for("admin.customers"))


# ---------- 订单与统计 ----------
@bp.route("/admin/orders")
@require_role("STAFF", "ADMIN")
def all_orders():
    with db.connect() as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT o.*, p.pet_name, b.breed_name, u.username AS customer
                           FROM orders o
                           JOIN pet p ON o.pet_id=p.pet_id
                           JOIN breed b ON p.breed_id=b.breed_id
                           JOIN sys_user u ON o.customer_id=u.user_id
                           ORDER BY o.created_at DESC""")
            rows = cur.fetchall()
    return render_template("admin/orders.html", rows=rows)


@bp.route("/admin/stats")
@require_role("STAFF", "ADMIN")
def stats():
    with db.connect() as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT c.category_name, b.breed_name, COUNT(*) total_cnt,
                           SUM(CASE WHEN p.status='在售' THEN 1 ELSE 0 END) available_cnt,
                           AVG(p.price) avg_price
                           FROM pet p JOIN breed b ON p.breed_id=b.breed_id
                           JOIN category c ON b.category_id=c.category_id
                           GROUP BY c.category_name,b.breed_name
                           ORDER BY available_cnt DESC""")
            by_breed = cur.fetchall()
            cur.execute("""SELECT u.username, u.real_name, COUNT(*) order_cnt, SUM(o.amount) total_amount
                           FROM orders o JOIN sys_user u ON o.customer_id=u.user_id
                           WHERE o.status='有效' GROUP BY u.user_id,u.username,u.real_name
                           ORDER BY total_amount DESC""")
            by_customer = cur.fetchall()
            cur.execute("""SELECT status, COUNT(*) n FROM orders GROUP BY status""")
            by_status = cur.fetchall()
    return render_template("admin/stats.html", by_breed=by_breed,
                           by_customer=by_customer, by_status=by_status)
