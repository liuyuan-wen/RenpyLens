"""Dependency ordered activation with one registry for built-in and external plugins."""
from __future__ import annotations

from dataclasses import dataclass, field
import contextvars
import threading
from contextlib import ExitStack
from concurrent.futures import CancelledError
from functools import wraps
from .diagnostics import diagnostics as journal

from renpylens_sdk.contracts import (ServiceError, json_value, validate, CallIdentity,
    call_identity, call_cancelled, call_progress, CancellationSignal)
from .scope import ResourceScope
from renpylens_sdk import PluginCancelled
from renpylens_sdk.client import ServiceClient as PublicServiceClient
from renpylens_sdk.types_generated import ServiceConsumer
from renpylens_sdk.services_generated import DEFINITIONS, EVENTS

_call_chain = contextvars.ContextVar("plugin_service_chain", default=())
_disposing = contextvars.ContextVar('plugin_disposing', default=None)
_cleanup_chain = contextvars.ContextVar('plugin_cleanup_chain', default=False)


def failure_text(error):
    details = getattr(error, 'details', None)
    return (details.get('traceback') or str(error)) if isinstance(details, dict) else str(error)


def transition(method):
    """Serialize lifecycle changes without blocking the service registry lock."""
    @wraps(method)
    def run(self,*args,**kwargs):
        with self.lifecycle_lock:
            return method(self,*args,**kwargs)
    return run


@dataclass
class PluginDefinition:
    id: str
    provides: dict = field(default_factory=dict)
    requires: tuple = ()
    activate: object = None
    builtin: bool = False
    restart_required: bool = False
    contributions: dict = field(default_factory=dict)
    events: dict = field(default_factory=dict)
    subscribes: tuple = ()
    dependency_versions: dict = field(default_factory=dict)
    optional_requires: tuple = ()
    startup_critical: bool = True


class ServiceClient(PublicServiceClient):
    def __init__(self, runtime, caller, service, generation=None):
        self.runtime, self.caller, self.service = runtime, caller, service
        self.generation = generation
        super().__init__(service, lambda method,params,**options:runtime.call(caller,service,method,params,
            generation=generation,**options), lambda:runtime.providers(caller,service))


class ActivationContext(ServiceConsumer):
    def __init__(self, runtime, definition, scope, cancellation=None):
        self.runtime, self.definition, self.scope = runtime, definition, scope
        self.id = definition.id
        self.cancellation = cancellation or scope.cancelled

    @property
    def cancelled(self): return self.cancellation.is_set()

    def check_cancelled(self):
        if self.cancelled: raise ServiceError('CANCELLED','Plugin task cancelled')

    def report_progress(self, value):
        self.check_cancelled()
        report = call_progress.get()
        if report:report(value)

    def provide(self, service, handlers):
        if service not in self.definition.provides:
            raise ServiceError("UNDECLARED_SERVICE", f"{self.id} did not declare {service}")
        self.runtime.register(self.id, service, handlers)
        try: self.scope.defer(lambda: self.runtime.unregister(self.id, service))
        except Exception:
            self.runtime.unregister(self.id,service)
            raise

    def _require(self, service):
        if service not in (*self.definition.requires,*self.definition.optional_requires):
            raise ServiceError("UNDECLARED_DEPENDENCY", f"{self.id} did not declare {service}")
        return ServiceClient(self.runtime, self.id, service, self.scope.generation)

    def _subscribe(self, event, callback):
        if event not in self.definition.subscribes:
            raise ServiceError('UNDECLARED_EVENT', f'{self.id} cannot subscribe to {event}')
        release = self.runtime.subscribe(self.id, event, callback)
        try: self.scope.defer(release)
        except Exception:
            release()
            raise
        return release

    def emit(self, event, payload):
        if event not in self.definition.events:
            raise ServiceError('UNDECLARED_EVENT', f'{self.id} cannot emit {event}')
        validate(payload, self.definition.events[event], DEFINITIONS if event in EVENTS else None)
        with self.scope.call():
            self.runtime.emit(self.id, event, payload)

    def defer(self, release):
        return self.scope.defer(release)

    def before_stop(self, prepare):
        self.scope.before_stop(prepare)

    def spawn(self, operation, *, name=None):
        ended = threading.Event()
        signal = CancellationSignal(self.scope.cancelled,ended)
        task = ActivationContext(self.runtime,self.definition,self.scope,signal)
        def run():
            token = call_cancelled.set(signal)
            try:
                with self.scope.call(): operation(task)
            except ServiceError as error:
                if not signal.is_set():
                    threading.Thread(target=self.runtime.fail,args=(self.id,error),
                        kwargs={'generation':self.scope.generation},daemon=True).start()
            except Exception as error:
                threading.Thread(target=self.runtime.fail,args=(self.id,error),
                    kwargs={'generation':self.scope.generation},daemon=True).start()
            finally: call_cancelled.reset(token)
        thread = threading.Thread(target=run,name=name or 'plugin-task-'+self.id,daemon=True)
        self.scope.defer(lambda:thread.join(timeout=2))
        thread.start()
        return ended.set


