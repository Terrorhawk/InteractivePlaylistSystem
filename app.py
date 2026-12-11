"""IPS application factory. Registration order is part of the transaction contract."""
from flask import Flask
from configuration import configure, RULES, RESERVED
from database import Database, DatabaseUnavailable, initialize, SCHEMA
from auth import make_access
from presentation import install_presentation
from narrowcast_routes import install_narrowcasting
from layout_routes import install_layout
from request_context import install_context
from monitor_routes import install_monitors
from admin_routes import install_admin
from event_routes import install_events
from runtime import install_runtime


def create_app(config=None):
    app = Flask(__name__)
    language, admin_path, admin_host = configure(app, config)
    db = Database(app)
    app.extensions['ips_database'] = db
    try:db.ensure_ready()
    except DatabaseUnavailable:pass
    allowed, require_global = make_access(db.query)
    page = install_presentation(app, db.query, language, admin_path)
    install_layout(app, db.query, db.execute, allowed)
    install_narrowcasting(app, db.query, db.execute, allowed)
    install_context(app, db.connect, db.query, admin_host, admin_path, language, page, availability=db)
    install_monitors(app, db.query, db.execute, admin_path)
    install_admin(app, db.query, db.execute, allowed, require_global, page, admin_path)
    install_events(app, db.query, db.execute, allowed, page, language, admin_path)
    install_runtime(app, db.connect, db.execute, db.query, allowed, page)
    return app
