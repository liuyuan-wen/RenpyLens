"""Optional native policy port. Missing policy only retains actual read history."""
from copy import deepcopy
import threading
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


class PrefetchPolicy:
    def __init__(self, service=None, session_settings=None):
        self.service = service
        self.session_settings = session_settings
        self.generation = 0
        self.leases = {}
        self.lock = threading.Lock()
        self.failure = None

    @property
    def mode(self):
        engine, count = self.session_settings() if self.session_settings else ('', 10)
        if not count:
            return 'off'
        if self.service is not None and self.service.providers():
            return 'advanced'
        return 'basic' if engine in BASIC_ENGINES else 'off'

    @property
    def available(self):
        return self.failure is None and self.mode != 'off'

    def invalidate(self):
        with self.lock:
            self.failure = None
            self.generation += 1
            for _revision, event in self.leases.values():
                event.set()

    def lease(self, revision, state):
        return self.lease_many([revision],state)[0]

    def lease_many(self, revisions, state):
        result = [(uuid.uuid4().hex,threading.Event()) for _ in revisions]
        with self.lock:
            for (identity,event),revision in zip(result,revisions):
                self.leases[identity] = (deepcopy(revision),event)
        try:
            if not self.available:
                for _,event in result:
                    event.set()
            else:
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
        with self.lock:
            leases = [dict(id=identity, revision=revision) for identity, (revision, _event) in self.leases.items()]
        if not leases:
            return
        invalid = self.try_call('leases.invalid', dict(leases=leases, state=state),
            [row['id'] for row in leases]) if self.available else [row['id'] for row in leases]
        with self.lock:
            for identity in invalid:
                if identity in self.leases:
                    self.leases[identity][1].set()

    def call(self, method, params):
        mode = self.mode
        if self.failure is not None or mode == 'off':
            raise ServiceError('PREFETCH_UNAVAILABLE', 'Story prefetch plugin is unavailable')
        generation = self.generation
        if method in ('sizes', 'plan', 'branch.plan', 'first_batch') and 'count' in params:
            params = {**params, 'count': min(params['count'], SETTING_CONSTRAINTS['prefetch_count']['max'])}
        if mode == 'basic':
            operation = PLANNING_OPERATIONS.get(method)
            if operation is None:
                raise ServiceError('PREFETCH_UNAVAILABLE', 'Engine requires advanced prefetch')
            result = operation(params)
            if generation != self.generation or self.mode != mode:
                raise ServiceError('PREFETCH_UNAVAILABLE', 'Story prefetch provider changed')
            return result
        try:
            result = self.service.call(method, params)
        except ServiceError as error:
            if error.code == 'CANCELLED':
                if generation != self.generation or not self.available:
                    raise ServiceError('PREFETCH_UNAVAILABLE', 'Story prefetch provider changed') from error
                from concurrent.futures import CancelledError
                raise CancelledError('Story policy request cancelled') from error
            from core import logging as journal
            with self.lock:
                if generation == self.generation:
                    self.failure = error.code
                    self.generation += 1
                    for _revision, event in self.leases.values():
                        event.set()
            journal.emit('translation', 'translation.prefetch.unavailable', level='WARNING',
                         operation=method, error_code=error.code)
            raise ServiceError('PREFETCH_UNAVAILABLE', 'Story prefetch plugin stopped responding') from error
        if generation != self.generation or self.mode != mode:
            raise ServiceError('PREFETCH_UNAVAILABLE', 'Story prefetch provider changed')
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
        if not self.available:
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
        if not self.available:
            return None
        generation = self.generation
        validate_resource()
        plan = self.call('engine.begin', dict(engine=engine, args=args, revision=revision))
        while not plan['done']:
            validate_resource()
            if generation != self.generation or plan['revision'] != revision:
                raise ServiceError('CANCELLED', 'Candidate resource scope changed')
            resources = {row['id']: read_resource(row['request']) for row in plan['requests']}
            validate_resource()
            plan = self.call('engine.step', dict(continuation=plan['continuation'], resources=resources))
        validate_resource()
        if generation != self.generation or plan['revision'] != revision:
            raise ServiceError('CANCELLED', 'Candidate resource scope changed')
        return plan['result']
