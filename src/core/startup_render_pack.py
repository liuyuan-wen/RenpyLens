"""Publish complete startup packs and validate them against committed inputs."""
import hashlib
import json
from pathlib import Path
import os
from threading import Lock
import time
import uuid

from core import logging as journal
from fonts import embedded_config
from renpylens_semantics.render_pack import VERSION
# Older packs can contain RPG choices recorded before the prompt slot was resolved.
DISK_VERSION = 14


class StartupRenderPacks:
    def __init__(self, live, config, directory):
        self.live, self.config, self.directory = live, config, directory
        self.lock = Lock()
        self.ready = None
        self.durable = None
        live._startup_render_packs = self

    def address(self, scope, graph, policy):
        content = self.live.render_content_metadata()
        graph = content.get('content_graph') or graph
        identity = [DISK_VERSION, VERSION, *scope, graph, list(policy)]
        encoded = json.dumps(identity, ensure_ascii=True, separators=(',', ':')).encode('ascii')
        path = Path(self.directory()) / (hashlib.sha256(encoded).hexdigest() + '.json')
        return path, identity

    def load(self, scope, graph, policy, source):
        path, identity = self.address(scope, graph, policy)
        saved = self.read(path, identity, list(source))
        if saved and saved['pack'].get('persistent_scope'):
            # Persistent text is rebound only at this host's send boundary;
            # random graph IDs and wire revision histories remain per runtime.
            saved = dict(saved, pack=dict(saved['pack'], graph_id=graph))
        return saved

    def remember(self, scope, graph, policy, source):
        self.durable = scope, graph, policy, tuple(source)

    def prepare(self, graph):
        with self.lock:
            return self._prepare(graph) or self._prepare(graph)

    def for_launch(self, graph):
        """Stage the available projection without waiting for per-face warmup."""
        from core.interface_localization import presentation_labels
        from fonts.presentation import font_generation, ready_default_fonts

        cache = self.live.cache
        game, language = cache.game_id, self.config['target_lang']
        config = embedded_config(self.config, game)
        policy, revision = self.live.render_policy(), cache.runtime_revision()
        epoch = font_generation(game, config)
        ready = self.ready
        if (ready and ready[0][2:] == (revision, epoch)
                and (ready[1]['game_id'], ready[1]['target_lang'], ready[1]['graph_id']) == (game, language, graph)
                and self.live.render_projection_current(ready[1], revision, policy)):
            return ready[1]

        projection = self.live._render_cache_export
        stamp = cache.scope_token(), graph, revision, policy
        snapshot = projection[1] if projection and projection[0][:4] == stamp else {}
        wire = snapshot.get('_wire')
        units = snapshot.get('units', ()) if wire is None else wire[0]
        # A partial startup snapshot must not advertise a full mirror revision.
        return dict(game_id=game, target_lang=language, graph_id=graph, pack_version=VERSION, text_format=2,
                    units=list(units), labels=snapshot.get('labels') or presentation_labels(config, ()),
                    layout_policy=config['layout_policy'], font_generation=epoch,
                    fonts=ready_default_fonts(config, game),
                    **({'persistent_scope':snapshot['persistent_scope']} if snapshot.get('persistent_scope') else {}))

    def persist_current(self):
        with self.lock:
            self._persist_current()

    def _persist_current(self):
        """Checkpoint the last online projection after writers drain.

        Random wire graphs are deliberately absent from persistent identity.
        An old snapshot must never be relabelled with a newer storage stamp.
        """
        current = self.live._render_cache_export
        if not current or not current[1].get('persistent_scope'):
            return
        stamp, snapshot = current
        scope, graph, revision, policy, source = stamp[:5]
        if not source or stamp != self.live._render_stamp(graph):
            return
        pack = self.live._export_render_cache(snapshot, None, False)
        projection = self.live.startup_projection(pack)
        if projection is None or self.live._render_cache_export is not current:
            return
        path, identity = self.address(scope[:2], graph, policy)
        if (self.durable != (scope[:2], graph, policy, source)
                and self.write(path, dict(identity=identity,source=source,
                    pack=dict(pack,pack_version=VERSION),projection=projection))):
            self.remember(scope[:2], graph, policy, source)
            journal.emit('translation','presentation.pack_persisted',unit_count=len(pack['units']))

    def _prepare(self, graph):
        from fonts.presentation import font_generation, startup_font_plan
        cache = self.live.cache
        game, language = cache.game_id, self.config['target_lang']
        policy = self.live.render_policy()
        config = embedded_config(self.config, game)
        font = config['font_family']
        path, identity = self.address((game, language), graph, policy)
        source = cache.render_source_stamp()
        revision = cache.runtime_revision()
        memo_key = identity, source, revision, font_generation(game,config)
        if (source and self.ready and self.ready[0]==memo_key
                and self.live.render_projection_current(self.ready[1],revision,policy)
                and source==cache.render_source_stamp()):
            return self.ready[1]
        compiled = self.live.render_cache_snapshot(graph_id=graph, copy_result=False)
        if not compiled['ready']:
            return None
        if ((compiled['game_id'], compiled['target_lang'], compiled['graph_id']) != (game, language, graph)
                or policy != self.live.render_policy()):
            return None
        published = self.live._render_cache_export
        if published and published[1]['revision'] == compiled['revision']:
            # Compilation may have caught up commits made during its worker
            # read. Persist that completed stamp, not the pre-worker revision.
            source = list(published[0][4]) if published[0][4] else None
            revision = published[0][2]
            memo_key = identity, source, revision, font_generation(game, config)
        samples = []
        for row in compiled['units']:
            samples.append(row['translation'])
            samples.append((row.get('speaker') or {}).get('translation',''))
        for table in compiled['labels'].values():
            samples.extend(table.values())
        pack = {**compiled, 'pack_version':VERSION}
        # The durable text projection does not depend on cold font discovery.
        # Persist it while the game is booting; font readiness remains a
        # separate, checked requirement for the launch payload below.
        stable = (source and (cache.game_id,cache.target_lang)==(game,language)
                  and revision==cache.runtime_revision() and source==cache.render_source_stamp())
        if (stable and policy == self.live.render_policy()
                and self.live.render_projection_current(pack, revision, policy)
                and self.durable != ((game, language), graph, policy, tuple(source))):
            projection = self.live.startup_projection(pack)
            if projection is not None:
                if self.write(path, dict(identity=identity,source=source,pack=pack,projection=projection)):
                    self.remember((game, language), graph, policy, source)
                    journal.emit('translation', 'presentation.pack_persisted', unit_count=len(pack['units']))
        font_sample=''.join(sorted({char for sample in samples for char in sample}))
        payload = {**pack, **startup_font_plan(samples,config,game), 'font_sample':font_sample,'text_format':2}
        if pack.get('persistent_scope'):
            from fonts.presentation import renderer_font_plan
            from fonts.store import FontStore
            store=FontStore()
            payload['fonts']=renderer_font_plan(font_sample,payload['fonts'],store,config['layout_policy'])['fonts']
        stable = (source and (cache.game_id,cache.target_lang)==(game,language)
                  and revision==cache.runtime_revision() and source==cache.render_source_stamp())
        if (policy!=self.live.render_policy() or config['font_adaptation']!=embedded_config(self.config, game)['font_adaptation']
                or font!=embedded_config(self.config, game)['font_family']
                or (cache.game_id,self.config['target_lang'])!=(game,language)
                or not self.live.render_projection_current(pack,cache.runtime_revision(),policy)):
            return None
        if stable:
            self.ready = memo_key, payload
        else:
            journal.emit('translation','presentation.pack_write_deferred',level='DEBUG',
                         committed_inputs=bool(source),runtime_changed=revision!=cache.runtime_revision())
        return payload

    @staticmethod
    def read(path, identity, source):
        try:
            saved = json.loads(path.read_text('utf-8'))
            pack = saved['pack']
            persistent = pack.get('persistent_scope')
            if persistent is not None and (not isinstance(persistent,list) or len(persistent)!=4
                    or persistent != [*identity[2:5],identity[5][1]]):
                return None
            if (saved['identity']==identity and saved['source']==source and isinstance(pack['labels'],dict)
                    and pack['pack_version']==VERSION
                    and [pack['game_id'],pack['target_lang'],
                         (pack.get('persistent_scope') or ['', '', pack['graph_id']])[2]]==identity[2:5]
                    and isinstance(pack['units'],list) and len(saved['projection'])==3
                    and all(isinstance(part,dict) for part in saved['projection'])):
                return saved
        except (OSError, ValueError, KeyError, TypeError):
            return None

    @staticmethod
    def write(path, payload):
        pending = path.with_name(uuid.uuid4().hex+'.pending')
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            pending.write_text(json.dumps(payload, ensure_ascii=True, separators=(',', ':')), encoding='ascii')
            for attempt in range(6):
                try:
                    os.replace(pending,path)
                    return True
                except PermissionError as error:
                    if getattr(error,'winerror',None) not in (5,32) or attempt==5:
                        raise
                    time.sleep(.05*(attempt+1))
        except OSError as error:
            journal.exception('translation','presentation.pack_persist_failed',error)
        finally:
            try:
                pending.unlink(missing_ok=True)
            except OSError as error:
                journal.exception('translation','presentation.pack_cleanup_failed',error)
