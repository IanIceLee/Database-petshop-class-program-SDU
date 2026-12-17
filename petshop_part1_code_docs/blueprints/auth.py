"""注册、登录、登出、个人资料。"""
from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from pymysql.err import IntegrityError as DBIntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

import db
import validators
from errors import BizError
from security import current_user, login_required

bp = Blueprint("auth", __name__)


@bp.route("/register", methods=["GET", "POST"])
def register():
    """自助注册：角色由服务端写死为 CUSTOMER，不接受表单传入。"""
    if session.get("user_id"):
        return redirect(url_for("auth.profile"))

    form = {"username": "", "real_name": "", "phone": ""}
    if request.method == "POST":
        form["username"] = (request.form.get("username") or "").strip()
        form["real_name"] = (request.form.get("real_name") or "").strip()
        form["phone"] = (request.form.get("phone") or "").strip()
        password = request.form.get("password") or ""
        password2 = request.form.get("password2") or ""

        msg = (validators.validate_username(form["username"])
               or validators.validate_password(password)
               or validators.validate_password2(password, password2)
               or validators.validate_real_name(form["real_name"])
               or validators.validate_phone(form["phone"]))
        if msg:
            flash(msg, "error")
            return render_template("auth/register.html", form=form), 400

        try:
            with db.tx() as cur:
                cur.execute(
                    """INSERT INTO sys_user(username,password_hash,role,real_name,phone)
                       VALUES (%s,%s,'CUSTOMER',%s,%s)""",
                    (form["username"], generate_password_hash(password),
                     form["real_name"] or None, form["phone"] or None))
                user_id = cur.lastrowid
        except DBIntegrityError as e:
            if e.args and e.args[0] == 1062:
                flash("该用户名已被注册，请换一个", "error")
                return render_template("auth/register.html", form=form), 409
            raise

        session.clear()
        session["user_id"] = user_id
        session["username"] = form["username"]
        session["role"] = "CUSTOMER"
        flash("注册成功，已为你自动登录")
        return redirect(url_for("public.index"))

    return render_template("auth/register.html", form=form)


@bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""
        with db.connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT * FROM sys_user WHERE username=%s", (username,))
                u = cur.fetchone()
        if not u or not check_password_hash(u["password_hash"], password):
            flash("用户名或密码错误", "error")
            return render_template("auth/login.html")
        if u["status"] != "正常":
            raise BizError("E1009", "账号已停用", 403)
        session.clear()
        session["user_id"] = u["user_id"]
        session["username"] = u["username"]
        session["role"] = u["role"]
        flash(f"欢迎，{u['real_name'] or u['username']}")
        return redirect(url_for("public.index"))
    return render_template("auth/login.html")


@bp.route("/logout")
def logout():
    session.clear()
    flash("已退出登录")
    return redirect(url_for("public.index"))


@bp.route("/me", methods=["GET", "POST"])
@login_required
def profile():
    u = current_user()
    if request.method == "POST":
        real_name = (request.form.get("real_name") or "").strip()
        phone = (request.form.get("phone") or "").strip()
        if not real_name:
            raise BizError("E3001", "姓名不能为空")
        msg = validators.validate_real_name(real_name) or validators.validate_phone(phone)
        if msg:
            raise BizError("E3001", msg)
        with db.tx() as cur:
            cur.execute("UPDATE sys_user SET real_name=%s, phone=%s WHERE user_id=%s",
                        (real_name, phone, u["user_id"]))
        flash("资料已更新")
        return redirect(url_for("auth.profile"))
    return render_template("auth/profile.html", user=u)
