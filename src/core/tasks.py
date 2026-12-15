"""One scoped workbench task; realtime translation has a separate scheduler."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from threading import Event, RLock
import time
import uuid
from core import logging as journal


class TaskCancelled(Exception):
    pass


class TaskService:
    PROGRESS_INTERVAL = .2

    def __init__(self, publish=None):
        self.publish = publish
        self._notified_rows = 0
        self._lock = RLock()
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="workbench-task")
        self.cancelled = Event()
        self.state = {"id":"", "state":"idle", "progress":0, "total":0, "message":""}
        self._resources = []
        self._closed = False

    @property
    def active(self):
        return self.state["state"] in ("running","cancelling")

    def start(self, kind, scope, operation, **metadata):
        with self._lock:
            if self._closed:
                raise TaskCancelled()
            if self.active:
                raise ValueError("A workbench task is already running")
            self.cancelled = Event()
            self.state = {"id":uuid.uuid4().hex, "kind":kind, "scope":scope, "state":"running",
                          "progress":0,"total":0,"message":"", "started_at":time.time(), **metadata}
            self._resources = []
            self._notified_rows = 0
            self._log_progress_at = 0
            self._progress_at = float('-inf')
            self._log_stage = ""
            journal.emit("tasks", "task.started", kind=kind, task_id=self.state["id"], scope=scope, **metadata)
            result = deepcopy(self.state)
            self._pool.submit(self._run, operation)
            self._notify()
            return result

    def _run(self, operation):
        terminal = {}
        try:
            with journal.scope(task_id=self.state["id"], game_id=self.state["scope"].get("game_id"), purpose=self.state["kind"]):
                result = operation(self)
            self.check()
            terminal = {"state":"completed", "result":result}
        except TaskCancelled:
            terminal = {"state":"cancelled"}
        except Exception as exc:
            if not self.cancelled.is_set():
                journal.exception("tasks", "task.failed", exc, task_id=self.state["id"])
            terminal = {"state":"cancelled"} if self.cancelled.is_set() else {"state":"failed", "error":str(exc)}
        finally:
            # Keep the slot occupied until every resource from this task is closed.
            # Publishing completion earlier allows a new task to replace its resources.
            for resource in reversed(self._resources):
                try:
                    resource.close()
                except Exception as exc:
                    journal.exception("tasks", "task.cleanup_failed", exc, task_id=self.state["id"])
                    terminal = {"state":"failed", "error":str(exc)}
            with self._lock:
                self._resources = []
                self.state.update(terminal)
                journal.emit("tasks", "task." + terminal["state"], level="DEBUG" if terminal["state"] == "failed" else "INFO",
                    task_id=self.state["id"], kind=self.state["kind"], progress=self.state["progress"], total=self.state["total"],
                    duration_ms=round((time.time()-self.state["started_at"])*1000),
                    counts={key: value for key, value in (terminal.get("result") or {}).items()
                            if key in {"count", "found", "written", "skipped", "failed"} and type(value) is int}
                           if isinstance(terminal.get("result"), dict) else {})
                self._notify()

    def retain(self, resource):
        self._resources.append(resource)
        return resource

    def check(self):
        if self.cancelled.is_set():
            raise TaskCancelled()

    def progress(self, current, total=0, message=""):
        with self._lock:
            self.check()
            self.state.update(progress=current,total=total,message=message)
            now = time.monotonic()
            # Every update reaches snapshot and the terminal event. Repeated
            # updates in one interval need only one broadcast.
            if now - self._log_progress_at >= 5:
                self._log_progress_at = now
                journal.emit("tasks", "task.progress", task_id=self.state["id"], progress=current, total=total)
            if now - self._progress_at >= self.PROGRESS_INTERVAL:
                self._progress_at = now
                self._notify()

    def translation_stats(self, stats):
        with self._lock:
            self.state["translation_stats"] = dict(stats)

    def append_scan_game(self, game):
        with self._lock:
            self.check()
            self.state["games"].append(game)

    def stage(self, stage):
        if stage != self._log_stage:
            self._log_stage = stage
            journal.emit("tasks", "task.stage", stage=stage, task_id=self.state["id"])

    def cancel(self, reason="user"):
        with self._lock:
            if self.active and not self.cancelled.is_set():
                journal.emit("tasks", "task.cancelling", task_id=self.state["id"], reason=reason)
                self.state["state"] = "cancelling"
                self.cancelled.set()
                self._notify()
        return self.snapshot()

    def snapshot(self):
        with self._lock:
            state = self.state
            if isinstance(state.get("result"), list):
                return {**{key:deepcopy(value) for key,value in state.items() if key != "result"}, "result":{"kind":"paged", "total":len(state["result"])}}
            return deepcopy(state)

    def _notify(self):
        publish = self.publish
        if publish is None:
            return
        if self.state.get("kind") != "library_scan":
            publish("task", self.snapshot())
            return
        with self._lock:
            rows = self.state["games"]
            offset = self._notified_rows
            payload = deepcopy({key: value for key, value in self.state.items() if key != "games"})
            payload.update(games=deepcopy(rows[offset:]), offset=offset, found=len(rows))
            publish("task", payload)
            self._notified_rows = len(rows)

    def inspect(self, task_id, *, cancel=False):
        with self._lock:
            if self.state['id'] != task_id:
                raise ValueError('Task is no longer current')
            return self.cancel() if cancel else self.snapshot()

    def plugin_call(self, method, params, *, plugin_id, panel_id):
        """Read/cancel/page one interface's task without exposing mutable state."""
        with self._lock:
            task = self.state
            if task.get('plugin_id') != plugin_id or (task.get('panel_id') and task['panel_id'] != panel_id):
                if method == 'tasks.get':
                    return {'id':'', 'state':'idle', 'progress':0, 'total':0, 'message':''}
                raise ValueError('Task belongs to another plugin interface')
            if params.get('task_id') and params['task_id'] != task['id']:
                raise ValueError('Task is no longer current')
            if method != 'tasks.results':
                return self.cancel() if method == 'tasks.cancel' else self.snapshot()
            offset, limit = params.get('offset', 0), params.get('limit', 200)
            if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 2000:
                raise ValueError('Invalid page bounds')
            rows = task.get('result')
            if not isinstance(rows, list):
                rows = []
            return {'entries':deepcopy(rows[offset:offset+limit]), 'total':len(rows), 'offset':offset}

    def close(self):
        self._closed = True
        self.cancel(reason="shutdown")
        self._pool.shutdown(wait=True, cancel_futures=True)
