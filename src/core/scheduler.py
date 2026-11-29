"""Bounded translation workers with optional dedicated visible-page capacity."""
from itertools import count
from concurrent.futures import CancelledError
from queue import Empty, Full, PriorityQueue
from threading import Event, Thread, current_thread, Lock
import time
import uuid
from core import logging as journal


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
            self._jobs[job_id] = {'job_id':job_id, 'stage':'queued', 'background':background,
                                  'created_at':time.time(), 'progress_at':time.time(), **(metadata or {})}
            queue = self._realtime if not background and (metadata or {}).get('purpose') == 'realtime' else self._queue
            try:
                queue.put_nowait((10 if background else 0, next(self._sequence), job_id, target, args))
                journal.emit('translation', 'translation.queued', job_id=job_id, background=background,
                             queue_length=queue.qsize(), **(metadata or {}))
                return True
            except Full:
                self._jobs.pop(job_id, None)
                journal.emit('translation', 'translation.queue_rejected', level='WARNING', job_id=job_id,
                             reason='queue_full', **(metadata or {}))
                return False

    def progress(self, job_id, stage):
        with self._lock:
            if job_id in self._jobs:
                self._jobs[job_id].update(stage=stage, progress_at=time.time())

    def snapshot(self):
        with self._lock:
            return {'queue_length':sum(queue.qsize() for queue in self._queues()),
                    'jobs':[dict(job) for job in self._jobs.values()]}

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
            result = 'completed'
            try:
                self.progress(job_id, 'running')
                with journal.scope(job_id=job_id), journal.activity(lambda stage:self.progress(job_id, stage)):
                    journal.stage('running', event='translation.worker_started')
                    target(*args)
            except CancelledError:
                result = 'cancelled'
                journal.emit('translation','translation.worker_cancelled',job_id=job_id,reason='cancelled')
            except Exception as error:
                result = 'failed'
                journal.exception('translation', 'translation.worker.failed', error, job_id=job_id)
            finally:
                with self._lock:job=self._jobs.pop(job_id, {})
                if job.get('stage') in ('failed','cancelled','partial'):result=job['stage']
                journal.emit('translation', 'translation.worker_finished', job_id=job_id,
                             result=result,last_stage=job.get('stage', ''), duration_ms=round((time.time()-job.get('created_at', time.time()))*1000))
                queue.task_done()

    def close(self):
        with self._lock:self._closed.set()
        for queue in self._queues():
            while True:
                try:
                    _, _, job_id, _, _ = queue.get_nowait()
                except Empty:
                    break
                with self._lock:self._jobs.pop(job_id, None)
                journal.emit('translation','translation.worker_cancelled',job_id=job_id,reason='scheduler_closed')
                queue.task_done()
        deadline = time.monotonic() + 3
        for thread in self._threads:
            if thread is not current_thread():
                thread.join(timeout=max(0, deadline - time.monotonic()))
