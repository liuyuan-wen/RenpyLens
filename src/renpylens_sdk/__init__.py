"""Public, GUI-independent API for RenpyLens plugins."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import hashlib
from pathlib import Path
from typing import Callable, Iterator
from .types_generated import ServiceConsumer
from .http import HttpClient
from .translation_types import BatchRequest, BatchResult, TranslationProgress, TranslationHistoryEntry, NameUpdate



class PluginError(RuntimeError):
    """An error that the host can display to the user."""


class PluginCancelled(PluginError):
    pass


def entry_id(game_id: str, target_lang: str, identity: str = '') -> str:
    """Scope an explicit occurrence identity, or allocate a new independent ID.

    Prefer IDs supplied by the host; source text is not an occurrence identity.
    """
    import json
    import uuid
    return hashlib.sha256(json.dumps([game_id, target_lang, identity or uuid.uuid4().hex]).encode('utf-8')).hexdigest()


@dataclass
class TextEntry:
    id: str
    source: str
    translation: str = ""
    speaker: str = ""
    entry_type: str = "dialogue"
    character_id: str = ""
    character: dict = field(default_factory=dict)
    context: list[dict] = field(default_factory=list)
    version: str = ''
    typography: dict = field(default_factory=dict)
    style_spans: list[dict] = field(default_factory=list)
    token_values: dict = field(default_factory=dict)

    @classmethod
    def from_dict(cls, value: dict) -> "TextEntry":
        return cls(**{key: value[key] for key in cls.__dataclass_fields__ if key in value})


@dataclass
class TranslationResult:
    id: str
    translation: str
    source: str = ""
    name_updates: list[NameUpdate] = field(default_factory=list)
    style_spans: list[dict] = field(default_factory=list)


@dataclass
class MediaCandidate:
    """An HTTPS image or a relative image in this plugin's resources/data."""
    id: str = ""
    url: str = ""
    path: str = ""
    location: str = "resources"
    kind: str = "cover"
    label: str = ""


def to_dict(value) -> dict:
    return dict(value) if isinstance(value, dict) else asdict(value)


class _Texts:
    def __init__(self, context):
        self.context = context

    def open(self, game_id: str, target_lang: str):
        """Open a fixed game/language repository, including in background work."""
        from .repository import RepositoryClient
        repository = RepositoryClient(self.context.require('store.texts'), target_lang)
        try: repository.set_game('', game_id=game_id)
        except Exception:
            repository.close()
            raise
        self.context.defer(repository.close)
        return repository

    def iter_entries(self, scope: str = "cached", batch_size: int = 500) -> Iterator[list[TextEntry]]:
        """Yield batches from an immutable snapshot: current, cached, or full."""
        if scope not in {"current", "cached", "full"}:
            raise ValueError("scope must be current, cached, or full")
        if not 1 <= batch_size <= 2000:
            raise ValueError("batch_size must be between 1 and 2000")
        if not self.context._metadata().get('interactive'):
            from .contracts import ServiceError
            raise ServiceError('CONTEXT_REQUIRED', 'Open an explicit game/language repository outside workbench commands')
        service = self.context.require('workbench')
        bound = {'context':self.context._metadata()['command_context']}
        snapshot = service.call('command.texts.open', {**bound,'scope':scope})
        try:
            for offset in range(0, snapshot['count'], batch_size):
                rows = service.call('command.texts.read', {**bound,'snapshot':snapshot['id'],'offset':offset,'limit':batch_size})
                yield [TextEntry.from_dict(row) for row in rows]
        finally:service.call('command.texts.close', {**bound,'snapshot':snapshot['id']})


