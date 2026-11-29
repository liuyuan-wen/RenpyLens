"""JSON transport for parsed script tables and canonical resource identities."""
from pathlib import PurePosixPath


def resource_name(name):
    return str(name).replace('\\', '/').lstrip('/').lower()


def artemis_name(name):
    name = resource_name(name)
    if name.startswith('script/'):
        name = name[7:]
    return str(PurePosixPath(name).with_suffix(''))


def cat_name(name):
    return PurePosixPath(resource_name(name)).stem


def table_encode(value):
    if isinstance(value, dict):
        return {'table': [[key, table_encode(item)] for key, item in value.items()]}
    if isinstance(value, (list, tuple)):
        return [table_encode(item) for item in value]
    return value


def table_decode(value):
    if isinstance(value, dict):
        return {key: table_decode(item) for key, item in value['table']}
    if isinstance(value, list):
        return [table_decode(item) for item in value]
    return value


def values(table):
    if isinstance(table, list):
        return table
    if not isinstance(table, dict):
        return []
    return [table[index] for index in range(1, len(table) + 1) if index in table]
