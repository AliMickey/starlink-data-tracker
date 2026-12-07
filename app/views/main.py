from flask import (
    Blueprint, render_template, Response, current_app, make_response, request
)

from app.functions.db import get_db

bp = Blueprint('main', __name__)

@bp.route('/')
def index():
    return render_template('main/index.html')

# View to download database schema/data
@bp.route('/database')
def database():
    inserts = [line for line in get_db().iterdump(filter='firmware') if line.startswith('INSERT INTO "firmware"')]
    dump = "\n".join(["BEGIN TRANSACTION;", *inserts, "COMMIT;", ""])
    return Response(dump, mimetype='application/sql', headers={'Content-Disposition': 'attachment; filename=databaseBackup.sql'})

# View for info page
@bp.route('/info')
def info():
    return render_template('main/info.html')

# View for priavcy policy page
@bp.route('/privacypolicy')
def privacypolicy():
    return render_template('main/privacypolicy.html')

# 404 page not found error
@bp.app_errorhandler(404)
def page_not_found(e):
    return render_template('main/error-404.html'), 404