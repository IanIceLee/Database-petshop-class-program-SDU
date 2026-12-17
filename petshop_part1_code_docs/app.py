"""Flask 应用工厂。"""
from flask import Flask

import config
import db
from errors import register_handlers


def create_app():
    app = Flask(__name__)
    app.secret_key = config.SECRET_KEY
    db.init_database()
    register_handlers(app)

    from blueprints import auth, public
    app.register_blueprint(auth.bp)
    app.register_blueprint(public.bp)

    # 后续阶段注册：orders / search / admin
    try:
        from blueprints import orders
        app.register_blueprint(orders.bp)
    except ImportError:
        pass
    try:
        from blueprints import search
        app.register_blueprint(search.bp)
    except ImportError:
        pass
    try:
        from blueprints import admin
        app.register_blueprint(admin.bp)
    except ImportError:
        pass

    return app


if __name__ == "__main__":
    create_app().run(host=config.HOST, port=config.PORT, debug=False)
