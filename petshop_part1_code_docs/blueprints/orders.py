"""订单路由：我的订单、订单详情、下单、取消。"""
from flask import Blueprint, flash, redirect, render_template, request, url_for

import db
from errors import BizError
from security import current_user, login_required
from services import order_service

bp = Blueprint("orders", __name__)


@bp.route("/pets/<pet_id>/buy", methods=["POST"])
@login_required
def buy(pet_id):
    u = current_user()
    if u["role"] != "CUSTOMER":
        raise BizError("E1004", "仅客户可以购买宠物", 403)
    try:
        no = order_service.create_order(u["user_id"], pet_id)
    except Exception as e:
        if "Duplicate entry" in str(e):
            raise BizError("E1003", "该宠物已被下单，请刷新后重试", 409)
        raise
    flash(f"下单成功，订单号 {no}")
    return redirect(url_for("orders.mine"))


@bp.route("/orders")
@login_required
def mine():
    u = current_user()
    with db.connect() as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT o.*, p.pet_name, b.breed_name, i.file_path
                           FROM orders o
                           JOIN pet p ON o.pet_id=p.pet_id
                           JOIN breed b ON p.breed_id=b.breed_id
                           LEFT JOIN pet_image i ON i.pet_id=p.pet_id
                           WHERE o.customer_id=%s ORDER BY o.created_at DESC""", (u["user_id"],))
            orders = cur.fetchall()
    return render_template("orders/mine.html", orders=orders)


@bp.route("/orders/<int:order_id>")
@login_required
def detail(order_id):
    u = current_user()
    is_staff = u["role"] in ("STAFF", "ADMIN")
    with db.connect() as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT o.*, p.pet_name, b.breed_name, u.username AS customer
                           FROM orders o
                           JOIN pet p ON o.pet_id=p.pet_id
                           JOIN breed b ON p.breed_id=b.breed_id
                           JOIN sys_user u ON o.customer_id=u.user_id
                           WHERE o.order_id=%s""", (order_id,))
            o = cur.fetchone()
    if not o:
        raise BizError("E1005", "订单不存在", 404)
    if not is_staff and o["customer_id"] != u["user_id"]:
        raise BizError("E1004", "无权访问该订单", 403)
    return render_template("orders/detail.html", order=o)


@bp.route("/orders/<int:order_id>/cancel", methods=["POST"])
@login_required
def cancel(order_id):
    u = current_user()
    is_staff = u["role"] in ("STAFF", "ADMIN")
    order_service.cancel_order(order_id, u["user_id"], is_staff)
    flash("订单已取消，宠物已恢复在售")
    return redirect(request.referrer or url_for("orders.mine"))