class _Translations:
    def __init__(self, context):
        self.context = context

    def providers(self) -> list[dict]:
        return self.context.require('translation').call('translation.providers', {})

    def open(self, provider_id: str, *, config=None, priority=None):
        from .batch import BatchClient
        if config is None: config = self.context.require('settings').call('settings.get', {})['values']
        inherited=self.context._metadata().get('translation_options',{})
        client = BatchClient(self.context.require('translation.batch'), provider_id, config,
            priority=priority or inherited.get('priority','background'),purpose=inherited.get('purpose','plugin'),quota=inherited.get('quota'))
        self.context.defer(client.close)
        return client

    def status(self, provider_id: str, *, config=None):
        if config is None:config=self.context.require('settings').call('settings.get',{})['values']
        return self.context.require('translation.schedule').call('status',{'provider_id':provider_id,'config':config})

    def translate_batch(self, request: BatchRequest, *, provider_id: str,
                        on_progress: Callable[[TranslationProgress], object] | None = None) -> BatchResult:
        with self.open(provider_id) as client:
            return client.translate_batch(request, on_progress=on_progress)

    def apply(self, results: list[TranslationResult], mode: str = "fill_missing") -> dict:
        """Commit validated results; manual edits are always preserved."""
        if mode not in {"fill_missing", "replace_machine"}:
            raise ValueError("Unknown write mode")
        if not self.context._metadata().get('interactive'):
            from .contracts import ServiceError
            raise ServiceError('CONTEXT_REQUIRED', 'Use the explicitly opened text repository to apply results')
        # Provider results can carry metadata in addition to a text update.
        # This command writes only the fields in its translation contract.
        rows = [to_dict(result) for result in results]
        return self.context.require('workbench').call('command.translations.apply', {
            'context':self.context._metadata()['command_context'],
            'results':[{key:row[key] for key in ('id','source','translation') if key in row} for row in rows],
            'mode':mode,
        })


class _Http:
    def __init__(self, context):
        self.context = context

    def request(self, method: str, url: str, **kwargs):
        """Return an httpx.Response; requests are bounded by the host timeout."""
        self.context.check_cancelled()
        kwargs.setdefault("timeout", self.context.timeout)
        kwargs["timeout"] = min(float(kwargs["timeout"]), self.context.timeout)
        response = self.context._http_client.request(method,url,**kwargs)
        response.raise_for_status()
        self.context.check_cancelled()
        return response

    def get(self, url: str, **kwargs):
        return self.request("GET", url, **kwargs)

    def post(self, url: str, **kwargs):
        return self.request("POST", url, **kwargs)


class _Media:
    def __init__(self, context):
        self.context = context

    def submit(self, candidates: list[MediaCandidate]) -> dict:
        """Add up to 100 candidates for this game; the user chooses the cover."""
        if len(candidates) > 100:
            raise ValueError("Submit at most 100 images")
        return self.context._call("media.submit", {"candidates": [to_dict(item) for item in candidates]})


