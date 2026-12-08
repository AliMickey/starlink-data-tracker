import datetime, hashlib, os, pathlib, re, sqlite3, time
import click
from flask import current_app
from flask.cli import with_appcontext

from app.functions.addresses import ipBlock, ipPop

LOOKUP_SECONDS = 120

# Schema changes live in app/migrations as numbered SQL files (0002_add_prices.sql, ...).
# Each file runs once, in version order, inside a single transaction: it is either
# applied completely or not at all. The database is backed up before anything runs.

MIGRATIONS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'migrations')
FILENAME_PATTERN = re.compile(r'^(\d{4})_[a-z0-9_]+\.sql$')
APP_TABLES = "type = 'table' AND name NOT LIKE 'sqlite_%' AND name != 'schema_migrations'"


class MigrationError(Exception):
    pass


def limited(function, seconds):
    deadline = []
    def call(value):
        if not deadline:
            deadline.append(time.monotonic() + seconds)
        return function(value) if time.monotonic() < deadline[0] else None
    return call


def connect(path, **options):
    db = sqlite3.connect(path, **options)
    db.create_function('ip_block', 1, ipBlock, deterministic=True)
    db.create_function('ip_pop', 1, limited(ipPop, LOOKUP_SECONDS))
    return db


# Read every migration file, in version order
def loadMigrations(directory=MIGRATIONS_DIR):
    migrations = {}
    for filename in sorted(os.listdir(directory)):
        if not filename.endswith('.sql'):
            continue
        match = FILENAME_PATTERN.match(filename)
        if not match:
            raise MigrationError(f"{filename}: name migration files like 0002_add_prices.sql")
        version = int(match.group(1))
        if version in migrations:
            raise MigrationError(f"{filename} and {migrations[version]['name']} both use version {version}")
        # Text mode reads Windows and Unix line endings the same, so checksums match across machines
        with open(os.path.join(directory, filename), encoding='utf-8') as f:
            sql = f.read()
        migrations[version] = {
            'version': version,
            'name': filename,
            'sql': sql,
            'checksum': hashlib.sha256(sql.encode('utf-8')).hexdigest(),
        }
    return [migrations[version] for version in sorted(migrations)]


# Migrations recorded in the database: {version: row}
def appliedMigrations(db):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'schema_migrations'").fetchall():
        return {}
    rows = db.execute('SELECT version, name, checksum, applied_at FROM schema_migrations').fetchall()
    return {row[0]: {'name': row[1], 'checksum': row[2], 'appliedAt': row[3]} for row in rows}


def hasAppTables(db):
    return db.execute(f"SELECT count(*) FROM sqlite_master WHERE {APP_TABLES}").fetchone()[0] > 0


# Copy the database with SQLite's backup API, then check the copy is readable.
# Runs on its own connections: a backup taken from a connection that holds the
# write lock never finishes.
def backupDatabase(dbPath, backupDir, label):
    os.makedirs(backupDir, exist_ok=True)
    stamp = datetime.datetime.now(datetime.UTC).strftime('%Y%m%d-%H%M%S')
    name = os.path.splitext(os.path.basename(dbPath))[0]
    backupPath = os.path.join(backupDir, f"{name}-{stamp}-before-{label}.db")

    source = sqlite3.connect(dbPath)
    target = sqlite3.connect(backupPath)
    try:
        source.backup(target)
        result = target.execute('PRAGMA quick_check').fetchone()[0]
    finally:
        target.close()
        source.close()

    if result != 'ok':
        raise MigrationError(f"Backup {backupPath} failed its integrity check ({result}), so no migrations were run")
    return backupPath


# Back up the database, then apply every pending migration. Returns the names applied.
def migrate(dbPath, backupDir, migrationsDir=MIGRATIONS_DIR, log=print):
    migrations = loadMigrations(migrationsDir)
    applied = []

    # autocommit=True leaves transactions entirely to us. In Python's default mode,
    # executescript() silently commits an open transaction, which would let a failed
    # migration stay half applied.
    db = connect(dbPath, timeout=60, autocommit=True)
    try:
        done = appliedMigrations(db)
        pending = [m for m in migrations if m['version'] not in done]
        if not pending:
            return applied

        if hasAppTables(db):
            log(f"Backed up the database to {backupDatabase(dbPath, backupDir, pending[0]['name'][:4])}")

        db.execute('''CREATE TABLE IF NOT EXISTS schema_migrations (
            version INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            checksum TEXT NOT NULL,
            applied_at TEXT NOT NULL
        )''')

        for migration in pending:
            # IMMEDIATE takes the write lock now, so a second copy of this command waits here
            db.execute('BEGIN IMMEDIATE')
            try:
                if db.execute('SELECT 1 FROM schema_migrations WHERE version = ?', (migration['version'],)).fetchall():
                    db.execute('ROLLBACK')  # Another process applied it while we waited
                    continue

                db.executescript(migration['sql'])
                if not db.in_transaction:
                    raise MigrationError("it ended the transaction itself. Migration files must not contain BEGIN, COMMIT or ROLLBACK")

                db.execute(
                    'INSERT INTO schema_migrations (version, name, checksum, applied_at) VALUES (?, ?, ?, ?)',
                    (migration['version'], migration['name'], migration['checksum'],
                     datetime.datetime.now(datetime.UTC).isoformat(timespec='seconds'))
                )
                db.execute('COMMIT')
            except Exception as e:
                if db.in_transaction:
                    db.execute('ROLLBACK')
                    raise MigrationError(f"{migration['name']} failed and was rolled back, nothing from it was kept: {e}") from e
                raise MigrationError(f"{migration['name']} failed outside a transaction, so part of it may have been applied. Check the database by hand: {e}") from e

            applied.append(migration['name'])
            log(f"Applied {migration['name']}")
    finally:
        db.close()

    return applied


