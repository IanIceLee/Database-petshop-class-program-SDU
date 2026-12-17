"""认证与权限：装饰器只在服务端校验，前端隐藏控件只是辅助。"""
from functools import wraps
from flask import g, redirect, session, url_for
from errors import BizError


def current_user():
    uid = session.get("user_id")
    if uid is None:
        return None
    if g.get("user") is None:
        import db
        with db.connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT * FROM sys_user WHERE user_id=%s", (uid,))
                g.user = cur.fetchone()
    return g.user


def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not current_user():
            return redirect(url_for("auth.login"))
        return fn(*args, **kwargs)
    return wrapper


def require_role(*roles):
    def deco(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            u = current_user()
            if not u:
                return redirect(url_for("auth.login"))
            if u["role"] not in roles:
                raise BizError("E1004", "无权执行该操作", 403)
            return fn(*args, **kwargs)
        return wrapper
    return deco
