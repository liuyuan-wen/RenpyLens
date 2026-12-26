"""Bounded bulk requests, coordinated writes and session-only failed entries."""
from concurrent.futures import CancelledError, FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextvars import copy_context
from contextlib import ExitStack
from threading import RLock, local
import time

from core import logging as journal
from core.tasks import TaskCancelled
from i18n import tr
from request_policy import (
    AdmissionState, RequestQuota, RequestOptions, admission_relevant, recovery_reasoning, request_preempted, translation_error_kind,
)
from renpylens_sdk.translation_types import BatchRequest, BatchResult
from translation_batch import MAX_BATCH_SOURCE_CHARS
from translation_errors import describe_translation_error


class SessionTranslationFailures:
    def __init__(self):
        self._lock = RLock()
        self._scopes = {}

    @staticmethod
    def key(scope):
        return scope["game_id"], scope["target_lang"]

    def record(self, scope, row, kind):
        with self._lock:
            self._scopes.setdefault(self.key(scope), {})[(row.get("id") or row["source"])] = (dict(row), kind)

    def discard(self, scope, source):
        with self._lock:
            entries = self._scopes.get(self.key(scope), {})
            entries.pop(source, None)
            if not entries:
                self._scopes.pop(self.key(scope), None)

    def rows(self, scope, *, recoverable=False, sources=None):
        with self._lock:
            return [dict(row) for row, kind in self._scopes.get(self.key(scope), {}).values()
                    if (not recoverable or kind in ("quality", "transient"))
                    and (sources is None or (row.get("id") or row["source"]) in sources)]

    def count(self, scope):
        with self._lock:
            return len(self._scopes.get(self.key(scope), {}))

    def clear(self, scope=None, game_ids=None):
        with self._lock:
            for key in list(self._scopes):
                if (scope is None and game_ids is None) or (scope is not None and key == self.key(scope)) or (
                        game_ids is not None and key[0] in game_ids):
                    del self._scopes[key]

    def prune(self, scope, repository):
        for row in self.rows(scope):
            if repository.has_translation_or_manual(row.get("id") or row["source"]):
                self.discard(scope, row.get("id") or row["source"])


