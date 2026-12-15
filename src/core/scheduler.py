"""Bounded translation workers with optional dedicated visible-page capacity."""
from dataclasses import dataclass, field
from itertools import count
from heapq import heapify
from concurrent.futures import CancelledError
from queue import Empty, Full, PriorityQueue
from threading import Event, Thread, current_thread, Lock
import time
import uuid
from core import logging as journal
from request_policy import RequestPriority, request_priority


@dataclass
class _Job:
    details: dict
    enqueued: float = field(default_factory=time.perf_counter)
    trace: dict = field(default_factory=journal.trace_fields)
    terminal: str = ''
    cancellation: dict = field(default_factory=dict)


class TranslationScheduler:
    def __init__(self, workers=3, capacity=64, *, realtime_workers=0):
        self._queue = PriorityQueue(capacity)
        self._realtime = PriorityQueue(capacity) if realtime_workers else self._queue
        self._sequence = count()
        self._closed = Event()
        self._lock = Lock()
        self._jobs = {}
        self._threads = [Thread(target=self._run, args=(self._queue,), daemon=True, name=f"translation-{i}")
                         for i in range(workers)]
        self._threads.extend(Thread(target=self._run, args=(self._realtime,), daemon=True,
                                    name=f"translation-realtime-{i}") for i in range(realtime_workers))
        for thread in self._threads:
            thread.start()

    def submit(self, target, args, *, background=False, job_id=None, metadata=None):
        job_id = job_id or uuid.uuid4().hex
        with self._lock:
            if self._closed.is_set():
                journal.emit('translation','translation.queue_rejected',job_id=job_id,reason='scheduler_closed',**(metadata or {}))
                return False
            self._jobs[job_id] = _Job({'job_id':job_id, 'stage':'queued', 'background':background,
                                  'created_at':time.time(), 'progress_at':time.time(), **(metadata or {})})
            self._jobs[job_id].trace.update({key:metadata[key] for key in
                ('game_id','target_lang','generation') if metadata and key in metadata})
            purpose = (metadata or {}).get('purpose', 'realtime')
            priority = request_priority(purpose, 'background' if background else 'foreground')
            visible = priority == RequestPriority.CURRENT_DIALOGUE
            queue = self._realtime if visible else self._queue
            try:
                queue.put_nowait((priority, next(self._sequence), job_id, target, args))
                journal.emit('translation', 'translation.queued', job_id=job_id, background=background,
                             queue_length=queue.qsize(), **(metadata or {}))
                return True
            except Full:
                self._jobs.pop(job_id, None)
                journal.emit('translation', 'translation.queue_rejected', level='WARNING', job_id=job_id,
                             reason='queue_full', **(metadata or {}))
                return False

    def cancel_queued(self, job_id, reason="superseded"):
        with self._lock:
            for queue in self._queues():
                with queue.mutex:
                    for index, entry in enumerate(queue.queue):
                        if entry[2] == job_id:
                            queue.queue.pop(index)
                            heapify(queue.queue)
                            queue.unfinished_tasks -= 1
                            if not queue.unfinished_tasks:
                                queue.all_tasks_done.notify_all()
                            queue.not_full.notify()
                            job = self._jobs.pop(job_id)
                            break
                    else:
                        continue
                break
            else:
                return False
        self._finish(job, None, 'cancelled', cancel_reason=reason, cancel_stage='queued')
        return True

    def progress(self, job_id, stage):
        with self._lock:
            job = self._jobs.get(job_id)
            if job:
                job.details.update(stage=stage, progress_at=time.time())
                if stage in ('partial', 'failed', 'cancelled'):
                    job.terminal = stage
                    if stage == 'cancelled':
                        job.cancellation.update(journal.cancellation_fields())

    def snapshot(self):
        with self._lock:
            return {'queue_length':sum(queue.qsize() for queue in self._queues()),
                    'jobs':[dict(job.details) for job in self._jobs.values()]}

    def _queues(self):
        return (self._queue,) if self._realtime is self._queue else (self._queue, self._realtime)

    def join(self):
        for queue in self._queues():
            queue.join()

    def _run(self, queue):
        while not self._closed.is_set():
            try:
                _, _, job_id, target, args = queue.get(timeout=.1)
            except Empty:
                continue
            started = time.perf_counter()
            with self._lock:
                job = self._jobs[job_id]
            result = 'completed'
            try:
                self.progress(job_id, 'running')
                with journal.scope(job_id=job_id, **job.trace), journal.activity(lambda stage:self.progress(job_id, stage)):
                    journal.stage('running', event='translation.worker_started',
                                  queue_wait_ms=round((started-job.enqueued)*1000))
                    target(*args)
            except CancelledError as error:
                result = 'cancelled'
                if getattr(error, 'cancel_stage', None):
                    job.cancellation['cancel_stage'] = error.cancel_stage
            except Exception as error:
                result = 'failed'
                journal.exception('translation', 'translation.worker.failed', error, job_id=job_id)
            finally:
                with self._lock:
                    self._jobs.pop(job_id)
                if result == 'completed' and job.terminal:
                    result = job.terminal
                self._finish(job, started, result, **job.cancellation if result == 'cancelled' else {})
                queue.task_done()

    def _finish(self, job, started, result, **fields):
        now = time.perf_counter()
        if result == 'cancelled':
            fields.setdefault('cancel_reason', 'shutdown' if self._closed.is_set() else 'cancelled')
        journal.emit('translation', 'translation.worker_finished', **job.trace, **fields,
                     job_id=job.details['job_id'], stage=result, result=result,
                     last_stage=job.details['stage'], duration_ms=round((now-job.enqueued)*1000),
                     queue_wait_ms=round(((started or now)-job.enqueued)*1000),
                     exec_ms=round((now-started)*1000) if started is not None else 0)

    def close(self):
        with self._lock:self._closed.set()
        for queue in self._queues():
            while True:
                try:
                    _, _, job_id, _, _ = queue.get_nowait()
                except Empty:
                    break
                with self._lock:
                    job = self._jobs.pop(job_id)
                self._finish(job, None, 'cancelled', cancel_reason='shutdown', cancel_stage='queued')
                queue.task_done()
        deadline = time.monotonic() + 3
        for thread in self._threads:
            if thread is not current_thread():
                thread.join(timeout=max(0, deadline - time.monotonic()))
