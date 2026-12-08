import sqlite3, click, os
from flask import current_app, g
from flask.cli import with_appcontext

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

@click.command('import-db')
@with_appcontext
def import_db_command():
    with open(os.path.join(current_app.instance_path, 'databaseBackup.sql'), encoding='utf8') as f:
        get_db().executescript(f.read())
    click.echo('Imported the database.')

def init_app(app):
    from app.functions import migrations, rates
    app.teardown_appcontext(close_db)
    app.cli.add_command(import_db_command)
    migrations.init_app(app)
    rates.init_app(app)