class PluginContext(ServiceConsumer):
    """Created by RenpyLens. All UI/database interaction goes through the host."""

    def __init__(self, metadata: dict, call: Callable, cancelled: Callable, *, current_metadata=None, spawn=None, http_client: HttpClient | None=None):
        self.settings = metadata.get("settings", {})
        self.inputs = metadata.get("inputs", {})
        self.game_id = metadata.get("game_id", "")
        self.game_title = metadata.get("game_title", "")
        self.source_lang = metadata.get("source_lang", "")
        self.target_lang = metadata.get("target_lang", "")
        self.characters = metadata.get("characters", [])
        self.history = [TranslationHistoryEntry(**entry) for entry in metadata.get('history', [])]
        self.histories = [[TranslationHistoryEntry(**entry) for entry in history] for history in metadata.get('histories', [])]
        self.extract_names = bool(metadata.get('extract_names', False))
        self.collect_name_translations = bool(metadata.get('collect_name_translations', True))
        self.entity_protocol = metadata.get('entity_protocol', 'legacy')
        self.translator_id = metadata.get("translator_id", "")
        self.capabilities = metadata.get("capabilities", {})
        self.resource_dir = Path(metadata["resource_dir"])
        self.data_dir = Path(metadata["data_dir"])
        self.timeout = float(metadata.get("timeout", 120))
        self._remote_call = call
        self._cancelled = cancelled
        self._metadata = current_metadata or (lambda:metadata)
        self._spawn = spawn
        self._releases = []
        self._http_client=http_client if http_client is not None else HttpClient()
        if http_client is None:self.defer(self._http_client.close)
        self.texts = _Texts(self)
        self.translations = _Translations(self)
        self.http = _Http(self)
        self.media = _Media(self)
        from .clients import ConfigurationClient, SessionClient, TasksClient, InteractionClient
        self.config = ConfigurationClient(self)
        self.session = SessionClient(self)
        self.tasks = TasksClient(self)
        self.ui = InteractionClient(self)
        from .recognition import RecognitionClient
        self.ocr = RecognitionClient(self.require('ocr.recognition'), self.require('kernel.resources'))
        self._services = {}
        self._subscriptions = {}

    @property
    def caller(self):
        """Host-authenticated caller of the current operation (ID and generation)."""
        value = self._metadata().get('caller')
        return dict(value) if value else None

    @property
    def plugin_id(self): return self._metadata().get('plugin_id', '')

    @property
    def generation(self): return self._metadata().get('generation', 0)

    def provide(self, service: str, handlers: dict):
        """Register declared JSON service handlers during activation."""
        self._services[service] = handlers

    def _require(self, service: str):
        from .client import ServiceClient
        from .services_generated import SERVICES
        def call(method, params, *, provider=None, cancel=None, on_progress=None):
            cleanup = SERVICES.get(service,{}).get('methods',{}).get(method,{}).get('cleanup',False)
            return self._call('services.call', {'service':service, 'method':method, 'params':params,'provider':provider},
                              cancel=cancel, on_progress=on_progress, cleanup=cleanup)
        return ServiceClient(service, call, lambda:self._call('services.providers',{'service':service}))

    def emit(self, event: str, payload):
        return self._call('events.emit', {'event':event, 'payload':payload})

    def _subscribe(self, event: str, callback: Callable):
        if event not in self._subscriptions:
            self._call('events.subscribe', {'event':event})
            self._subscriptions[event] = []
        self._subscriptions[event].append(callback)
        def release():
            if callback in self._subscriptions.get(event, ()):
                self._subscriptions[event].remove(callback)
        self.defer(release)
        return release

    def defer(self, release: Callable):
        self._releases.append(release)
        return release

    def spawn(self, operation: Callable, *, name: str = 'plugin-task'):
        """Run generation-owned background work; operation receives a context.

        Its cancellation and service authority end when the plugin stops, not
        when the foreground request that created it completes.
        """
        if self._spawn is None:
            raise PluginError('This context does not support background tasks')
        return self._spawn(operation, name)

    def _invoke_service(self, service, method, params):
        return self._services[service][method](params)

    @property
    def cancelled(self) -> bool:
        return bool(self._cancelled())

    def check_cancelled(self):
        if self.cancelled:
            raise PluginCancelled("Plugin task cancelled")

    def _call(self, method, params, *, cancel=None, on_progress=None, cleanup=False):
        if not cleanup:self.check_cancelled()
        if cancel is not None or on_progress is not None:
            result = self._remote_call(method, params, cancel=cancel, on_progress=on_progress)
        else:
            result = self._remote_call(method, params)
        if not cleanup:self.check_cancelled()
        return result

    def choose_file(self, *, save: bool = False, title: str = "", filter: str = "") -> str:
        if not self._metadata().get('interactive'):
            from .contracts import ServiceError
            raise ServiceError('CONTEXT_REQUIRED', 'File selection requires an interactive command')
        return self._call("ui.choose_file", {"save": save, "title": title, "filter": filter})

    def progress(self, done: int, total: int, message: str = ""):
        self._call("ui.progress", {"done": done, "total": total, "message": message})

    def report_progress(self, value):
        """Send the JSON progress value declared by the current service method."""
        from .rpc import request_progress
        from .contracts import ServiceError
        self.check_cancelled()
        report = request_progress.get()
        if report is None:raise ServiceError('CONTEXT_REQUIRED','Progress requires an active service request')
        report(value)

    def log(self, message: str, level: str = "INFO", *, body: bool = False, event: str = 'plugin.message', details: dict | None = None):
        """Mark source/translation/prompt contents with body=True."""
        self._call("log", {"message": str(message), "level": level, "body": body,
                           'event':event,'details':details or {}})


class TranslatorPlugin:
    def translate_batch(self, entries: list[TextEntry], context: PluginContext) -> list[TranslationResult]:
        raise NotImplementedError


class CommandPlugin:
    def run(self, command_id: str, context: PluginContext):
        raise NotImplementedError
