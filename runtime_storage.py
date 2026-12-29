"""Public runtime repository interface; legacy codecs are migration-only."""
from runtime_records import INDEXES, TABLES, dump, schema_statements
from runtime_store_v5 import CommandMirror, RuntimeStore, migrate_legacy
