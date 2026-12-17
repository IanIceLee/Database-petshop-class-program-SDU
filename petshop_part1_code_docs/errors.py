"""业务异常与错误码（服务端统一处理）。"""
from flask import flash, redirect, request, render_template
from pymysql.err import IntegrityError as DBIntegrityError
from werkzeug.exceptions import Forbidden, NotFound


class BizError(Exception):
    def __init__(self, code, message, http=400):
        super().__init__(message)
        self.code = code
        self.message = message
        self.http = http


def register_handlers(app):
    @app.errorhandler(BizError)
    def handle_biz(e):
        flash(f"[{e.code}] {e.message}", "error")
        # 统一返回带正确状态码的错误页：服务端落实校验，状态码也能表达语义
        return render_template("errors/biz.html", error=e), e.http

    @app.errorhandler(DBIntegrityError)
    def handle_integrity(e):
        # 1062 = Duplicate entry：注册/后台录入撞唯一键时给业务提示，其余完整性错误按未知异常处理
        if e.args and e.args[0] == 1062:
            msg = "该用户名已被注册，请换一个"
            biz = BizError("E4001", msg, 409)
        else:
            biz = BizError("E9999", "系统繁忙，请稍后重试", 500)
        flash(f"[{biz.code}] {biz.message}", "error")
        return render_template("errors/biz.html", error=biz), biz.http

    @app.errorhandler(403)
    def handle_403(e):
        return render_template("errors/403.html"), 403

    @app.errorhandler(404)
    def handle_404(e):
        return render_template("errors/404.html"), 404

    @app.errorhandler(500)
    def handle_500(e):
        return render_template("errors/500.html"), 500
