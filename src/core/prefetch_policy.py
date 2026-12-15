"""Negotiate session prediction with the host worker and the active game guest."""
from copy import deepcopy
from dataclasses import dataclass
import threading
import time
import uuid

from renpylens_sdk.contracts import ServiceError
from renpylens_sdk.story import same_position
from renpylens_sdk import prefetch_planning as planning
from settings_constraints import SETTING_CONSTRAINTS


BASIC_ENGINES = frozenset(('renpy', 'rpgmaker_mv', 'rpgmaker_mz'))
PLANNING_OPERATIONS = {
    'sizes': planning.sizes, 'histories': planning.histories, 'branch.rows': planning.branch_rows,
    'branch.plan': planning.branch_plan, 'plan': planning.plan, 'groups': planning.groups,
    'first_batch': planning.first_batch, 'branch.event': planning.branch_event,
    'route.revision': planning.route_revision,
    'route.revisions': lambda p: [planning.route_revision(dict(items=[row], state=p['state'])) for row in p['items']],
    'leases.invalid': planning.invalid_leases, 'job.relevant': planning.job_relevant,
    'job.plan': planning.job_plan, 'execution.plan': planning.execution_plan, 'completion': planning.completion,
}


def prefetch_scope(session, graph, route=()):
    return session or '', (graph or '', tuple(map(tuple, route)))


@dataclass(frozen=True)
class _Backoff:
    reason: str
    until: float
    delay: float


