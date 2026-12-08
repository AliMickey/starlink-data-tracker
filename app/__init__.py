import os
from flask import Flask
from flask_limiter import Limiter

from app.functions.security import getClientIp

def create_app(test_config=None):
    app = Flask(__name__, instance_relative_config=True)
    app.config.update(
        SESSION_COOKIE_SAMESITE='Lax',
        SESSION_COOKIE_SECURE=True,
    )

    if test_config is None:
        app.config.from_pyfile('config.py', silent=True)
    else:
        app.config.from_mapping(test_config)

    try:
        os.makedirs(app.instance_path)
    except OSError:
        pass

    if test_config is None:
        from app.functions import starlink
        starlink.warm()

    from app.functions import db
    db.init_app(app)

    from app.views import auth
    app.register_blueprint(auth.bp)

    from app.views import firmware
    app.register_blueprint(firmware.bp)

    from app.views import speedtests
    app.register_blueprint(speedtests.bp)

    from app.views import network
    app.register_blueprint(network.bp)

    from app.views import prices
    app.register_blueprint(prices.bp)

    from app.views import main
    app.register_blueprint(main.bp)
    app.add_url_rule('/', endpoint='index')

    limiter = Limiter(key_func=getClientIp)
    limiter.init_app(app)
    limiter.limit("2/second")(auth.bp)
    limiter.limit("2/second")(firmware.bp)
    limiter.limit("2/second")(speedtests.bp)
    limiter.limit("2/second")(network.bp)
    limiter.limit("2/second")(prices.bp)
    limiter.limit("10/second")(prices.lookup)
    limiter.limit("10/second")(prices.cell)
    limiter.limit("2/second")(main.bp)
    
    return app