class BulkTranslation:
    def __init__(self, *, task, scope, config, repository, failures, client_factory,
                 valid, foreground_pending, commit_lock, publish, admission=None, plugin_registry=None, batch_service=None):
        self.batch_service = batch_service
        self.plugin_registry = plugin_registry
        self.task, self.scope = task, scope
        self.config = dict(config)
        self.admission = admission or AdmissionState()
        self.repository, self.failures = repository, failures
        self.write_scope = repository.scope_token()
        self.client_factory, self.valid = client_factory, valid
        self.commit_lock, self.publish = commit_lock, publish
        self.quota = RequestQuota(int(config.get("bulk_translate_rpm", 60)), foreground_pending)
        self.stats = dict(written=0, skipped=0, failed=0, pending=0)
        self.statuses = {}
        self.automatic_recovery_rounds = 0
        self.shared_names_changed = False
        self._local = local()
        self._clients = []
        self._clients_lock = RLock()

    def check(self):
        self.task.check()
        if not self.valid():
            raise TaskCancelled()

    def _status(self, source, status):
        previous = self.statuses.get(source, "pending")
        if previous != status:
            self.stats[previous] -= 1
            self.stats[status] += 1
            self.statuses[source] = status

    def _progress(self, done, total, recovery):
        self.task.translation_stats(self.stats)
        self.task.progress(done, total, str(tr("bulk.recovering" if recovery else "bulk.translating")))

    def _request(self, batch, characters):
        self.check()
        if not hasattr(self._local, "client"):
            options = RequestOptions(batch_service=self.batch_service, plugin_registry=self.plugin_registry, admission=self.admission, cancel_event=self.task.cancelled,
                                     priority="background", quota=self.quota, purpose="bulk")
            client = self.client_factory(self.config["translation_engine"], self.config, options=options)
            self._local.client = client
            with self._clients_lock:
                self._clients.append(client)
        client = self._local.client
        kwargs = dict(source_lang=self.config["source_lang"], target_lang=self.scope["target_lang"],
                      game_title=self.repository.get_game_title(self.scope["game_id"]), characters=characters,
                      ids=[row.get("id", "") for row in batch],
                      token_values=[row.get("token_values", {}) for row in batch])
        texts = [row["source"] for row in batch]
        request = BatchRequest.from_texts(texts, **kwargs)
        relevance = admission_relevant.set(self.valid)
        try:
            while True:
                self.check()
                try:
                    return client.translate_batch(request)
                except CancelledError as error:
                    if not request_preempted(error) or self.quota.stopped.is_set():
                        raise
                    # Resume through the same destination queue and quota.
        finally:
            admission_relevant.reset(relevance)

    def _commit(self, batch, outcome):
        with self.commit_lock:
            self.check()
            completed = [index for index in range(len(batch)) if index not in outcome.pending]
            items = [{**batch[index], "translation":outcome.translations[index],
                      "speaker_translation":outcome.speaker_translations.get(index, '')}
                     for index in completed if outcome.translations[index] and index not in outcome.failures]
            versions = {row.get("id") or row["source"]:row["version"] for row in batch if row.get("version")}
            written = self.repository.commit_machine(items, scope=self.write_scope,
                expected_versions=versions, valid=self.valid) if items else set()
            self.shared_names_changed |= any(row.get('expected_name_revision') is not None and row.get('id') in written
                                             for row in items)
            for index, row in enumerate(batch):
                identity = row.get("id") or row["source"]
                current = self.repository.get_entry(identity)
                if current and (identity in written or self.repository.has_translation_or_manual(identity)):
                    self._status(identity, "written" if current["id"] in written or self.statuses.get(identity) == "written" else "skipped")
                    self.failures.discard(self.scope, identity)
                elif index not in outcome.pending:
                    self._status(identity, "failed")
                    self.failures.record(self.scope, row, outcome.failures.get(index, "quality"))
            self.task.translation_stats(self.stats)
        self.publish("texts", self.scope)

    def _phase(self, pool, rows, total, recovery):
        self.task.stage("recovery" if recovery else "translate")
        self._progress(0, total, recovery)
        rows = iter(rows)
        carry = None
        pending, exhausted, done_count = {}, False, 0
        daily_error = None
        concurrency = max(1, min(4, int(self.config.get("bulk_translate_concurrency", 2))))
        size = max(1, min(2000, int(self.config.get("bulk_translate_batch_size", 10))))
        while pending or not exhausted:
            self.check()
            while not exhausted and daily_error is None and len(pending) < concurrency:
                batch = []
                source_chars = 0
                while len(batch) < size:
                    self.check()
                    row = carry if carry is not None else next(rows, None)
                    carry = None
                    if row is None:
                        exhausted = True
                        break
                    if self.repository.has_translation_or_manual(row.get("id") or row["source"]):
                        self._status(row.get("id") or row["source"], "skipped")
                        self.failures.discard(self.scope, row.get("id") or row["source"])
                        done_count += 1
                    else:
                        length = len(row["source"])
                        if batch and source_chars + length > MAX_BATCH_SOURCE_CHARS:
                            carry = row
                            break
                        source_chars += length
                        if row.get('entry_type') == 'interface' and row.get('id'):
                            selected = self.repository.lookup(self.scope['game_id'], self.scope['target_lang'],
                                                              id=row['id'], for_edit=True)
                            if selected and (name := selected.get('interface_name', {}).get('linked')):
                                row = {**row, 'version': selected['version'],
                                       'expected_name_revision': name['revision']}
                        batch.append(row)
                if batch:
                    characters = self.repository.translation_context(self.scope["game_id"], batch)
                    future = pool.submit(copy_context().run, self._request, batch, characters)
                    pending[future] = batch
                self._progress(done_count, total, recovery)
            if not pending:
                break
            ready, _ = wait(pending, timeout=.05, return_when=FIRST_COMPLETED)
            fatal = None
            for future in ready:
                batch = pending.pop(future)
                self.check()
                outcome = future.result()
                self._commit(batch, outcome)
                done_count += len(batch)
                self._progress(done_count, total, recovery)
                if outcome.error is not None and translation_error_kind(outcome.error) not in ("transient", "too_large"):
                    if translation_error_kind(outcome.error)=='daily_quota':
                        daily_error=outcome.error
                        exhausted=True
                    else:fatal = outcome.error
            if fatal is not None:
                raise RuntimeError(describe_translation_error(fatal)) from fatal
        if daily_error is not None:
            raise RuntimeError(describe_translation_error(daily_error)) from daily_error

    def run(self, snapshot, *, retry_failed=False):
        total = len(snapshot)
        self.stats["pending"] = total
        started = time.monotonic()
        pool = ThreadPoolExecutor(max_workers=max(1, min(4, int(self.config.get("bulk_translate_concurrency", 2)))),
                                  thread_name_prefix="bulk-translation")
        try:
            self._phase(pool, snapshot, total, False)
            if not retry_failed and self.config.get("bulk_translate_auto_recover", True):
                sources = {source for source, status in self.statuses.items() if status == "failed"}
                remaining = self.failures.rows(self.scope, recoverable=True, sources=sources)
                if remaining:
                    self.automatic_recovery_rounds = 1
                    journal.emit("translation", "translation.batch_recovery", count=len(remaining))
                    with recovery_reasoning(True):
                        self._phase(pool, remaining, len(remaining), True)
            return {"count": total, **self.stats}
        finally:
            self.quota.stopped.set()
            pool.shutdown(wait=True, cancel_futures=True)
            try:
                with ExitStack() as cleanup:
                    for client in self._clients:
                        cleanup.callback(client.close)
            finally:
                self.task.translation_stats(self.stats)
                journal.emit("tasks", "task.translation_summary", **self.stats, requests=self.quota.requests,
                             plugin_requests=self.quota.plugin_requests,
                             splits=self.quota.splits, recoveries=self.quota.recoveries,
                             automatic_recovery_rounds=self.automatic_recovery_rounds,
                             duration_ms=round((time.monotonic() - started) * 1000))