class PluginRuntime:
    def __init__(self, definitions=(), *, bindings=None, publish=None):
        self.definitions = {}
        self.bindings = dict(bindings or {})
        self.publish = publish or (lambda *_: None)
        self.scopes, self.states, self.errors = {}, {}, {}
        self.services, self.listeners = {}, {}
        self.features = {}
        self.authorize_feature = None
        self.authorize_plugin_enable = None
        self.order = []
        self.lock = threading.RLock()
        self.lifecycle_lock = threading.RLock()
        self.generation = 0
        self.selected = {}
        self.extensions = {}
        self.resolution_errors = {}
        for definition in definitions:
            self.add(definition)

    def add(self, definition):
        if definition.id in self.definitions:
            raise ServiceError("DUPLICATE_PLUGIN", f"Duplicate plugin ID: {definition.id}")
        if definition.id.startswith(("renpylens.","kernel.")) and not definition.builtin:
            raise ServiceError("RESERVED_PLUGIN", "The renpylens namespace belongs to bundled plugins")
        self.definitions[definition.id] = definition
        self.states[definition.id] = "discovered"

    def resolve(self, *, isolate=False):
        providers = {}
        for definition in self.definitions.values():
            for service in definition.provides:
                providers.setdefault(service, []).append(definition.id)
        selected, extensions, errors = {}, {}, {}
        for service, candidates in providers.items():
            if self.definitions[candidates[0]].provides[service].get('multiplicity') == 'many':
                if service in self.bindings: raise ServiceError('INVALID_BINDING','An extension point does not take a single binding: '+service)
                extensions[service] = tuple(candidates)
                continue
            owner = self.bindings.get(service)
            if owner is None:
                defaults = [key for key in candidates if self.definitions[key].builtin]
                choices = defaults or candidates
                if len(choices) != 1:
                    error = ServiceError("AMBIGUOUS_SERVICE", f"Select a provider for {service}", candidates)
                    if not isolate or defaults: raise error
                    errors.update((key, error) for key in candidates)
                    continue
                owner = choices[0]
            if owner not in candidates:
                raise ServiceError("MISSING_PROVIDER", f"Selected provider for {service} is unavailable: {owner}")
            selected[service] = owner
        for service in self.bindings.keys() - providers.keys():
            raise ServiceError("MISSING_PROVIDER", f"Selected service is unavailable: {service}")
        order, visiting, visited = [], set(), set()

        def visit(owner):
            if owner in errors: raise errors[owner]
            if owner in visiting:
                raise ServiceError("DEPENDENCY_CYCLE", f"Plugin dependency cycle at {owner}")
            if owner in visited:
                return
            visiting.add(owner)
            try:
                for service in self.definitions[owner].requires:
                    if service not in selected and service not in extensions:
                        raise ServiceError("MISSING_DEPENDENCY", f"{owner} requires {service}")
                    for dependency in extensions.get(service,(selected.get(service),)):
                        constraint = self.definitions[owner].dependency_versions.get(service)
                        if constraint:
                            from .launchers import version_matches
                            version = self.definitions[dependency].provides[service].get('version','1.0.0')
                            if not version_matches(version,constraint):
                                raise ServiceError('SERVICE_VERSION',f'{owner} requires {service} {constraint}; selected provider uses {version}')
                        if dependency != owner: visit(dependency)
            except Exception as error:
                errors[owner] = error
                raise
            finally:
                visiting.remove(owner)
            visited.add(owner)
            order.append(owner)

        critical = {key for key,definition in self.definitions.items()
                    if definition.builtin and definition.startup_critical} | set(self.bindings.values())
        owners = sorted(self.definitions, key=lambda key: key not in critical) if isolate else self.definitions
        for owner in owners:
            definition = self.definitions[owner]
            if owner in errors or not definition.provides or any(name in extensions or selected.get(name) == owner for name in definition.provides):
                try: visit(owner)
                except Exception:
                    if not isolate or owner in critical: raise
        self.selected, self.extensions = selected,extensions
        self.resolution_errors = errors
        return order

    @transition
    def start(self, *, isolate=False):
        order = self.resolve(isolate=isolate)
        for owner,error in self.resolution_errors.items(): self.fail(owner,error)
        critical = {key for key,definition in self.definitions.items()
                    if definition.builtin and definition.startup_critical} | set(self.bindings.values())
        for owner in order:
            if self.states.get(owner) == 'failed': continue
            try:
                self._activate(owner)
            except Exception as error:
                affected = self.dependents(owner)
                self.fail(owner,error)
                if not isolate or critical.intersection(affected):
                    self.close()
                    raise
        return self

    def _activate(self, owner):
        self.check_cleanup({owner}, dependencies=True)
        self.generation += 1
        scope = self.scopes[owner] = ResourceScope(owner, self.generation)
        self.states[owner] = 'activating'
        self.changed(owner)
        definition = self.definitions[owner]
        if definition.activate:
            release = definition.activate(ActivationContext(self, definition, scope))
            if release: scope.defer(release)
        missing = [name for name in definition.provides
                   if (name in self.extensions or self.selected.get(name) == owner) and (owner, name) not in self.services]
        if missing:
            raise ServiceError('SERVICE_NOT_REGISTERED', f'{owner} did not provide {missing}')
        if self.states[owner] == 'failed':
            raise ServiceError('ACTIVATION_FAILED', self.errors[owner])
        self.states[owner] = 'ready'
        self.errors.pop(owner,None)
        self.order.append(owner)
        self.changed(owner)

    def changed(self, owner):
        scope = self.scopes.get(owner)
        self.publish('plugins.lifecycle', {'plugin_id':owner,'state':self.states[owner],
            'generation':scope.generation if scope else 0,'error':self.errors.get(owner,'')})
        definition = self.definitions.get(owner)
        if definition:
            for service in definition.provides:
                self.emit('kernel.resources','services.providers_changed',{
                    'service':service,'providers':self.providers(None,service)})

    def providers(self, caller, service, *, check_access=True):
        """Discover running, compatible providers without acquiring a dependency."""
        from renpylens_sdk.versions import version_matches
        definition = self.definitions.get(caller)
        constraint = definition.dependency_versions.get(service) if definition else None
        if check_access and self.authorize_feature:
            try:
                self.authorize_feature(service, 'access', {})
            except ServiceError:
                return []
        return [owner for owner in self.extensions.get(service,(self.selected.get(service),))
                if owner and self.states.get(owner)=='ready' and
                (not constraint or version_matches(self.definitions[owner].provides[service].get('version','1.0.0'),constraint))]

    def register(self, owner, service, handlers):
        spec = self.definitions[owner].provides[service]
        if handlers.keys() != spec["methods"].keys():
            raise ServiceError("SERVICE_METHODS", f"Methods differ from the contract for {service}")
        with self.lock:
            if (owner, service) in self.services:
                raise ServiceError("DUPLICATE_SERVICE", f"Duplicate service: {service}")
            self.services[owner, service] = dict(handlers)

    def unregister(self, owner, service):
        with self.lock:
            self.services.pop((owner, service), None)

    def call(self, caller, service, method, params, *, generation=None, cancel=None, on_progress=None, provider=None):
        definition = self.definitions.get(caller)
        if definition is None or service not in (*definition.requires, *definition.optional_requires, *definition.provides):
            raise ServiceError("UNDECLARED_DEPENDENCY", f"{caller} cannot call {service}")
        caller_scope = self.scopes.get(caller)
        disposing = _disposing.get() == caller
        if caller_scope is None or (generation is not None and generation != caller_scope.generation):
            raise ServiceError('PLUGIN_STOPPED', f'Caller generation is no longer active: {caller}')
        if service in self.extensions:
            if provider not in self.extensions[service]:
                raise ServiceError('SERVICE_PROVIDER_REQUIRED','Select an extension provider for '+service)
            owner = provider
        else:
            if provider is not None: raise ServiceError('INVALID_VALUE','Single services use their persisted binding')
            owner = self.selected.get(service)
        if owner is None or self.states.get(owner) != "ready":
            raise ServiceError("SERVICE_UNAVAILABLE", f"Service unavailable: {service}")
        if owner not in self.providers(caller,service,check_access=False):
            raise ServiceError('SERVICE_VERSION', f'No compatible provider for {service}')
        spec = self.definitions[owner].provides[service]
        contract = spec["methods"].get(method)
        if contract is None:
            raise ServiceError("UNKNOWN_METHOD", f"Unknown service method: {service}.{method}")
        if contract.get('startup_only') and (not definition.builtin or caller not in {'kernel.data_ready','kernel.storage_ready','kernel.transfer'}):
            raise ServiceError('STARTUP_ONLY', 'Storage transfer is available only during startup')
        cleanup = disposing or _cleanup_chain.get() or contract.get('cleanup', False) and not caller_scope.closed
        if self.authorize_feature and not cleanup:
            self.authorize_feature(service, method, params)
        if caller_scope.cancelled.is_set() and not cleanup:
            raise ServiceError('PLUGIN_STOPPED', f'Caller generation is no longer active: {caller}')
        params = json_value(params)
        validate(params, contract["params"], spec.get("$defs"))
        chain = _call_chain.get()
        key = (owner, service, method)
        if key in chain and not contract.get('reentrant', False):
            raise ServiceError("REENTRANT_CALL", f"Recursive service call: {service}.{method}")
        if not self.definitions[owner].builtin and any(item[0] == owner for item in chain):
            raise ServiceError('REENTRANT_CALL', 'A serialized worker cannot wait on another operation in itself')
        token = _call_chain.set((*chain, key))
        identity = call_identity.set(CallIdentity(caller, caller_scope.generation))
        cancellation = call_cancelled.set(CancellationSignal(None if cleanup else cancel,
            None if cleanup else call_cancelled.get(), None if cleanup else caller_scope.cancelled,
            None if cleanup else self.scopes[owner].cancelled))
        cleanup_token = _cleanup_chain.set(cleanup)
        receiver = on_progress or call_progress.get()
        def report(value):
            validate(value, contract.get('progress', {}), spec.get('$defs'))
            if receiver: receiver(json_value(value))
        progress = call_progress.set(report if receiver else None)
        try:
            if call_cancelled.get().is_set():
                raise ServiceError('CANCELLED', 'Service call cancelled')
            with ExitStack() as calls:
                if caller != owner and not cleanup: calls.enter_context(caller_scope.call())
                calls.enter_context(self.scopes[owner].call(cleanup=cleanup))
                result = json_value(self.services[owner, service][method](params))
                validate(result, contract["result"], spec.get("$defs"))
                if self.authorize_feature and not cleanup:
                    self.authorize_feature(service, method, params)
                if call_cancelled.get().is_set() and not cleanup:
                    raise ServiceError('CANCELLED', 'Discarded a cancelled service result')
                if caller_scope.cancelled.is_set() and not cleanup:
                    raise ServiceError('PLUGIN_STOPPED', f'Discarded a late result for {caller}')
                return result
        except (PluginCancelled, CancelledError) as error:
            raise ServiceError('CANCELLED',str(error)) from error
        finally:
            call_progress.reset(progress)
            _cleanup_chain.reset(cleanup_token)
            call_cancelled.reset(cancellation)
            call_identity.reset(identity)
            _call_chain.reset(token)

    def invoke_feature(self, owner, method, params, *, handler=None, timeout=None, cancel=None):
        if self.states.get(owner) != 'ready' or owner not in self.features:
            raise ServiceError('SERVICE_UNAVAILABLE', f'Plugin unavailable: {owner}')
        chain = _call_chain.get()
        if any(item[0] == owner for item in chain):
            raise ServiceError('REENTRANT_CALL', 'Recursive worker operation: '+owner)
        token = _call_chain.set((*chain,(owner,'feature',method)))
        try:
            with self.scopes[owner].call():
                return self.features[owner](method, params, handler=handler, timeout=timeout,
                    cancel=CancellationSignal(cancel, call_cancelled.get(), self.scopes[owner].cancelled))
        finally:
            _call_chain.reset(token)

    def subscribe(self, owner, event, callback):
        with self.lock:
            self.listeners.setdefault(event, []).append((owner, callback))
        def release():
            with self.lock:
                values = self.listeners.get(event, [])
                if (owner, callback) in values:
                    values.remove((owner, callback))
        return release

    def emit(self, owner, event, payload):
        if event.startswith('kernel.') and owner != 'kernel.resources':
            raise ServiceError('EVENT_OWNER','Only the host can emit kernel lifecycle events')
        for service, provider in self.selected.items():
            if event in self.definitions[provider].provides[service].get('events', ()) and owner != provider:
                raise ServiceError('EVENT_OWNER', f'{owner} is not the selected publisher of {event}')
        value = json_value(payload)
        with self.lock:
            listeners = tuple(self.listeners.get(event, ()))
        for target, callback in listeners:
            scope = self.scopes.get(target)
            if scope and not scope.cancelled.is_set():
                failure = None
                identity = call_identity.set(CallIdentity(owner,self.scopes[owner].generation if owner in self.scopes else 0))
                try:
                    with scope.call(): callback(json_value(value))
                except Exception as error:
                    journal.exception('plugins', 'plugins.event.failed', error,
                        plugin_id=target, event_name=event, publisher_id=owner, generation=scope.generation)
                    failure = error
                finally:
                    call_identity.reset(identity)
                if failure:
                    threading.Thread(target=self.fail,args=(target,failure),
                        kwargs={'generation':scope.generation},daemon=True,name='plugin-event-failure').start()
        self.publish('plugins.event', {'plugin_id':owner, 'name':event, 'payload':value})

    @transition
    def fail(self, owner, error, *, generation=None):
        if generation is not None and (owner not in self.scopes or self.scopes[owner].generation != generation):
            return
        journal.exception('plugins', 'plugins.failed', error, plugin_id=owner, generation=generation)
        affected = self.dependents(owner)
        for key in affected:
            self.states[key] = 'failed'
            self.errors[key] = failure_text(error)
            self.changed(key)
            if key in self.scopes: self.scopes[key].stop()
        cleanup = [*self.order,*[key for key in affected if key in self.scopes and key not in self.order]]
        for key in reversed(cleanup):
            if key in affected: self._dispose(key)

    def dependents(self, owner):
        affected = {owner}
        while True:
            found = {key for key,definition in self.definitions.items()
                     if any(affected.intersection(self.extensions.get(service,(self.selected.get(service),))) for service in definition.requires)}
            if found <= affected: break
            affected.update(found)
        return affected

    def check_cleanup(self, owners, *, dependencies=False):
        owners = set(owners)
        if dependencies:
            pending = list(owners)
            while pending:
                definition = self.definitions.get(pending.pop())
                if definition is None: continue  # A newly installed or disabled plugin still has its old scope.
                for service in definition.requires:
                    for dependency in self.extensions.get(service, (self.selected.get(service),)):
                        if dependency is not None and dependency not in owners:
                            owners.add(dependency)
                            pending.append(dependency)
        failures = [{'plugin_id':owner, 'generation':self.scopes[owner].generation,
                     'reasons':[str(error) for error in self.scopes[owner].cleanup_errors]}
                    for owner in sorted(owners) if owner in self.scopes and self.scopes[owner].cleanup_errors]
        if failures:
            raise ServiceError('PLUGIN_CLEANUP', 'Plugin resources could not be released. Restart before retrying.',
                               {'plugins':failures, 'restart_required':True})

    @transition
    def reload(self, owner):
        affected = self.dependents(owner)
        self.check_cleanup(affected, dependencies=True)
        if self.definitions[owner].restart_required:
            raise ServiceError('RESTART_REQUIRED', 'This plugin requires a restart')
        order = [key for key in self.resolve() if key in affected]
        for key in affected:
            if key in self.scopes: self.scopes[key].stop()
        errors = []
        for key in reversed(order): errors.extend(self._dispose(key))
        self.order = [key for key in self.order if key not in affected]
        if errors: self.check_cleanup(affected)
        try:
            for key in order: self._activate(key)
        except Exception as error:
            self.fail(key, error)
            raise

    @transition
    def stop_plugin(self, owner):
        return self.stop_plugins({owner})

    @transition
    def stop_plugins(self, owners):
        affected = set().union(*(self.dependents(owner) for owner in owners))
        self.check_cleanup(affected)
        errors = []
        for key in affected:
            if key in self.scopes: self.scopes[key].stop()
        for key in reversed(self.order):
            if key in affected:
                errors.extend(self._dispose(key))
                if self.states.get(key) != 'failed': self.states[key] = 'stopped'
                self.changed(key)
        self.order = [key for key in self.order if key not in affected]
        if errors: self.check_cleanup(affected)

    def _dispose(self, owner):
        if self.scopes[owner].closed: return self.scopes[owner].close()
        token = _disposing.set(owner)
        try:
            errors = self.scopes[owner].close()
            if errors:
                message = '; '.join([*[str(error) for error in errors], 'Restart before retrying.'])
                for key in self.dependents(owner):
                    self.states[key] = 'failed'
                    self.errors[key] = message
                    self.changed(key)
            return errors
        finally:
            if hasattr(self, 'resources'): self.resources.revoke(owner)
            _disposing.reset(token)
            self.emit('kernel.resources','kernel.scope_stopped',{'plugin_id':owner,'generation':self.scopes[owner].generation})

    def prepare_stop(self):
        errors = []
        for owner in reversed(self.order):
            if self.states[owner] == 'ready':
                errors.extend(self.scopes[owner].prepare_stop())
        return errors

    @transition
    def close(self):
        errors = []
        for owner in reversed(self.order):
            self.scopes[owner].stop()
            errors.extend(self._dispose(owner))
            if self.states[owner] != "failed":
                self.states[owner] = "stopped"
                self.changed(owner)
        self.order.clear()
        return errors

    def contributions(self, kind):
        return [dict(item, plugin_id=owner, generation=self.scopes[owner].generation) for owner in self.order if self.states[owner] == "ready"
                for item in self.definitions[owner].contributions.get(kind, [])]
