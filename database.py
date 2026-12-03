"""Durable database connections and startup schema. Request hooks own transaction completion."""
import os
import sqlite3
import uuid
import pymysql
from flask import g
from werkzeug.security import generate_password_hash

SCHEMA = [
    'CREATE TABLE IF NOT EXISTS schema_version (version INTEGER PRIMARY KEY)',
    'CREATE TABLE IF NOT EXISTS users (id VARCHAR(36) PRIMARY KEY, username VARCHAR(80) NOT NULL UNIQUE, password_hash VARCHAR(255) NOT NULL, global_admin INTEGER NOT NULL DEFAULT 0)',
    'CREATE TABLE IF NOT EXISTS sites (id VARCHAR(36) PRIMARY KEY, name VARCHAR(120) NOT NULL)',
    'CREATE TABLE IF NOT EXISTS site_domains (domain VARCHAR(253) PRIMARY KEY, site_id VARCHAR(36) NOT NULL, FOREIGN KEY(site_id) REFERENCES sites(id))',
    'CREATE TABLE IF NOT EXISTS events (id VARCHAR(36) PRIMARY KEY, site_id VARCHAR(36) NOT NULL, slug VARCHAR(64) NOT NULL, name VARCHAR(120) NOT NULL, settings TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 1, UNIQUE(site_id,slug), FOREIGN KEY(site_id) REFERENCES sites(id))',
    'CREATE TABLE IF NOT EXISTS site_defaults (site_id VARCHAR(36) PRIMARY KEY, event_id VARCHAR(36) NOT NULL, FOREIGN KEY(site_id) REFERENCES sites(id) ON DELETE CASCADE, FOREIGN KEY(event_id) REFERENCES events(id) ON DELETE CASCADE)',
    'CREATE TABLE IF NOT EXISTS event_runtime (event_id VARCHAR(36) PRIMARY KEY, payload LONGTEXT NOT NULL, FOREIGN KEY(event_id) REFERENCES events(id))',
    'CREATE TABLE IF NOT EXISTS memberships (user_id VARCHAR(36) NOT NULL, scope_id VARCHAR(36) NOT NULL, role VARCHAR(10) NOT NULL, PRIMARY KEY(user_id,scope_id,role), FOREIGN KEY(user_id) REFERENCES users(id))',
    'CREATE TABLE IF NOT EXISTS monitor_devices (id VARCHAR(64) PRIMARY KEY, secret_hash VARCHAR(255) NOT NULL, name VARCHAR(120) NOT NULL, event_id VARCHAR(36), last_seen VARCHAR(32), metadata TEXT NOT NULL DEFAULT "{}", pending_command TEXT, ssh_password VARCHAR(120), FOREIGN KEY(event_id) REFERENCES events(id) ON DELETE SET NULL)',
]

class Database:
    def __init__(self, app):
        self.app = app

    def connect(self):
        if self.app.config['SQLITE_TEST_PATH']:
            db = sqlite3.connect(self.app.config['SQLITE_TEST_PATH'])
            db.row_factory = sqlite3.Row
            db.execute('PRAGMA foreign_keys=ON')
            return db
        return pymysql.connect(host=os.environ['IPS_DB_HOST'], port=int(os.environ.get('IPS_DB_PORT', '3306')),
                               database=os.environ['IPS_DB_NAME'], user=os.environ['IPS_DB_USER'],
                               password=os.environ['IPS_DB_PASSWORD'], charset='utf8mb4',
                               cursorclass=pymysql.cursors.DictCursor, autocommit=False, connect_timeout=10)
    def execute(self, db, sql, args=()):
        cursor = db.cursor()
        cursor.execute(sql if self.app.config['SQLITE_TEST_PATH'] else sql.replace('?', '%s'), args)
        return cursor
    def query(self, sql, args=(), one=False):
        cursor = self.execute(g.db, sql, args)
        return cursor.fetchone() if one else cursor.fetchall()


def initialize(app, db):
    connect, execute = db.connect, db.execute
    with app.app_context():
        db = connect()
        try:
            for sql in SCHEMA:
                execute(db, sql)
            columns = {column[0] for column in execute(db, 'SELECT * FROM monitor_devices LIMIT 0').description}
            for name, definition in (('metadata', "TEXT NOT NULL DEFAULT '{}'"), ('pending_command', 'TEXT'), ('ssh_password', 'VARCHAR(120)'), ('action_status', 'TEXT')):
                if name not in columns:
                    execute(db, 'ALTER TABLE monitor_devices ADD COLUMN '+name+' '+definition)
            versions = execute(db, 'SELECT version FROM schema_version').fetchall()
            if versions and any(row['version'] not in (1, 2, 3) for row in versions):
                raise ValueError('Niet ondersteunde schemaversie')
            if not versions:
                execute(db, 'INSERT INTO schema_version VALUES (3)')
            elif any(row['version'] in (1, 2) for row in versions):
                execute(db, 'UPDATE schema_version SET version=3 WHERE version IN (1,2)')
            if not execute(db, 'SELECT id FROM users WHERE global_admin=1').fetchone():
                username, password = app.config['ADMIN_USERNAME'], app.config['ADMIN_PASSWORD']
                if not username or not password or len(password) < 8:
                    raise ValueError('Eerste start vereist IPS_ADMIN_USERNAME en IPS_ADMIN_PASSWORD (minimaal 8 tekens)')
                execute(db, 'INSERT INTO users VALUES (?,?,?,1)', (str(uuid.uuid4()), username, generate_password_hash(password)))
            db.commit()
        finally:
            db.close()