class PrefetchPolicy:
    def __init__(self, service=None, session_settings=None, session_scope=lambda: ('', ('', ()))):
        self.service = service
        self.session_settings = session_settings
        self.session_scope = session_scope
        self.generation = 0
        self.leases = {}
        self.lock = threading.Lock()
        self.backoffs = {}
        self.guest_reason = ''
        self.guest_retry_at = 0
        self.guest_retry_delay = 2

    def observe_guest(self, status):
        with self.lock:
            self.guest_reason = (status.get('reason') or 'guest-unavailable') if status.get('available') is False else ''
            if self.guest_reason:
                self.guest_retry_at = (float('inf') if 'restart' in self.guest_reason else
                                       time.monotonic() + self.guest_retry_delay)
                self.guest_retry_delay = min(60, self.guest_retry_delay*2)
            else:
                self.guest_retry_at = 0
                self.guest_retry_delay = 2

    @property
    def mode(self):
        return self.mode_for(self.session_scope())

    def mode_for(self, scope):
        engine, count = self.session_settings() if self.session_settings else ('', 10)
        if not count:
            return 'off'
        failed = self.backoffs.get(scope)
        if (time.monotonic() >= max(failed.until if failed else 0, self.guest_retry_at)
                and self.service is not None and self.service.providers()):
            return 'advanced'
        return 'basic' if engine in BASIC_ENGINES else 'off'

    @property
    def failure(self):
        failed = self.backoffs.get(self.session_scope())
        return failed.reason if failed else None

    @property
    def available(self):
        return self.mode != 'off'

    def reason(self, mode):
        if self.session_settings and not self.session_settings()[1]:
            return 'disabled'
        return self.failure or self.guest_reason or ('host-unavailable' if mode != 'advanced' else '')

    def invalidate(self, *, renegotiate=True):
        with self.lock:
            if renegotiate:
                self.backoffs.clear()
                self.guest_reason = ''
                self.guest_retry_at = 0
                self.guest_retry_delay = 2
            self.generation += 1
            for _revision, event, _scope in self.leases.values():
                event.set()

    def lease(self, revision, state):
        return self.lease_many([revision],state)[0]

    def lease_many(self, revisions, state, *, items=None):
        result = [(uuid.uuid4().hex,threading.Event()) for _ in revisions]
        session, (graph, _) = self.session_scope()
        session = state.get('session_id') or state.get('latest_session') or session
        graph = state.get('graph_id') or state.get('latest_graph') or graph
        scopes = []
        for index, revision in enumerate(revisions):
            route = items[index].get('choice_path', ()) if items is not None else (
                [(row['key'][-1], row['selection'][1] if row['selection'] is not None else None)
                 for row in (revision or {}).get('selections', ())]
            )
            scopes.append(prefetch_scope(session, graph, route))
        with self.lock:
            for (identity,event),revision,scope in zip(result,revisions,scopes):
                self.leases[identity] = (deepcopy(revision),event,scope)
        try:
            self.refresh_leases(state)
        except BaseException:
            with self.lock:
                for identity,event in result:
                    event.set()
                    self.leases.pop(identity,None)
            raise
        return result

    def release(self, identity):
        with self.lock:
            self.leases.pop(identity, None)

    def refresh_leases(self, state):
        session, (graph, _) = self.session_scope()
        session = state.get('session_id') or state.get('latest_session') or session
        graph = state.get('graph_id') or state.get('latest_graph') or graph
        groups = {}
        with self.lock:
            for identity, (revision, event, lease_scope) in self.leases.items():
                if not event.is_set() and lease_scope[0] == session and lease_scope[1][0] == graph:
                    groups.setdefault(lease_scope, []).append(dict(id=identity, revision=revision))
        invalid = []
        for lease_scope, leases in groups.items():
            invalid.extend(self.try_call('leases.invalid', dict(leases=leases, state=state, _scope=lease_scope),
                                         [row['id'] for row in leases]))
        with self.lock:
            for identity in invalid:
                if identity in self.leases:
                    self.leases[identity][1].set()

    def _scope_for(self, params):
        if '_scope' in params:
            return params['_scope']
        origin = params.get('job') or params.get('message') or params.get('state') or params
        if not origin.get('session_id'):
            return self.session_scope()
        menu = origin.get('menu_id') or (origin.get('node_id') if origin.get('type') == 'branch_prefetch' else None)
        choice = origin.get('choice_index', origin.get('selected'))
        route = ((menu, choice),) if menu else ()
        return prefetch_scope(origin['session_id'], origin.get('graph_id'), route)

    def call(self, method, params):
        scope = self._scope_for(params)
        if '_scope' in params:
            params = {key: value for key, value in params.items() if key != '_scope'}
        with self.lock:
            generation = self.generation
            backoff = self.backoffs.get(scope)
        mode = self.mode_for(scope)
        if mode == 'off':
            raise ServiceError('PREFETCH_UNAVAILABLE', 'Story prefetch plugin is unavailable')
        if method in ('sizes', 'plan', 'branch.plan', 'first_batch') and 'count' in params:
            params = {**params, 'count': min(params['count'], SETTING_CONSTRAINTS['prefetch_count']['max'])}
        if mode == 'basic':
            operation = PLANNING_OPERATIONS.get(method)
            if operation is None:
                raise ServiceError('PREFETCH_UNAVAILABLE', 'Engine requires advanced prefetch')
            result = operation(params)
            if generation != self.generation:
                raise ServiceError('PREFETCH_UNAVAILABLE', 'Story prefetch provider changed')
            return result
        try:
            result = self.service.call(method, params)
        except ServiceError as error:
            if error.code == 'CANCELLED':
                if generation != self.generation or self.mode_for(scope) != mode:
                    raise ServiceError('PREFETCH_UNAVAILABLE', 'Story prefetch provider changed') from error
                from concurrent.futures import CancelledError
                raise CancelledError('Story policy request cancelled') from error
            from core import logging as journal
            with self.lock:
                current = generation == self.generation and self.backoffs.get(scope) is backoff
                if current:
                    delay = min(60, 2 * backoff.delay) if backoff else 2
                    self.backoffs[scope] = _Backoff(error.code, time.monotonic() + delay, delay)
                    for _revision, event, lease_scope in self.leases.values():
                        if scope == lease_scope:
                            event.set()
            journal.emit('translation', 'translation.prefetch.unavailable', level='WARNING',
                         operation=method, error_code=error.code)
            if current and self.mode_for(scope) == 'basic' and method in PLANNING_OPERATIONS:
                return self.call(method, dict(params, _scope=scope))
            raise ServiceError('PREFETCH_UNAVAILABLE', 'Story prefetch plugin stopped responding') from error
        with self.lock:
            if (generation != self.generation or self.backoffs.get(scope) is not backoff
                    or time.monotonic() < self.guest_retry_at):
                raise ServiceError('PREFETCH_UNAVAILABLE', 'Story prefetch provider changed')
            self.backoffs.pop(scope, None)
        return result

    def try_call(self, method, params, unavailable=None):
        """Return an explicit unavailable value at optional base-flow boundaries."""
        try:
            return self.call(method, params)
        except ServiceError as error:
            if error.code != 'PREFETCH_UNAVAILABLE':
                raise
            return deepcopy(unavailable)

    def sizes(self, count):
        if count == 0:
            return {'batch':0,'lookahead':0}
        return self.try_call('sizes', {'count':count}, {'batch':0,'lookahead':0})

    def histories(self, **snapshot):
        if self.available:
            planned = self.try_call('histories', snapshot)
            if planned is not None:
                return [tuple(rows) for rows in planned]
        result = []
        for item in snapshot['items']:
            current = [row for row in snapshot['current'] if not same_position(row, item)]
            actual = snapshot['history'] + current
            result.append(tuple(deepcopy(actual[-snapshot['count']:])) if snapshot['count'] else ())
        return result

    def engine(self, engine, args, revision, read_resource, validate_resource=lambda:None):
        try:
            return self._engine(engine,args,revision,read_resource,validate_resource)
        except ServiceError as error:
            if error.code != 'PREFETCH_UNAVAILABLE':
                raise
            return None

    def _engine(self, engine, args, revision, read_resource, validate_resource):
        generation = self.generation
        session, (graph, _) = self.session_scope()
        state = args.get('state', {})
        route = ((engine, state.get('file') or args.get('frame')),)
        scope = prefetch_scope(session, graph, route)
        if self.mode_for(scope) != 'advanced':
            return None

        def check(plan_revision):
            validate_resource()
            active_session, (active_graph, _) = self.session_scope()
            if (generation != self.generation or plan_revision != revision
                    or (session,graph) != (active_session,active_graph)):
                raise ServiceError('CANCELLED', 'Candidate resource scope changed')

        check(revision)
        plan = self.call('engine.begin', dict(engine=engine, args=args, revision=revision, _scope=scope))
        supplied = {}
        while not plan['done']:
            check(plan['revision'])
            resources = {}
            for request in plan['requests']:
                identity = request['id']
                if identity not in supplied:
                    supplied[identity] = read_resource(request['request'])
                resources[identity] = supplied[identity]
            check(plan['revision'])
            plan = self.call('engine.step', dict(continuation=plan['continuation'], resources=resources, _scope=scope))
        check(plan['revision'])
        return plan['result']
