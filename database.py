"""Durable database connections and startup schema. Request hooks own transaction completion."""
import os
import re
import sqlite3
import uuid
import time
from threading import Lock
import pymysql
from runtime_storage import schema_statements, INDEXES, migrate_legacy
from flask import g
from werkzeug.security import generate_password_hash

SCHEMA = [
    'CREATE TABLE IF NOT EXISTS schema_version (version INTEGER PRIMARY KEY)',
    'CREATE TABLE IF NOT EXISTS users (id VARCHAR(36) PRIMARY KEY, username VARCHAR(80) NOT NULL UNIQUE, password_hash VARCHAR(255) NOT NULL, global_admin INTEGER NOT NULL DEFAULT 0)',
    'CREATE TABLE IF NOT EXISTS sites (id VARCHAR(36) PRIMARY KEY, name VARCHAR(120) NOT NULL)',
    'CREATE TABLE IF NOT EXISTS site_domains (domain VARCHAR(253) PRIMARY KEY, site_id VARCHAR(36) NOT NULL, FOREIGN KEY(site_id) REFERENCES sites(id))',
    'CREATE TABLE IF NOT EXISTS events (id VARCHAR(36) PRIMARY KEY, site_id VARCHAR(36) NOT NULL, slug VARCHAR(64) NOT NULL, name VARCHAR(120) NOT NULL, settings LONGTEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 1, UNIQUE(site_id,slug), FOREIGN KEY(site_id) REFERENCES sites(id))',
    'CREATE TABLE IF NOT EXISTS site_defaults (site_id VARCHAR(36) PRIMARY KEY, event_id VARCHAR(36) NOT NULL, FOREIGN KEY(site_id) REFERENCES sites(id) ON DELETE CASCADE, FOREIGN KEY(event_id) REFERENCES events(id) ON DELETE CASCADE)',
    'CREATE TABLE IF NOT EXISTS message_images (event_id VARCHAR(36) NOT NULL, id VARCHAR(64) NOT NULL, mime VARCHAR(32) NOT NULL, content MEDIUMBLOB NOT NULL, PRIMARY KEY(event_id,id), FOREIGN KEY(event_id) REFERENCES events(id) ON DELETE CASCADE)',
    'CREATE TABLE IF NOT EXISTS event_runtime (event_id VARCHAR(36) PRIMARY KEY, payload LONGTEXT NOT NULL, FOREIGN KEY(event_id) REFERENCES events(id))',
    'CREATE TABLE IF NOT EXISTS memberships (user_id VARCHAR(36) NOT NULL, scope_id VARCHAR(36) NOT NULL, role VARCHAR(10) NOT NULL, PRIMARY KEY(user_id,scope_id,role), FOREIGN KEY(user_id) REFERENCES users(id))',
    'CREATE TABLE IF NOT EXISTS monitor_devices (id VARCHAR(64) PRIMARY KEY, secret_hash VARCHAR(255) NOT NULL, name VARCHAR(120) NOT NULL, event_id VARCHAR(36), last_seen VARCHAR(32), metadata TEXT NOT NULL DEFAULT "{}", pending_command TEXT, ssh_password VARCHAR(120), FOREIGN KEY(event_id) REFERENCES events(id) ON DELETE SET NULL)',
    'CREATE TABLE IF NOT EXISTS monitor_wifi_networks (id VARCHAR(36) PRIMARY KEY, ssid VARCHAR(32) NOT NULL UNIQUE, password VARCHAR(128) NOT NULL DEFAULT "", hidden INTEGER NOT NULL DEFAULT 0, revision INTEGER NOT NULL DEFAULT 1)',
]

class DatabaseUnavailable(RuntimeError):
    """Temporary storage outage; no write may be reported as confirmed."""


def temporary_database_error(error):
    return isinstance(error, (pymysql.OperationalError, pymysql.InterfaceError)) and bool(error.args) and error.args[0] in {
        0, 1040, 1053, 1158, 1159, 1160, 1161, 1203, 1927, 2002, 2003, 2005, 2006, 2013, 2055}


class ManagedConnection:
    def __init__(self, owner, raw):self.owner,self.raw=owner,raw
    def __getattr__(self,name):return getattr(self.raw,name)
    def commit(self):
        try:return self.raw.commit()
        except (pymysql.OperationalError,pymysql.InterfaceError) as error:self.owner.fail(error)
    def rollback(self):
        try:return self.raw.rollback()
        except (pymysql.OperationalError,pymysql.InterfaceError) as error:self.owner.fail(error)
    def close(self):
        try:self.raw.close()
        except pymysql.Error:pass  # Cleanup cannot repair a dead connection.


