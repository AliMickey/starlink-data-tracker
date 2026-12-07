import sqlite3, click, os
from flask import current_app, g
from flask.cli import with_appcontext

from app.functions import migrations

def get_db():
    if 'db' not in g:
        g.db = sqlite3.connect(
            os.path.join(current_app.instance_path, current_app.config['DATABASE']),
            detect_types=sqlite3.PARSE_DECLTYPES
        )
        g.db.row_factory = sqlite3.Row
    return g.db

def close_db(e=None):
    db = g.pop('db', None)
    if db is not None:
        db.close()

# Load the public firmware dump (download it from /database into app/static/other/)
# into a local database. Run `flask migrate-db` first to create the tables.
@click.command('import-db')
@with_appcontext
def import_db_command():
    with current_app.open_resource('static/other/databaseBackup.sql') as f:
        get_db().executescript(f.read().decode('utf8'))
    click.echo('Imported the database.')

def init_app(app):
    app.teardown_appcontext(close_db)
    app.cli.add_command(import_db_command)
    migrations.init_app(app)