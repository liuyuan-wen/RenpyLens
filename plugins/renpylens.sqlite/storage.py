"""Activation entrypoints for the bundled data provider and desktop workflow."""
from cache import DB_PATH
from renpylens_sdk.storage import StorageClient


def storage(context, host):
    from .sqlite_backend import SQLiteBackend
    backend = SQLiteBackend(host.db_path or DB_PATH)
    from renpylens_sdk.contracts import CallIdentity
    context.subscribe('kernel.scope_stopped',lambda p:backend.revoke(CallIdentity(**p)))
    context.provide('storage.database', backend.handlers())
    return backend.close