class Database:
    def __init__(self, app):
        self.app = app
        self.ready = False
        self.next_retry = 0
        self.outage = False
        self.initialize_lock = Lock()

    def fail(self,error):
        if not temporary_database_error(error):raise error
        self.next_retry=time.monotonic()+5
        if not self.outage:
            self.app.logger.warning('Database tijdelijk niet bereikbaar; automatisch opnieuw proberen over 5 seconden.')
        self.outage=True
        raise DatabaseUnavailable() from None

    def healthy(self):
        if self.outage:self.app.logger.info('Databaseverbinding hersteld.')
        self.outage=False;self.next_retry=0

    def ensure_ready(self):
        if self.ready:return
        if time.monotonic()<self.next_retry:raise DatabaseUnavailable()
        with self.initialize_lock:
            if self.ready:return
            try:initialize(self.app,self)
            except (pymysql.OperationalError,pymysql.InterfaceError) as error:self.fail(error)
            self.ready=True;self.healthy()


    def connect(self):
        if time.monotonic()<self.next_retry:raise DatabaseUnavailable()
        try:return ManagedConnection(self,self._open())
        except (pymysql.OperationalError,pymysql.InterfaceError) as error:self.fail(error)

    def _open(self):
        if self.app.config['SQLITE_TEST_PATH']:
            db = sqlite3.connect(self.app.config['SQLITE_TEST_PATH'])
            db.row_factory = sqlite3.Row
            db.execute('PRAGMA foreign_keys=ON')
            return db
        return pymysql.connect(host=os.environ['IPS_DB_HOST'], port=int(os.environ.get('IPS_DB_PORT', '3306')),
                               database=os.environ['IPS_DB_NAME'], user=os.environ['IPS_DB_USER'],
                               password=os.environ['IPS_DB_PASSWORD'], charset='utf8mb4',
                               cursorclass=pymysql.cursors.DictCursor, autocommit=False, connect_timeout=3, read_timeout=5, write_timeout=5)
    def execute(self, db, sql, args=()):
        try:
            from event_rule_records import rewrite,insert_values
            if sql=='INSERT INTO events VALUES (?,?,?,?,?,1)':sql,args=insert_values(args)
            else:sql,args=rewrite(sql,args)
            cursor = db.cursor()
            cursor.execute(sql if self.app.config['SQLITE_TEST_PATH'] else sql.replace('?', '%s'), args)
            return cursor
        except (pymysql.OperationalError,pymysql.InterfaceError) as error:self.fail(error)
    def query(self, sql, args=(), one=False):
        cursor = self.execute(g.db, sql, args)
        try:
            from event_rule_records import hydrate
            rows=cursor.fetchone() if one else cursor.fetchall()
            return hydrate(rows) if one else [hydrate(r) for r in rows]
        except (pymysql.OperationalError,pymysql.InterfaceError) as error:self.fail(error)


def initialize(app, db):
    owner = db
    connect, execute = db.connect, db.execute
    with app.app_context():
        db = connect()
        schema_lock=False
        try:
            if not app.config['SQLITE_TEST_PATH']:
                row=execute(db,"SELECT GET_LOCK(CONCAT('ips-schema-',DATABASE()),5) AS acquired").fetchone()
                if row['acquired']!=1:
                    raise pymysql.OperationalError(1040,'Schema initialization busy')
                schema_lock=True
            execute(db, SCHEMA[0])
            versions = {row['version'] for row in execute(db, 'SELECT version FROM schema_version').fetchall()}
            if versions == {5}:
                return
            if not versions <= {1, 2, 3, 4}:
                raise ValueError('Niet ondersteunde schemaversie')
            for sql in SCHEMA[1:]:
                execute(db, sql)
            event_encoding = {}
            if not app.config['SQLITE_TEST_PATH']:
                column = execute(db, "SELECT CHARACTER_SET_NAME,COLLATION_NAME FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='events' AND COLUMN_NAME='id'").fetchone()
                event_encoding = dict(event_charset=column['CHARACTER_SET_NAME'], event_collation=column['COLLATION_NAME'])
            for sql in schema_statements(app.config['SQLITE_TEST_PATH'], **event_encoding):
                execute(db, sql)
            for name, table, columns in INDEXES:
                if app.config['SQLITE_TEST_PATH']:
                    index_columns=re.sub(r'\(\d+\)','',columns)
                    execute(db, f'CREATE INDEX IF NOT EXISTS {name} ON {table} ({index_columns})')
                elif not execute(db, f'SHOW INDEX FROM {table} WHERE Key_name=?', (name,)).fetchone():
                    execute(db, f'CREATE INDEX {name} ON {table} ({columns})')
            if not app.config['SQLITE_TEST_PATH']:
                column=execute(db, "SHOW COLUMNS FROM events LIKE 'settings'").fetchone()
                if column['Type'].lower()!='longtext':
                    execute(db, 'ALTER TABLE events MODIFY settings LONGTEXT NOT NULL')
            columns = {column[0] for column in execute(db, 'SELECT * FROM monitor_devices LIMIT 0').description}
            for name, definition in (('metadata', "TEXT NOT NULL DEFAULT '{}'"), ('pending_command', 'TEXT'), ('ssh_password', 'VARCHAR(120)'), ('action_status', 'TEXT')):
                if name not in columns:
                    execute(db, 'ALTER TABLE monitor_devices ADD COLUMN '+name+' '+definition)
            from event_rule_records import migrate as migrate_rules
            migrate_rules(app,owner,db)
            from device_records import migrate as migrate_devices
            migrate_devices(app,owner,db)
            migrate_legacy(app, owner, db)
            if not execute(db, 'SELECT id FROM users WHERE global_admin=1').fetchone():
                username, password = app.config['ADMIN_USERNAME'], app.config['ADMIN_PASSWORD']
                if not username or not password or len(password) < 8:
                    raise ValueError('Eerste start vereist IPS_ADMIN_USERNAME en IPS_ADMIN_PASSWORD (minimaal 8 tekens)')
                execute(db, 'INSERT INTO users VALUES (?,?,?,1)', (str(uuid.uuid4()), username, generate_password_hash(password)))
            execute(db, 'DELETE FROM schema_version')
            execute(db, 'INSERT INTO schema_version VALUES (5)')
            db.commit()
        finally:
            if schema_lock:
                try:execute(db,"SELECT RELEASE_LOCK(CONCAT('ips-schema-',DATABASE()))")
                except (DatabaseUnavailable,pymysql.Error):pass
            db.close()