# Column definitions for every app table: {table: {column: "TYPE NOT NULL PRIMARY KEY"}}
def describeTables(db):
    tables = [row[0] for row in db.execute(f"SELECT name FROM sqlite_master WHERE {APP_TABLES}").fetchall()]
    description = {}
    for table in tables:
        columns = db.execute(f'PRAGMA table_info("{table}")').fetchall()
        description[table] = {
            column[1]: column[2].upper() + (' NOT NULL' if column[3] else '') + (' PRIMARY KEY' if column[5] else '')
            for column in columns
        }
    return description


# Compare the live tables with what the migrations define. Before the first migrate,
# compares against the baseline migration, which is what migrate will record as applied.
def schemaDifferences(db, migrations):
    applied = appliedMigrations(db)
    versions = set(applied) or ({migrations[0]['version']} if migrations else set())

    expectedDb = connect(':memory:')
    for migration in migrations:
        if migration['version'] in versions:
            expectedDb.executescript(migration['sql'])
    expected, actual = describeTables(expectedDb), describeTables(db)
    expectedDb.close()

    differences = []
    for table in sorted(expected.keys() - actual.keys()):
        differences.append(f"table {table} is missing")
    for table in sorted(actual.keys() - expected.keys()):
        differences.append(f"table {table} exists but no migration creates it")
    for table in sorted(expected.keys() & actual.keys()):
        for column in sorted(expected[table].keys() - actual[table].keys()):
            differences.append(f"column {table}.{column} is missing")
        for column in sorted(actual[table].keys() - expected[table].keys()):
            differences.append(f"column {table}.{column} exists but no migration creates it")
        for column in sorted(expected[table].keys() & actual[table].keys()):
            if expected[table][column] != actual[table][column]:
                differences.append(f"column {table}.{column} is {actual[table][column]} but the migrations define {expected[table][column]}")
    return differences


def connectReadOnly(dbPath):
    return sqlite3.connect(pathlib.Path(dbPath).resolve().as_uri() + '?mode=ro', uri=True)


def reportDifferences(dbPath, migrations):
    db = connectReadOnly(dbPath)
    try:
        differences = schemaDifferences(db, migrations)
    finally:
        db.close()
    if differences:
        click.echo("Warning: the database does not match the migrations:")
        for difference in differences:
            click.echo(f"  - {difference}")
    else:
        click.echo("Schema matches the migrations.")


def databasePath():
    return os.path.join(current_app.instance_path, current_app.config['DATABASE'])


# Back up the database, then apply any pending migrations
@click.command('migrate-db')
@with_appcontext
def migrate_db_command():
    dbPath = databasePath()
    try:
        applied = migrate(dbPath, os.path.join(os.path.dirname(dbPath), 'backups'), log=click.echo)
    except Exception as e:
        raise click.ClickException(str(e))
    if not applied:
        click.echo("Database is up to date.")
    reportDifferences(dbPath, loadMigrations())


# Show applied and pending migrations without changing anything
@click.command('db-status')
@with_appcontext
def db_status_command():
    dbPath = databasePath()
    click.echo(f"Database: {dbPath}")
    if not os.path.exists(dbPath):
        click.echo("No database yet. Run `flask migrate-db` to create it.")
        return

    migrations = loadMigrations()
    db = connectReadOnly(dbPath)
    try:
        applied = appliedMigrations(db)
    finally:
        db.close()

    known = {m['version']: m for m in migrations}
    for migration in migrations:
        record = applied.get(migration['version'])
        if record is None:
            click.echo(f"  pending  {migration['name']}")
        else:
            click.echo(f"  applied  {migration['name']}  ({record['appliedAt']})")
            if record['checksum'] != migration['checksum']:
                click.echo(f"  Warning: {migration['name']} has been edited since it was applied. Put further changes in a new migration.")
    for version in sorted(applied.keys() - known.keys()):
        click.echo(f"  Warning: {applied[version]['name']} is recorded as applied but its file is missing")

    reportDifferences(dbPath, migrations)


def init_app(app):
    app.cli.add_command(migrate_db_command)
    app.cli.add_command(db_status_command)
