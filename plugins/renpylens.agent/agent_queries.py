"""Explicit read-only Agent adapters. No generic service forwarding is exported."""
from types import SimpleNamespace

from core.dialogue_history import DialogueHistory
from plugin_runtime.feature_packages import FEATURE_OWNERS
from . import agent_detection, agent_diagnostics
from .agent import CONTRACT, TOOLS
from .agent_observation import project_text
from renpylens_sdk.contracts import ServiceError, validate


class ReadQueries:
    def __init__(self, bridge, host, observation):
        self.bridge, self.host, self.observation = bridge, host, observation

    def call(self, service, method, params=None):
        return self.host.registry.runtime.call('renpylens.agent', service, method, params or {})

    def settings(self):
        return self.host.configuration.snapshot()['values']

    def session(self):
        return self.call('plugin.session', 'snapshot')

    def session_reference(self):
        # C2b owns the selection/admission scope. Reuse its opaque reference
        # whenever that adapter is installed; observation cursors stay separate.
        control = self.host.components.get('agent_game_control')
        return control.session_state()['session_ref'] if control is not None else self.observation.session_ref

    def games_list(self, params):
        rows = self.call('store.library', 'library.list')
        query = params.get('query', '').casefold()
        rows = [row for row in rows if not query or query in row.get('title', '').casefold()]
        offset, limit = params.get('offset', 0), params.get('limit', 20)
        games = []
        for row in rows[offset:offset + limit]:
            item = {key: row[key] for key in ('game_id', 'title', 'engine') if key in row}
            if row.get('game_version'):
                item['version'] = row['game_version']
            games.append(item)
        result = {'status': 'available', 'games': games, 'total': len(rows)}
        if offset + limit < len(rows):
            result['next_offset'] = offset + limit
        return result

    def games_detect(self, params):
        return agent_detection.detect_candidates(
            params['path'], lambda path: self.call('engines', 'detect', {'path': path}))

    def session_status(self, params):
        snapshot = self.session()
        scope, text = snapshot.get('scope', {}), snapshot.get('text', {})
        state = self.call('session', 'snapshot')
        values = self.settings()
        connected = bool((state.get('bridge') or {}).get('connected') or
                         (state.get('process') or {}).get('connected'))
        result = {'status': 'available' if connected else 'not_connected',
                  'session_ref': self.session_reference(),
                  'connected': connected, 'running': state.get('running') is True}
        if scope.get('game_id'):
            result['game_id'] = scope['game_id']
        if isinstance(values.get('target_lang'), str):
            result['target_lang'] = values['target_lang']
        try:
            mode = self.call('translation.presentation', 'snapshot').get('mode')
        except ServiceError as error:
            if error.code != 'SERVICE_UNAVAILABLE':
                raise
            mode = None
        if mode in ('overlay', 'embedded'):
            result['display_mode'] = mode
        return result

    def session_current(self, params):
        current = self.observation.current()
        if current['status'] != 'not_observed':
            return dict(current, session_ref=self.session_reference())
        # Take the cursor BEFORE reading the service: a concurrent publication
        # remains after this cursor, even when the snapshot already contains it.
        snapshot = self.session()
        if self.observation.session_ref != current['session_ref']:
            return dict(self.observation.current(), session_ref=self.session_reference())
        projected = project_text(snapshot.get('text', {}))
        projected.update(cursor=current['cursor'], session_ref=self.session_reference())
        return projected

    def session_history(self, params):
        session_ref = self.observation.session_ref
        reader = self.host.components.get('agent_session_reader')
        if reader is None:
            reader = self.host.components.get('translation')
        if reader is None or not hasattr(reader, 'observed_snapshot'):
            return {'status': 'not_observed', 'items': [], 'complete': False}
        options = dict(include_current=params.get('include_current', True), kind=params.get('kind', 'all'))
        # The gameplay wrapper supplies its own live config to DialogueHistory.
        if isinstance(reader, DialogueHistory):
            options['target_lang'] = self.settings().get('target_lang')
        result = reader.observed_snapshot(params.get('limit', 20), **options)
        if self.observation.session_ref != session_ref:
            return {'status': 'stale', 'complete': False, 'items': []}
        # Validate the restricted reader itself. Never forward unexpected keys.
        validate(result, TOOLS['session.history']['result'], CONTRACT['$defs'])
        return result

    def session_wait(self, params):
        result = self.observation.wait(after=params.get('after'), timeout_ms=params.get('timeout_ms', 15000),
            limit=params.get('limit', 32), cancel_event=self.bridge.access.cancelled)
        reference = self.session_reference()
        for event in result['events']:
            event['session_ref'] = reference
        return result

    def diagnostics_snapshot(self, params):
        runtime = self.host.registry.runtime
        selected = getattr(runtime, 'selected', {})
        values = self.settings()
        provider = values.get('translation_engine')
        provider_state = None
        if provider == '':
            provider_state = 'provider_unconfigured'
        elif (provider == 'builtin' and hasattr(runtime, 'states')
              and runtime.states.get(selected.get('builtin.channel')) != 'ready'):
            provider_state = 'provider_unavailable'

        control = self.host.components.get('agent_game_control')
        session = getattr(control, 'session', None)
        if (hasattr(session, 'bridge_requirement') and not hasattr(control, 'bridge_requirement')
                and not hasattr(control, 'diagnostic_state')):
            # Gameplay keeps the read-only preflight on the underlying session.
            control = SimpleNamespace(session_state=control.session_state,
                                      bridge_requirement=session.bridge_requirement)
        view = SimpleNamespace(components={'agent_game_control': control})
        cached = getattr(runtime, 'feature_access', None)
        access = cached.copy() if isinstance(cached, dict) else {}

        def status(_):
            # The presentation facade calls providers(), which refreshes grants.
            # With an embedded provider, read its cleanup-safe snapshot directly.
            service = 'presentation.embedded'
            if selected.get(service):
                state = self.call(service, 'snapshot')
                if type(state.get('available')) is bool:
                    access.setdefault(FEATURE_OWNERS[service], {'allowed': state['available']})
            else:
                state = self.call('translation.presentation', 'snapshot')
            return dict(display_mode=state.get('mode'), target_lang=values.get('target_lang'))

        return agent_diagnostics.collect_diagnostics(
            view, self.call, status, self.session_current, lambda: values,
            feature_access=access, provider_state=provider_state, control_enabled=self.bridge.access.control)

    def games_progress(self, params):
        identifier = params['game_id']
        games = [game for game in self.call('store.library', 'library.list') if game['game_id'] == identifier]
        if not games:
            raise ServiceError('GAME_NOT_FOUND', '')
        versions = [{'game_id': identifier, 'engine': games[0].get('engine', ''), 'removed': False}]
        reading = self.call('store.records', 'records.reading', {'versions': versions, 'game_id': identifier})
        times = self.call('store.records', 'records.playtime_summary', {'game_ids': [identifier]})
        result = {'status': 'available' if reading.get('status') == 'ready' else
                           'unsupported' if reading.get('status') == 'unsupported' else 'incomplete',
                  'game_id': identifier}
        if reading.get('status') == 'ready':
            result.update(read_count=reading['read'], total_count=reading['total'])
            if reading['total']:
                result['coverage'] = min(1, reading['read'] / reading['total'])
        if times:
            result['play_seconds'] = times[0]['total_seconds']
        return result


def register_queries(bridge, host, observation):
    """Register eight reads; activation owns subscriptions and observation lifecycle.

    Wire session.text to publish and lifecycle/rollback events to reset.
    Reset is registered with bridge.cleanups to fence access revocation.
    The returned release unregisters only these handlers.
    """
    queries = ReadQueries(bridge, host, observation)
    releases = []
    def clear():
        observation.reset('access_disabled')
    try:
        for tool in ('games.list', 'games.detect', 'diagnostics.snapshot', 'session.status',
                     'session.current', 'session.history', 'session.wait', 'games.progress'):
            method = getattr(queries, tool.replace('.', '_'))
            def handle(params, method=method, tool=tool):
                validate(params, TOOLS[tool]['params'], CONTRACT['$defs'])
                result = method(params)
                validate(result, TOOLS[tool]['result'], CONTRACT['$defs'])
                return result
            releases.append(bridge.register(tool, handle))
    except BaseException:
        for unregister in reversed(releases):
            unregister()
        raise
    bridge.cleanups.append(clear)
    def release():
        for unregister in reversed(releases):
            unregister()
        if clear in bridge.cleanups:
            bridge.cleanups.remove(clear)
    return release
