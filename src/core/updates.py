"""Trusted desktop update orchestration. No plugin service is registered here."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import hashlib
import logging
import os
from pathlib import Path
import sys
import threading
import time
import uuid

from updater import (Cancellation, UpdateError, cache_root, download_archive, fetch_signed_latest,
                     production_trust, verify_and_stage, discard_stage, fetch_latest_release, is_newer_version,
                     retire_archive)
from update_crypto import verify_signature, validate_trust
from update_manifest import (MANIFEST, checked_stat, is_runtime_dependency, read_json,
                             validate_manifest, version)
from update_profile import validate_profile

COMMANDS = {'updates.online_check', 'updates.download_start', 'updates.status', 'updates.cancel'}
ADMISSIONS = {'games.select', 'games.activate', 'games.launch', 'games.start', 'games.attach',
              'start_bridge', 'session.restore', 'translation.retranslate', 'texts.retranslate',
              'translation.test', 'translation.trial', 'ocr.start', 'ocr.preview.translate',
              'start', 'translate', 'foreground', 'tasks.start', 'translate_batch', 'retranslate'}
TERMINAL = {'ready', 'failed', 'cancelled'}


def verify_local_file(root, record, cancel=None):
    path = Path(root)/record['path']
    for parent in (path, *path.parents):
        checked_stat(parent)
        if parent == Path(root): break
    if path.stat().st_size != record['size']: return False
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(65536), b''):
            if cancel: cancel.check()
            digest.update(chunk)
    return digest.hexdigest() == record['sha256']


class UpdateService:
    def __init__(self, current_version, *, publish=None, activity=None, install_dir=None,
                 frozen=None, trust=None, fetch=None, download=None, stage=None, manual_fetch=None, profile_dir=None):
        from renpylens_sdk.paths import application_directory, profile_directory
        self.install_dir = Path(install_dir) if install_dir else application_directory()
        self.profile_dir = Path(profile_dir) if profile_dir is not None else profile_directory()
        self.frozen = getattr(sys, 'frozen', False) if frozen is None else frozen
        self.current_version = current_version
        self.publish = publish or (lambda *_: None)
        self.activity = activity or (lambda: {})
        self.trust = production_trust() if trust is None else trust
        self.fetch = fetch or fetch_signed_latest
        self.manual_fetch = manual_fetch or fetch_latest_release
        self.download = download or download_archive
        self.stage = stage or verify_and_stage
        self.lock = threading.RLock()
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='update-download')
        self.cancellation = Cancellation()
        self.check_cancel = Cancellation()
        self.future = None
        self.offer = None
        self.old_manifest = None
        self.staged = None
        self.archive = None
        self.blocked = bool(os.environ.get('RENPYLENS_UPDATE_PIPE'))
        self.admissions = 0
        self.closed = False
        self.last_event = 0
        self.state = {'seq':0, 'phase':'idle', 'received_bytes':0, 'total_bytes':0}

    def environment_reason(self):
        if not self.frozen or any((path/'.git').exists() for path in (self.install_dir,*self.install_dir.parents)):
            return 'source_mode'
        if sys.platform != 'win32': return 'unsupported_platform'
        try:
            if not validate_trust(self.trust): return 'untrusted_release'
            raw = (self.install_dir/MANIFEST).read_bytes()
            for name in (MANIFEST, MANIFEST+'.sig'):
                checked_stat(self.install_dir/name)
            verify_signature('manifest', raw, read_json((self.install_dir/(MANIFEST+'.sig')).read_bytes()), self.trust)
            manifest = validate_manifest(read_json(raw))
            if manifest['version'] != self.current_version: return 'legacy_manifest'
            helper = next(record for record in manifest['files'] if record['path']=='renpylens-updater.exe')
            if not verify_local_file(self.install_dir, helper): return 'updater_invalid'
            self.old_manifest = manifest
            validate_profile(self.install_dir, self.profile_dir, manifest['files'])
        except UpdateError as error:
            return error.reason
        except (OSError, ValueError, StopIteration):
            return 'legacy_manifest'
        return None

    def status(self):
        with self.lock: return dict(self.state)

    def _state(self, **fields):
        with self.lock:
            self.state.update(fields)
            self.state['seq'] += 1
            now = time.monotonic()
            if now - self.last_event < .25 and self.state['phase'] not in TERMINAL:
                return
            self.last_event = now
            snapshot = dict(self.state)
        self.publish('updates.progress', snapshot)

    def online_check(self):
        with self.lock:
            if self.closed or self.blocked or self.staged or self.future and not self.future.done():
                return {'status':'failed','current_version':self.current_version,
                        'release_url':'https://github.com/liuyuan-wen/RenpyLens/releases/latest',
                        'packages':[],'reason':'update_busy'}
        reason = self.environment_reason()
        result = {'status':'manual_only' if reason else 'current', 'current_version':self.current_version,
                  'release_url':'https://github.com/liuyuan-wen/RenpyLens/releases/latest', 'packages':[]}
        if reason: result['reason'] = reason
        try:
            release = self.fetch(trust=self.trust, cancel=self.check_cancel)
            latest = release['latest']
            result.update(target_version=latest['version'], release_url=latest['release_url'], notes_summary=latest['notes_summary'])
            if reason:
                if not is_newer_version(latest['version'], self.current_version): result['status'] = 'current'
                return result
            if version(latest['version']) <= version(self.current_version): return result
            if version(self.current_version) < version(latest['minimum_installed_version']):
                return {**result,'status':'manual_only','reason':'legacy_manifest'}
            kinds = ['full']
            if latest['packages'].get('patch') and self._base_matches(latest): kinds.insert(0,'patch')
            preferred = 'patch' if 'patch' in kinds and latest['packages']['patch']['size'] < latest['packages']['full']['size'] else 'full'
            with self.lock:
                if self.closed or self.blocked or self.staged or self.future and not self.future.done():
                    return {**result,'status':'failed','reason':'update_busy'}
                self.offer = {'id':uuid.uuid4().hex, 'release':release, 'kinds':kinds}
                result.update(status='available',offer_id=self.offer['id'],preferred_kind=preferred,
                    packages=[{'kind':kind,'size':latest['packages'][kind]['size']} for kind in kinds])
            return result
        except (UpdateError, ValueError, OSError) as error:
            if reason:
                manual, _ = self.manual_fetch('liuyuan-wen/RenpyLens')
                if manual:
                    result.update(target_version=manual.tag_name, release_url=manual.html_url)
                    if not is_newer_version(manual.tag_name, self.current_version): result['status'] = 'current'
                return result
            return {**result,'status':'failed','reason':getattr(error,'reason','invalid_release')}

    def _base_matches(self, latest):
        if self.old_manifest['runtime_deps_hash'] != latest['runtime_deps_hash']: return False
        try:
            return all(verify_local_file(self.install_dir, record, self.check_cancel)
                       for record in self.old_manifest['files'] if is_runtime_dependency(record['path']))
        except (OSError, ValueError): return False

    def download_start(self, offer_id, kind):
        with self.lock:
            if self.closed or self.blocked or self.future and not self.future.done(): raise UpdateError('update_busy')
            reason = self.environment_reason()
            if reason: raise UpdateError(reason)
            if not self.offer or self.offer['id'] != offer_id or kind not in self.offer['kinds']: raise UpdateError('stale_offer')
            if self.staged: raise UpdateError('update_busy')
            self.cancellation = Cancellation()
            release = self.offer['release']
            job_id = str(uuid.uuid4())
            package = release['latest']['packages'][kind]
            self._state(job_id=job_id, phase='downloading', kind=kind, target_version=release['latest']['version'],
                        received_bytes=0, total_bytes=package['size'], reason=None)
            self.future = self.executor.submit(self._download, job_id, release, kind)
            return self.status()

    def _download(self, job_id, release, kind):
        try:
            path = self.download(release['latest']['packages'][kind], cancel=self.cancellation,
                progress=lambda done,total:self._state(received_bytes=done,total_bytes=total))
            self.cancellation.check()
            self._state(phase='verifying')
            stage = self.stage(path, release, self.install_dir, kind, job_id, trust=self.trust,cancel=self.cancellation,
                               staging=lambda:self._state(phase='staging'))
            try:
                manifest = validate_manifest(read_json((stage/'payload'/MANIFEST).read_bytes()))
                validate_profile(self.install_dir, self.profile_dir, manifest['files'])
            except (OSError, ValueError, UpdateError):
                discard_stage(stage, self.trust)
                raise
            with self.lock:
                if self.cancellation.event.is_set():
                    discard_stage(stage, self.trust)
                    self.cancellation.check()
                self.staged = stage
                self.archive = path
                self._state(phase='ready')
        except (Exception,) as error:
            import errno
            reason = getattr(error,'reason','permission_denied' if isinstance(error,PermissionError) else
                'disk_full' if isinstance(error,OSError) and error.errno==errno.ENOSPC else 'invalid_package')
            self._state(phase='cancelled' if self.cancellation.event.is_set() else 'failed',reason=reason)

    def cancel(self, job_id):
        with self.lock:
            if job_id != self.state.get('job_id'): raise UpdateError('stale_job')
            if self.state['phase'] in ('downloading','verifying','staging'):
                self._state(phase='cancelling')
                self.cancellation.cancel()
            return self.status()

    @contextmanager
    def guard(self, method):
        admitted = method in ADMISSIONS
        if admitted:
            with self.lock:
                if self.blocked: raise UpdateError('update_in_progress')
                self.admissions += 1
        try: yield
        finally:
            if admitted:
                with self.lock: self.admissions -= 1

    def prepare(self, job_id):
        with self.lock:
            if self.blocked or self.state['phase'] != 'ready' or job_id != self.state.get('job_id'): raise UpdateError('stale_job')
            reason = self.environment_reason()
            if reason: raise UpdateError(reason)
            manifest = validate_manifest(read_json((self.staged/'payload'/MANIFEST).read_bytes()))
            validate_profile(self.install_dir, self.profile_dir, manifest['files'])
            state = self.activity()
            if state.get('game_connected'): raise UpdateError('game_connected')
            if state.get('task_running') or self.admissions: raise UpdateError('task_running')
            release = self.offer['release']
            if self.state['kind'] == 'patch' and not self._base_matches(release['latest']):
                discard_stage(self.staged,self.trust)
                self.staged = None
                self._state(phase='failed',reason='patch_base_changed')
                raise UpdateError('patch_base_changed')
            self.blocked = True
            self._state(phase='applying')
            plan = {'job_id':job_id, 'transaction_id':job_id, 'install_dir':str(self.install_dir),
                    'stage_dir':str(self.staged), 'old_version':self.current_version,
                    'new_version':release['latest']['version'], 'mode':self.state['kind'],
                    'package_sha256':release['latest']['packages'][self.state['kind']]['sha256']}
            archive, package = self.archive, release['latest']['packages'][self.state['kind']]
        try:
            if archive is not None: retire_archive(archive, package)
        except (OSError, ValueError, UpdateError) as error:
            logging.getLogger(__name__).warning('Update download cache retained: %s',
                                               getattr(error, 'reason', type(error).__name__))
        return plan

    def release_gate(self):
        with self.lock:
            self.blocked = False
            if self.state['phase'] == 'applying':
                self.staged = None
                self._state(phase='failed',reason='shutdown_failed')

    def close(self):
        with self.lock:
            self.closed = True
            cancellation, check_cancel = self.cancellation, self.check_cancel
        cancellation.cancel()
        check_cancel.cancel()
        self.executor.shutdown(wait=True, cancel_futures=True)
        with self.lock:
            unused = self.staged if self.state['phase'] != 'applying' else None
        if unused is not None and unused.exists():
            try:
                discard_stage(unused, self.trust)
            except (OSError, ValueError, UpdateError) as error:
                logging.getLogger(__name__).warning('Unused update stage retained: %s',
                                                   getattr(error, 'reason', type(error).__name__))
