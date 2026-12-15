"""Backend-neutral domain exports; SQLite is confined to this provider."""
import json
import secrets
import threading
from core.snapshots import JsonSnapshot
from core.text_context import compact_context_json, expand_context_json
from renpylens_sdk.contracts import ServiceError, call_identity, validate
from renpylens_sdk.services_generated import SERVICES
from renpylens_sdk.snapshots import snapshot_digest

COLLECTIONS = {
    'store.texts':{'texts':'text_entries','characters':'characters'},
    'store.library':{'games':'games','works':'library_works','versions':'library_versions',
                     'media':'game_media','media_state':'game_media_state'},
    'store.records':{name:name for name in ('play_sessions','play_days','reading_state','reading_blocks','reading_seen')},
}
JSON_FIELDS = {('games','target'),('versions','snapshot'),('media','data'),('media_state','data'),
               ('texts','context'),('texts','metadata')}
_TEXT_CONTEXT = ('texts', 'context')
BOOLEAN_FIELDS = {'is_manual','favorite','removed','auto_link','ended','cover_custom','library_hidden','variable_locked'}


class DomainSnapshots:
    def __init__(self, repository, service):
        self.repository,self.service = repository,service
        self.exports,self.imports = {},{}
        self.lock = threading.RLock()

    def owned(self, pool, handle):
        entry = pool.get(handle)
        if entry is None: raise ServiceError('RESOURCE_EXPIRED','Snapshot has ended')
        if entry[0] != call_identity.get(): raise ServiceError('RESOURCE_OWNER','Snapshot belongs to another caller')
        return entry[1:]

    def encode(self, collection, columns, row):
        result = dict(zip(columns,row))
        for name,value in result.items():
            if (collection, name) == _TEXT_CONTEXT and value:
                value = expand_context_json(value)
            if (collection,name) in JSON_FIELDS: result[name] = json.loads(value) if value else None
            elif name == 'row_version': result[name] = str(value)
            elif name in BOOLEAN_FIELDS: result[name] = bool(value)
        return result

    def call(self, method, params):
        with self.lock: return self.invoke(method, params)

    def invoke(self, method, p):
        if method == 'export.open':
            self.repository.flush()
            pages,metadata = {},[]
            try:
                with self.repository.connection() as connection:
                    connection.execute('BEGIN')
                    definitions = SERVICES[self.service]['$defs']
                    for collection,table in COLLECTIONS[self.service].items():
                        fields = definitions['Domain_' + collection]['properties']
                        columns = [row[1] for row in connection.execute('PRAGMA table_info('+table+')')
                                   if row[1] in fields]
                        # Canonical field order gives stable snapshots across backends.
                        order = ','.join(columns)
                        snapshot = pages[collection] = JsonSnapshot()
                        snapshot.extend(self.encode(collection,columns,row) for row in connection.execute('SELECT '+order+' FROM '+table+' ORDER BY '+order))
                        metadata.append({'name':collection,'count':len(snapshot),
                            'digest':snapshot_digest(row for offset in range(0,len(snapshot),500) for row in snapshot.read(offset,500))})
                handle = secrets.token_urlsafe(24)
                self.exports[handle] = (call_identity.get(),pages)
                return {'snapshot':handle,'collections':metadata}
            except Exception:
                for snapshot in pages.values(): snapshot.close()
                raise
        if method == 'export.read':
            pages, = self.owned(self.exports,p['snapshot'])
            if p['collection'] not in pages: raise ServiceError('INVALID_VALUE','Unknown snapshot collection')
            return pages[p['collection']].read(p['offset'],p['limit'])
        if method == 'export.close':
            pages, = self.owned(self.exports,p['snapshot'])
            self.exports.pop(p['snapshot'])
            for snapshot in pages.values(): snapshot.close()
            return None
        if method == 'import.begin':
            names = [row['name'] for row in p['collections']]
            if len(set(names)) != len(names) or set(names) != set(COLLECTIONS[self.service]):
                raise ServiceError('SNAPSHOT_MISMATCH','Snapshot collections differ from the domain contract')
            handle = secrets.token_urlsafe(24)
            self.imports[handle] = (call_identity.get(),p['collections'],{name:JsonSnapshot() for name in names},[False])
            return {'transfer':handle}
        metadata,pages,prepared = self.owned(self.imports,p['transfer'])
        if method == 'import.write':
            if prepared[0]: raise ServiceError('TRANSFER_PREPARED','The import has already been verified')
            name = p['collection']
            if name not in pages: raise ServiceError('INVALID_VALUE','Unknown snapshot collection')
            definitions = SERVICES[self.service]['$defs']
            schema = definitions['Domain_'+name]
            for row in p['rows']: validate(row,schema,definitions)
            pages[name].extend(p['rows'])
            return None
        if method == 'import.prepare':
            for collection in metadata:
                snapshot = pages[collection['name']]
                digest = snapshot_digest(row for offset in range(0,len(snapshot),500) for row in snapshot.read(offset,500))
                if len(snapshot) != collection['count'] or digest != collection['digest']:
                    raise ServiceError('SNAPSHOT_MISMATCH','The imported data differs from its source')
            prepared[0] = True
            return {'verified':True}
        if method == 'import.commit':
            if not prepared[0]: raise ServiceError('TRANSFER_NOT_PREPARED','Verify the data before committing')
            with self.repository.transaction() as connection:
                for name,table in COLLECTIONS[self.service].items():
                    connection.execute('DELETE FROM '+table)
                    snapshot = pages[name]
                    for offset in range(0,len(snapshot),500):
                        for row in snapshot.read(offset,500):
                            if name == 'characters' and 'variable_locked' not in row:
                                # Match the SQLite migration for snapshots from older providers.
                                row['variable_locked'] = row['name_source'] != 'manual' or bool(row.get('promoted_from'))
                            fields = list(row)
                            values = []
                            for field in fields:
                                value = row[field]
                                if (name, field) in JSON_FIELDS:
                                    value = json.dumps(value, ensure_ascii=False) if value is not None else ''
                                    if (name, field) == _TEXT_CONTEXT:
                                        value = compact_context_json(value)
                                elif field == 'row_version':
                                    value = int(value)
                                values.append(value)
                            connection.execute('INSERT INTO '+table+'('+','.join(fields)+') VALUES('+','.join('?' for _ in fields)+')', values)
                            if name == 'characters' and row.get('updated_at', 0) == 0:
                                # The insert trigger timestamps new profiles. Imported profiles can have unknown dates.
                                connection.execute('UPDATE characters SET updated_at=0 WHERE game_id=? AND character_id=?',
                                                   (row['game_id'], row['character_id']))
            self.invoke('import.abort',p)
            return {'verified':True}
        if method == 'import.abort':
            self.imports.pop(p['transfer'])
            for snapshot in pages.values(): snapshot.close()
            return None
        raise ServiceError('UNKNOWN_METHOD','Unknown transfer operation')

    def close(self):
        for _,pages in self.exports.values():
            for snapshot in pages.values(): snapshot.close()
        for _,_,pages,_ in self.imports.values():
            for snapshot in pages.values(): snapshot.close()
        self.exports.clear();self.imports.clear()
