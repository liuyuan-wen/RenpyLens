"""Works, installations and player records shared by desktop library views."""
from contextlib import closing
from copy import deepcopy
from difflib import SequenceMatcher
import hashlib
import json
from pathlib import Path
import sqlite3
import uuid

from core.media_providers import edition_signature, normalized_title
from core.game_media import media_order
from core.game_metadata import game_metadata, version_order
from renpylens_sdk.contracts import check_cancelled


class GameDetails:
    def __init__(self, library, media, publish=lambda *_: None, *, records=None, initialize=True):
        self.library, self.media, self.cache = library, media, library.cache
        self.publish = publish
        from .record_queries import RecordQueries
        self.records = records or RecordQueries(self.cache)
        if initialize: self.sync()

    def sync(self, game_ids=None):
        return self._sync(game_ids=game_ids)

    def _sync(self, work_id=None, *, game_ids=None, refresh_content=True):
        check_cancelled()
        if work_id is not None:
            with self.cache.connection() as conn:
                game_ids = [row[0] for row in conn.execute(
                    'SELECT game_id FROM library_versions WHERE work_id=? AND removed=0', (work_id,))]
        games = self.library.list(game_ids=game_ids, include_version=False)
        scoped = game_ids is not None
        identifiers = json.dumps(list(game_ids)) if scoped else None
        where = ' WHERE game_id IN (SELECT value FROM json_each(?))' if scoped else ''
        args = (identifiers,) if scoped else ()
        metadata = {}
        if refresh_content:
            from core.game_metadata import _metadata_files
            for game in games:
                check_cancelled()
                target = self.cache.get_game_target(game['game_id']) or {}
                signature = _metadata_files(target)
                # RPG Maker release and project metadata are independent of
                # the content stamp used for reading records.
                system = str(Path(target.get('content_dir') or '') / 'data' / 'System.json')
                content_stamp = tuple(item for item in signature if item[0] != system)
                game['_content_stamp'] = hashlib.sha256(repr(content_stamp).encode()).hexdigest()
                info = metadata[game['game_id']] = game_metadata(target, signature=signature)
                game['game_version'] = info.get('version', '')
                engine = target.get('engine', '')
                title = normalized_title(info.get('name', ''))
                project = info.get('save_directory' if engine == 'renpy' else 'project_fingerprint')
                game['_work_identity'] = [engine, title, project] if title and project else []
        stale = []
        with self.cache.transaction() as conn:
            check_cancelled()
            current_games = {row[0]: row[1:] for row in conn.execute(
                'SELECT game_id,library_hidden,title FROM games' + where, args)}
            previous = {row[0]: row[1:] for row in conn.execute(
                'SELECT game_id,work_id,snapshot,removed FROM library_versions' + where, args)}
            for game in games:
                check_cancelled()
                current = current_games.get(game['game_id'])
                if current and current[0]:
                    continue
                old = previous.get(game['game_id'])
                snapshot = json.loads(old[1]) if old else {}
                # Cards use stored versions. Script discovery and content-change
                # detection belong to opening the relevant work's details.
                if not refresh_content:
                    game['game_version'] = snapshot.get('game_version', '')
                    if '_content_stamp' in snapshot:
                        game['_content_stamp'] = snapshot['_content_stamp']
                    game['_work_identity'] = snapshot.get('_work_identity', [])
                edition = sorted(edition_signature(metadata.get(game['game_id'], {}).get('name', ''))
                                 | edition_signature(current[1] if current else game['title']))
                game['_edition'] = edition if refresh_content else snapshot.get('_edition', edition)
                raw = json.dumps(game, ensure_ascii=False)
                if old:
                    previous_stamp = snapshot.get('_content_stamp')
                    if refresh_content and previous_stamp and previous_stamp != game['_content_stamp']:
                        stale.append(game['game_id'])
                    if raw != old[1] or old[2]:
                        conn.execute('UPDATE library_versions SET snapshot=?,removed=0 WHERE game_id=?', (raw, game['game_id']))
                else:
                    new_work_id = uuid.uuid4().hex
                    conn.execute('INSERT INTO library_works(work_id,title,cover_game_id) VALUES(?,?,?)',
                                 (new_work_id, game['title'], game['game_id']))
                    conn.execute('INSERT INTO library_versions(game_id,work_id,snapshot) VALUES(?,?,?)',
                                 (game['game_id'], new_work_id, raw))
            cover_query = "SELECT work_id,cover_game_id FROM library_works WHERE cover_candidate_id=''"
            for cover_work_id, owner in conn.execute(
                    cover_query + (' AND work_id IN (SELECT work_id FROM library_versions' + where + ')' if scoped else ''),
                    args).fetchall():
                if owner and self.library.cover_path(owner, connection=conn).is_file():
                    continue
                candidates = conn.execute('SELECT game_id FROM library_versions WHERE work_id=? ORDER BY removed', (cover_work_id,)).fetchall()
                replacement = next((row[0] for row in candidates if self.library.cover_path(row[0], connection=conn).is_file()), None)
                if replacement:
                    conn.execute('UPDATE library_works SET cover_game_id=? WHERE work_id=?', (replacement, cover_work_id))
        for game_id in stale:
            self.records.mark_stale(game_id=game_id)
        if refresh_content and work_id is None:
            self._auto_link(game_ids=game_ids)
        return games

    def work_for(self, game_id):
        with self.cache.connection() as conn:
            row = conn.execute('SELECT work_id FROM library_versions WHERE game_id=?', (game_id,)).fetchone()
        return row[0] if row else ''

    def notify(self, work_id, game_id='', *, favorite=None, version_label=None, change=None):
        if work_id:
            event = {'work_id': work_id, 'game_id': game_id}
            if favorite is not None:
                event['favorite'] = favorite
            if version_label is not None:
                event['version_label'] = version_label
            if change:
                event['change'] = change
            self.publish('game_details', event)

    def _work(self, work_id):
        with self.cache.connection() as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute('SELECT * FROM library_works WHERE work_id=?', (work_id,)).fetchone()
        if not row:
            raise ValueError('Game is not in the library')
        return dict(row)

    def versions(self, work_id):
        self._work(work_id)
        with self.cache.connection() as conn:
            rows = conn.execute('SELECT game_id,label,removed,snapshot FROM library_versions WHERE work_id=?', (work_id,)).fetchall()
        return [self._version(*row) for row in rows]

    @staticmethod
    def _version(game_id, label, removed, raw):
        snapshot = json.loads(raw)
        snapshot.pop('_content_stamp', None)
        snapshot.pop('_edition', None)
        snapshot.pop('_work_identity', None)
        return {**snapshot, 'game_id': game_id, 'version_label': label, 'removed': bool(removed),
                'available': not removed and snapshot['available']}

    @staticmethod
    def _automatic(versions):
        versions = [v for v in versions if not v['removed']] or versions
        versions = [v for v in versions if v['available']] or versions
        orders = {v['game_id']: version_order(v['game_version']) for v in versions}
        comparable = all(order is not None for order in orders.values())
        return max(versions, key=lambda v: (orders[v['game_id']] if comparable else (),
                                           v['added_at'], v['last_launched_at'], v['game_id']))

    @classmethod
    def _default(cls, work, versions):
        if work['default_game_id']:
            selected = next((v for v in versions if v['game_id'] == work['default_game_id'] and not v['removed']), None)
            if selected:
                return selected
        return cls._automatic(versions)

    def list(self):
        # Reconcile only installations without a work record. Existing cards
        # are a stored view; opening the library must not rewrite every work.
        with self.cache.connection() as conn:
            known = {row[0] for row in conn.execute('SELECT game_id FROM library_versions')}
        missing = self.library._known_ids() - known
        if missing:
            self._sync(game_ids=missing, refresh_content=False)
        with self.cache.connection() as conn:
            conn.row_factory = sqlite3.Row
            works = [dict(row) for row in conn.execute('SELECT * FROM library_works')]
            conn.row_factory = None
            rows = conn.execute('SELECT work_id,game_id,label,removed,snapshot FROM library_versions').fetchall()
            installations = {row[0]:row[1:] for row in conn.execute(
                'SELECT game_id,added_at,last_launched_at,cover_version,cover_custom FROM games')}
        grouped = {}
        for work_id, game_id, label, removed, raw in rows:
            version = self._version(game_id, label, removed, raw)
            if game_id in installations:
                version.update(zip(('added_at','last_launched_at','cover_version','custom_cover'), installations[game_id]))
                version['custom_cover'] = bool(version['custom_cover'])
            version['available'] = not removed and bool(version['exe_path'] and Path(version['exe_path']).is_file())
            grouped.setdefault(work_id, []).append(version)
        summaries = {row['game_id']: row for row in self.records.playtime_summary(
            game_ids=[row[1] for row in rows])} if rows else {}
        result = []
        for work in works:
            work_id = work['work_id']
            versions = grouped.get(work_id, [])
            if not versions:
                continue
            active = [v for v in versions if not v['removed']]
            # A removed installation's history remains discoverable in its work.
            default = self._default(work, versions)
            stats = [summaries[v['game_id']] for v in versions if v['game_id'] in summaries]
            cover = next((v for v in versions if v['game_id'] == work['cover_game_id']), default)
            result.append({**default, 'title': work['title'], 'work_id': work_id,
                           'game_ids': [v['game_id'] for v in versions],
                           'favorite': bool(work['favorite']), 'version_count': len(active),
                           'total_seconds': sum(s['total_seconds'] for s in stats),
                           'last_launched_at': max([s['last_at'] for s in stats] + [v['last_launched_at'] for v in versions]),
                           'cover_game_id': cover['game_id'], 'cover_version': cover['cover_version'],
                           'default_game_id': work['default_game_id']})
        return result

    def details(self, work_id, game_id='', *, refresh_content=True):
        if refresh_content:
            self._sync(work_id)
        work = self._work(work_id)
        versions = self.versions(work_id)
        if not versions:
            raise ValueError('Game has no installation records')
        selected = next((v for v in versions if v['game_id'] == game_id), None) if game_id else self._default(work, versions)
        if selected is None:
            raise ValueError('Version does not belong to this work')
        metadata, origins, links = {}, {}, []
        ordered = [selected, *(v for v in versions if v['game_id'] != selected['game_id'])]
        for version in ordered:
            bindings = self.media.state(version['game_id']).get('bindings', {})
            for name in ('vndb', 'steam'):
                binding = bindings.get(name, {})
                info = binding.get('metadata', {})
                for field in ('description', 'developers', 'publishers', 'release_date', 'genres', 'languages'):
                    value = info.get(field) or (binding.get(field) if field == 'developers' else None)
                    if value and not metadata.get(field):
                        metadata[field], origins[field] = value, name
                if binding.get('external_id'):
                    url = ('https://vndb.org/' if name == 'vndb' else 'https://store.steampowered.com/app/') + binding['external_id']
                    if not any(link['url'] == url for link in links):
                        links.append({'provider': name, 'url': url, 'title': binding.get('title', '')})
        return {**work, 'favorite': bool(work['favorite']), 'versions': versions, 'selected': selected,
                'automatic_game_id': self._automatic(versions)['game_id'],
                'metadata': metadata, 'metadata_sources': origins, 'links': links,
                'playtime': self.records.playtime(versions, selected['game_id'], offset=0, limit=20),
                'reading': self.records.reading(versions, selected['game_id']),
                'suggestions': self._suggestions(work_id, versions)}

    def update(self, work_id, fields):
        self._work(work_id)
        allowed = {'title', 'favorite', 'notes', 'default_game_id'}
        if fields.keys() - allowed:
            raise ValueError('Unknown game detail field')
        fields = dict(fields)
        if 'title' in fields:
            if not isinstance(fields['title'], str) or not fields['title'].strip():
                raise ValueError('Game name is required')
            fields['title'] = fields['title'].strip()
        if 'notes' in fields and (not isinstance(fields['notes'], str) or len(fields['notes']) > 20000):
            raise ValueError('Invalid notes')
        if 'favorite' in fields and type(fields['favorite']) is not bool:
            raise ValueError('Invalid favorite value')
        if fields.get('default_game_id') and not any(v['game_id'] == fields['default_game_id'] and not v['removed'] for v in self.versions(work_id)):
            raise ValueError('Version does not belong to this work')
        if fields:
            with self.cache.transaction() as conn:
                conn.execute('UPDATE library_works SET ' + ','.join(key + '=?' for key in fields) + ' WHERE work_id=?',
                             (*fields.values(), work_id))
        if 'title' in fields:
            for version in self.versions(work_id):
                if not version['removed']:
                    self.library.rename(version['game_id'], fields['title'])
        self.notify(work_id, favorite=fields['favorite'] if fields.keys() == {'favorite'} else None,
                    change='metadata' if fields.keys() != {'favorite'} else None)
        return {'updated': True}

    def statistics(self, work_id, game_id):
        versions = self.versions(work_id)
        if game_id not in {version['game_id'] for version in versions}:
            raise ValueError('Version does not belong to this work')
        return {'playtime': self.records.playtime(versions, game_id, offset=0, limit=20),
                'reading': self.records.reading(versions, game_id)}

    def version_update(self, game_id, label):
        if not self.work_for(game_id) or len(label) > 120:
            raise ValueError('Invalid installation version')
        label = label.strip()
        with self.cache.transaction() as conn:
            conn.execute('UPDATE library_versions SET label=? WHERE game_id=?', (label, game_id))
        self.notify(self.work_for(game_id), game_id, version_label=label)
        return {'updated': True}

    def link(self, work_id, game_ids, *, automatic=False):
        self._work(work_id)
        if not game_ids:
            raise ValueError('Choose an installation version')
        with self.cache.transaction() as conn:
            for game_id in game_ids:
                old = conn.execute('SELECT work_id FROM library_versions WHERE game_id=? AND removed=0', (game_id,)).fetchone()
                if not old:
                    raise ValueError('Version is not in the library')
                conn.execute('UPDATE library_versions SET work_id=?,auto_link=? WHERE game_id=?', (work_id, int(automatic), game_id))
                if old[0] != work_id:
                    conn.execute("UPDATE library_works SET default_game_id='' WHERE work_id=? AND default_game_id=?", (old[0], game_id))
                    replacement = conn.execute('SELECT game_id FROM library_versions WHERE work_id=? ORDER BY removed LIMIT 1', (old[0],)).fetchone()
                    if replacement:
                        conn.execute("UPDATE library_works SET cover_game_id=?,cover_candidate_id='' WHERE work_id=? AND cover_game_id=?", (replacement[0], old[0], game_id))
                    else:
                        source = conn.execute('SELECT favorite,notes,cover_game_id,cover_candidate_id FROM library_works WHERE work_id=?', (old[0],)).fetchone()
                        target = conn.execute('SELECT favorite,notes,cover_candidate_id FROM library_works WHERE work_id=?', (work_id,)).fetchone()
                        if source:
                            notes = target[1] if not source[1] or source[1] == target[1] else '\n\n'.join(filter(None, (target[1], source[1])))
                            conn.execute('UPDATE library_works SET favorite=?,notes=? WHERE work_id=?', (bool(source[0] or target[0]), notes, work_id))
                            if source[3] and not target[2]:
                                conn.execute('UPDATE library_works SET cover_game_id=?,cover_candidate_id=? WHERE work_id=?', (source[2], source[3], work_id))
                        conn.execute('DELETE FROM library_works WHERE work_id=?', (old[0],))
            if not automatic:
                conn.execute('UPDATE library_versions SET auto_link=0 WHERE work_id=?', (work_id,))
        self.notify(work_id)
        return {'work_id': work_id}

    def unlink(self, game_id):
        old = self._work(self.work_for(game_id))
        version = next(v for v in self.versions(old['work_id']) if v['game_id'] == game_id)
        work_id = uuid.uuid4().hex
        with self.cache.transaction() as conn:
            conn.execute('INSERT INTO library_works(work_id,title,cover_game_id) VALUES(?,?,?)', (work_id, version['title'], game_id))
        self.link(work_id, [game_id])
        self.notify(old['work_id'])
        return {'work_id': work_id}

    def suggestions(self, work_id):
        return self._suggestions(work_id, self.versions(work_id))

    def _suggestions(self, work_id, versions):
        names = {normalized_title(v['title']) for v in versions}
        with self.cache.connection() as conn:
            rows = conn.execute('SELECT DISTINCT w.work_id,w.title,v.snapshot FROM library_works w JOIN library_versions v USING(work_id) WHERE w.work_id<>? AND v.removed=0', (work_id,)).fetchall()
        result = {}
        for identifier, title, snapshot in rows:
            other = json.loads(snapshot)
            title_key = normalized_title(other['title'])
            if any(title_key == name or (edition_signature(title_key) == edition_signature(name) and SequenceMatcher(None, title_key, name).ratio() >= .85) for name in names):
                result[identifier] = {'work_id': identifier, 'title': title}
        return list(result.values())

    def media_changed(self, game_id):
        self._sync(game_ids=[game_id], refresh_content=False)
        work_id = self.work_for(game_id)
        if work_id:
            work = self._work(work_id)
            # An automatically selected local cover yields to downloaded online
            # artwork from any installation; player choices stay fixed.
            current_owner = work['cover_game_id']
            state = self.media.state(game_id)
            selected = next((row for row in self.media._items(game_id) if row['id'] == state['selected_id']), None)
            if (not work['cover_candidate_id'] and not self.media._manual(current_owner)
                    and selected and selected['source'] in self.media.providers):
                owner_state = self.media.state(current_owner)
                owner_selected = next((row for row in self.media._items(current_owner)
                                       if row['id'] == owner_state['selected_id']), None)
                if not owner_selected or owner_selected['source'] not in self.media.providers:
                    with self.cache.transaction() as conn:
                        conn.execute('UPDATE library_works SET cover_game_id=? WHERE work_id=? AND cover_candidate_id=\'\'',
                                     (game_id, work_id))
        # Only identity changes require relinking. Downloads and selections do not.
        bindings = self.media.state(game_id).get('bindings', {})
        identity = tuple(sorted((name, b.get('external_id'), b.get('app_type'))
                                for name, b in bindings.items() if b.get('confirmed')))
        previous = getattr(self, '_binding_identities', None)
        if previous is None:
            self._binding_identities = previous = {}
        if previous.get(game_id, ()) != identity:
            previous[game_id] = identity
            self._auto_link(include_local=False, game_ids=[game_id])
        self.notify(self.work_for(game_id), game_id, change='media')

    def _auto_link(self, *, include_local=True, game_ids=None):
        with self.cache.connection() as conn:
            rows = conn.execute('SELECT rowid,game_id,work_id,auto_link,snapshot FROM library_versions WHERE removed=0 ORDER BY rowid').fetchall()
            states = {game_id: json.loads(raw).get('bindings', {})
                      for game_id, raw in conn.execute('SELECT game_id,data FROM game_media_state')}
        groups = {}
        versions = []
        for order, game_id, work_id, automatic, raw in rows:
            item = dict(order=order, game_id=game_id, work_id=work_id, automatic=automatic, snapshot=json.loads(raw))
            groups.setdefault(work_id, []).append(item)
            versions.append(item)
        index, by_id = {}, {item['game_id']: item for item in versions}
        def keys(item):
            snapshot = item['snapshot']
            prefix = (snapshot['engine'], tuple(snapshot['_edition']))
            result = [prefix + (name, binding['external_id'], binding.get('app_type'))
                      for name, binding in states.get(item['game_id'], {}).items() if binding.get('confirmed')]
            if include_local and snapshot.get('_work_identity'):
                result.append(prefix + ('local', tuple(snapshot['_work_identity'])))
            return result
        for item in versions:
            item['keys'] = keys(item)
            for key in item['keys']:
                index.setdefault(key, set()).add(item['game_id'])
        affected = None if game_ids is None else set(game_ids)
        if affected is not None:
            for identifier in list(affected):
                for key in by_id.get(identifier, {}).get('keys', []):
                    affected.update(index[key])
        # Keep the existing work's name, favorite, cover and explicit default.
        for current in versions:
            if affected is not None and current['game_id'] not in affected:
                continue
            old_work = current['work_id']
            if not current['automatic'] or len(groups[old_work]) != 1:
                continue
            targets = []
            candidates = {by_id[identifier]['work_id'] for key in current['keys'] for identifier in index[key]}
            for work_id in candidates:
                members = groups[work_id]
                if work_id == old_work or members[0]['order'] >= current['order']:
                    continue
                # A manually detached installation stays separate. A manually
                # assembled work can still receive another known version.
                if len(members) == 1 and not members[0]['automatic']:
                    continue
                if self._same_work(current, members, states, include_local=include_local):
                    targets.append(work_id)
            if len(targets) != 1:
                continue
            work_id = targets[0]
            self.link(work_id, [current['game_id']], automatic=True)
            groups[work_id].append(current)
            del groups[old_work]
            current['work_id'] = work_id

    @staticmethod
    def _same_work(current, members, states, *, include_local):
        target = current['snapshot']
        bindings = states.get(current['game_id'], {})
        common = False
        for member in members:
            other = member['snapshot']
            if target['engine'] != other['engine'] or target['_edition'] != other['_edition']:
                return False
            other_bindings = states.get(member['game_id'], {})
            for name, binding in bindings.items():
                other_binding = other_bindings.get(name, {})
                if binding.get('confirmed') and other_binding.get('confirmed'):
                    if (binding['external_id'] != other_binding['external_id']
                            or binding.get('app_type') != other_binding.get('app_type')):
                        return False
                    common = True
            identity = target.get('_work_identity')
            if include_local and identity and identity == other.get('_work_identity'):
                common = True
        return common

    def pin_cover(self, game_id, candidate_id=''):
        work_id = self.work_for(game_id)
        if not work_id:
            self.sync(game_ids=[game_id])
            work_id = self.work_for(game_id)
        with self.cache.transaction() as conn:
            conn.execute('UPDATE library_works SET cover_game_id=?,cover_candidate_id=? WHERE work_id=?', (game_id, candidate_id, work_id))
        self.notify(work_id, game_id)

    def media_referenced(self, game_id):
        with self.cache.connection() as conn:
            return bool(conn.execute('SELECT 1 FROM library_works WHERE cover_game_id=? UNION SELECT 1 FROM library_versions v JOIN library_works w USING(work_id) WHERE v.game_id=? LIMIT 1', (game_id, game_id)).fetchone())

    def remove_media(self, game_id, candidate_id):
        work_id = self.work_for(game_id)
        versions = self.versions(work_id) if work_id else []
        result = self.media.remove(game_id, candidate_id, related_game_ids=[v['game_id'] for v in versions])
        if work_id:
            work = self._work(work_id)
            if work['cover_game_id'] in result['cleared_covers']:
                with self.cache.transaction() as conn:
                    conn.execute("UPDATE library_works SET cover_candidate_id='' WHERE work_id=?", (work_id,))
        for owner in dict.fromkeys([game_id, *(v['game_id'] for v in versions)]):
            self.media.notify_changed(owner)
        return {'removed': result['removed']}

    def media_list(self, work_id, game_id):
        work = self._work(work_id)
        versions = self.versions(work_id)
        if game_id not in {v['game_id'] for v in versions}:
            raise ValueError('Version does not belong to this work')
        media = {v['game_id']: self.media.list(v['game_id']) for v in versions}
        owner = work['cover_game_id'] or game_id
        if owner not in media:
            media[owner] = self.media.list(owner)
        result = deepcopy(media[game_id])
        result['manual'] = bool(work['cover_candidate_id']) or media[owner]['manual']
        result['items'] = []
        seen = {}
        for version in versions:
            for raw in media[version['game_id']]['items']:
                item = {**raw, 'game_id': version['game_id'], 'candidate_id': raw['id'],
                        'id': hashlib.sha256((version['game_id'] + raw['id']).encode()).hexdigest(),
                        'versions': [version['version_label'] or version['game_version'] or version['title']]}
                item['selected'] = (version['game_id'] == work['cover_game_id'] and
                                    (raw['id'] == work['cover_candidate_id'] if work['cover_candidate_id'] else raw['selected']))
                key = raw.get('digest') or raw.get('url') or (raw['source'], raw['id'])
                if key in seen:
                    other = seen[key]
                    other['versions'] = list(dict.fromkeys(other['versions'] + item['versions']))
                    other['sources'] = list(dict.fromkeys(other['sources'] + item['sources']))
                    other['kinds'] = list(dict.fromkeys(other['kinds'] + item['kinds']))
                    other['releases'] = list({r['id']: r for r in other['releases'] + item['releases']}.values())
                    other['selected'] |= item['selected']
                else:
                    seen[key] = item
                    result['items'].append(item)
        result['items'].sort(key=media_order)
        result['selected_id'] = next((item['id'] for item in result['items'] if item['selected']), '')
        return result

    def removed(self, game_ids):
        # Snapshot before deletion, including engine/path information for history.
        self._sync(game_ids=game_ids, refresh_content=False)
        with self.cache.transaction() as conn:
            conn.executemany('UPDATE library_versions SET removed=1 WHERE game_id=?', [(i,) for i in game_ids])
            conn.executemany("UPDATE library_works SET default_game_id='' WHERE default_game_id=?", [(i,) for i in game_ids])
        for game_id in game_ids:
            self.notify(self.work_for(game_id), game_id)

    def delete(self, work_id):
        versions = self.versions(work_id)
        with self.cache.transaction() as conn:
            for version in versions:
                game_id = version['game_id']
                conn.execute('DELETE FROM library_versions WHERE game_id=?', (game_id,))
            conn.execute('DELETE FROM library_works WHERE work_id=?', (work_id,))
        self.records.delete([v['game_id'] for v in versions])
        self.notify(work_id)
        return [v['game_id'] for v in versions]

    def playtime(self, work_id, game_id='', *, offset=0, limit=50):
        return self.records.playtime(self.versions(work_id), game_id, offset=offset, limit=limit)

    def reading(self, work_id, game_id):
        return self.records.reading(self.versions(work_id), game_id)
