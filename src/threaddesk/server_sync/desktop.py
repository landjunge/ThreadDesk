"""Explicit local project bindings; remote metadata never grants host file access."""
from contextlib import contextmanager, ExitStack
import hashlib
import logging
import json
import os
import secrets
import stat
import threading
from pathlib import Path
from urllib.parse import urlsplit

from threaddesk.core.errors import InvalidState, ManagementError, NotFound
from threaddesk.server_sync.store import SyncError, _id
from threaddesk.server_sync.pause import admission, paused, control, profile_id, overview as pause_overview
from threaddesk.server_sync.identity import (recover_binding_device_id, recover_binding_bases,
    recover_binding_transfers, validate_retired_transfers)

_LOG = logging.getLogger(__name__)
_BOOK_LOCK = threading.RLock()
_BOOK_MUTATIONS = threading.local()
_RUN_LOCKS = {}


def _has_token(config):
    token = config.get('token')
    return isinstance(token, str) and bool(token.strip())


def _write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if any(p.is_symlink() for p in (path, path.parent)):
        raise InvalidState('Unsafe sync configuration')
    path.parent.chmod(0o700)
    temporary = path.parent / ('.pending-' + secrets.token_hex(16))
    try:
        fd = os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, 'w', encoding='utf-8') as out:
            json.dump(value, out, ensure_ascii=False)
            out.flush()
            os.fsync(out.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _read(path):
    if not path.exists():
        return None
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_mode & 0o077:
        raise InvalidState('Sync configuration must be a private regular file')
    return json.loads(path.read_text(encoding='utf-8'))


def check_origin(value):
    try:
        parsed = urlsplit(value)
        parsed.port
    except ValueError as exc:
        raise InvalidState('Invalid server origin') from exc
    developer = os.environ.get('THREADDESK_SYNC_ALLOW_HTTP') == '1'
    if (not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment
            or parsed.path not in {'', '/'} or parsed.scheme != 'https' and not (
                developer and parsed.scheme == 'http' and parsed.hostname in {'localhost', '127.0.0.1', '::1'})):
        raise InvalidState('An HTTPS server origin is required')
    return value.rstrip('/')


def _http_client(**kwargs):
    import httpx
    return httpx.Client(**kwargs)


class BindingBook:
    def __init__(self, core):
        self.core = core
        self.workspace = Path(core.store.workspace_path).resolve()
        self.root = self.workspace / 'server-sync-private'
        if self.root.is_symlink():
            raise InvalidState('Unsafe sync directory')

    @contextmanager
    def _mutation(self, thread_id):
        """Serialize one private binding's read/modify/write across processes."""
        from threaddesk.storage.json_store import _lock_exclusive, _unlock

        identity = _id(thread_id)
        no_follow = getattr(os, 'O_NOFOLLOW', None)
        if not no_follow:
            raise InvalidState('Safe sync configuration locking is unavailable on this platform')
        key = (os.getpid(), threading.get_ident(), str(self.root.resolve()), identity)
        with _BOOK_LOCK:
            held = getattr(_BOOK_MUTATIONS, 'held', None)
            if held is None:
                held = _BOOK_MUTATIONS.held = set()
            if key in held:
                yield
                return
            if self.root.is_symlink():
                raise InvalidState('Unsafe sync configuration')
            self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
            self.root.chmod(0o700)
            descriptor = os.open(self.root / ('.' + identity + '.config.lock'),
                                 os.O_RDWR | os.O_CREAT | no_follow
                                 | getattr(os, 'O_NONBLOCK', 0), 0o600)
            with os.fdopen(descriptor, 'r+b') as lock:
                info = os.fstat(lock.fileno())
                if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                        or os.name != 'nt' and info.st_mode & 0o077):
                    raise InvalidState('Unsafe sync configuration lock')
                _lock_exclusive(lock)
                held.add(key)
                try:
                    yield
                finally:
                    held.remove(key)
                    _unlock(lock)

    @contextmanager
    def sync_lease(self, thread_id, *, blocking=True):
        """Serialize binding configuration and staged access with sync passes."""
        from threaddesk.storage.json_store import _lock_exclusive, _unlock

        identity = _id(thread_id)
        if self.root.is_symlink():
            raise InvalidState("Unsafe sync directory")
        if paused(self.root):
            raise ManagementError("sync_busy", "Synchronization is paused")
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        no_follow = getattr(os, "O_NOFOLLOW", None)
        if no_follow is None:
            # Existing Windows sync uses its current in-process guard. The owner
            # reauthentication operation requires cross-process locking.
            yield
            return
        flags = os.O_RDWR | os.O_CREAT | no_follow | getattr(os, "O_NONBLOCK", 0)
        directory = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY | no_follow)
        try:
            descriptor = os.open("." + identity + ".sync.lock", flags, 0o600, dir_fd=directory)
        finally:
            os.close(directory)
        with os.fdopen(descriptor, "r+b") as lock:
            info = os.fstat(lock.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_mode & 0o077:
                raise InvalidState("Unsafe synchronization lock")
            if blocking:
                _lock_exclusive(lock)
            else:
                import fcntl
                try:
                    fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    raise ManagementError(
                        'sync_busy', 'A synchronization pass is active; retry Configure when it finishes'
                    ) from None
            try:
                with admission(self.root):
                    yield
            finally:
                _unlock(lock)

    def load(self, thread_id):
        with _BOOK_LOCK:
            config = _read(self.root / (_id(thread_id) + '.json'))
            # A renamed or misplaced binding must never route another thread.
            if config is not None and (not isinstance(config, dict)
                                       or config.get('thread_id') != thread_id):
                raise InvalidState('Sync binding does not belong to this thread')
            return config

    def view(self, thread_id):
        from threaddesk.server_sync.lifecycle import conflict_view
        thread = self.core.store.get_thread(thread_id, include_trashed=True)
        trashed = self.core.store.object_in_trash('thread', thread_id)
        lifecycle = self.core.store.get_object_lifecycle('thread', thread_id)
        common = {'thread_revision':thread.revision, 'trashed':trashed,
                  'lifecycle':lifecycle, 'local_metadata_conflicts':conflict_view(self.core, thread_id)}
        try:
            config = self.load(thread_id)
            if config is not None and not isinstance(config, dict):
                raise ValueError("Invalid binding")
        except (OSError, ValueError, ManagementError, InvalidState):
            return {**common, 'configured': False, 'owner_references': [], 'owner_references_text': '',
                    'status': {'state': 'blocked', 'error': 'sync_binding_unreadable'}}
        if not config:
            references = list(thread.context.files)
            return {**common, 'configured': False, 'status': {'state': 'blocked' if trashed else 'unconfigured'},
                    'owner_references':references,'owner_references_text':'\n'.join(references)}
        public = {k:v for k,v in config.items() if k != 'token' and not k.startswith('_')}
        public['owner_references_text'] = '\n'.join(config.get('owner_references',[]))
        public['approved_roots_text'] = '\n'.join(config.get('approved_roots',[]))
        public['configured'] = True
        # Credentials can change without a new sync pass, especially in manual mode.
        public['token_configured'] = _has_token(config)
        if not public['token_configured']:
            public['status'] = {'state': 'disconnected', 'error': 'sync_credentials_missing'}
        else:
            status = _read(self.root / (thread_id + '.status.json'))
            if (not status or status.get('config_id') != config['config_id']
                    or status.get('error') == 'sync_credentials_missing'):
                status = {'state': 'pending'}
            if not trashed and status.get('metadata_state') == 'synced':
                revision = status.get('local_revision')
                comparison = 'unknown'
                if type(revision) is int and revision > 0:
                    comparison = 'same' if thread.revision == revision else 'changed'
                elif 'local_revision' not in status:
                    # Legacy receipts have no revision. A later local edit is a
                    # warning only. Never infer agreement from timestamps.
                    from datetime import datetime
                    try:
                        edited = datetime.fromisoformat(thread.updated_at)
                        saved = (self.root / (thread_id + '.status.json')).stat().st_mtime
                        if edited.tzinfo and edited.timestamp() > saved:
                            comparison = 'changed'
                    except (OSError, ValueError, TypeError, OverflowError):
                        pass
                public['metadata_comparison'] = comparison
                if comparison != 'same':
                    status = {**status, 'metadata_state': 'pending' if comparison == 'changed' else 'unknown'}
                    if status.get('state') in ('ready', 'metadata_only'):
                        status['state'] = 'pending'
            public['status'] = status
        if trashed:
            public['status'] = {**public['status'], 'state':'blocked'}
        return {**public, **common}

    def save(self, thread_id, **fields):
        with self.sync_lease(thread_id, blocking=False):
            return self._save_under_lease(thread_id, **fields)

    def _save_under_lease(self, thread_id, *, url, project_id, root, token, approved_roots=(), owner_references=None, automatic=True, offline_enabled=False):
        _id(thread_id)
        self.core.store.get_thread(thread_id)
        origin = check_origin(url)
        selected = Path(root).expanduser()
        if selected.is_symlink() or not selected.is_dir():
            raise InvalidState('Choose an existing project directory')
        selected = selected.resolve()
        if self.workspace.is_relative_to(selected) or selected.is_relative_to(self.workspace):
            raise InvalidState('Choose project files separately from the ThreadDesk workspace')
        approved = []
        for value in approved_roots:
            path = Path(value).expanduser()
            if path.is_symlink() or not path.is_dir():
                raise InvalidState('Approved dependency roots must be real directories')
            path = path.resolve()
            if (path == Path(path.anchor) or Path.home().resolve().is_relative_to(path)
                    or self.workspace.is_relative_to(path) or path.is_relative_to(self.workspace)):
                raise InvalidState('Do not grant the home, filesystem or ThreadDesk workspace as a dependency root')
            approved.append(str(path))
        with self._mutation(thread_id),ExitStack() as migration:
            old = self.load(thread_id) or {}
            if old.get('_reauth_rollback') and not old.get('_reauth_started'):
                raise InvalidState('Finish or roll back the staged access before configuring this binding')
            if old and old.get('root')!=str(selected):
                run_lock=_RUN_LOCKS.setdefault((str(self.workspace),thread_id),threading.Lock())
                if not run_lock.acquire(blocking=False):
                    raise InvalidState('A synchronization pass is active; retry the project-directory change after it finishes')
                migration.callback(run_lock.release)
            if owner_references is None:
                # Never rebuild a configured binding's authority from replicated data.
                owner_references = old.get('owner_references',[]) if old else list(self.core.get(thread_id).context.files)
            if (not isinstance(owner_references,list) or len(owner_references)>128
                    or any(not isinstance(ref,str) or len(ref)>4096 for ref in owner_references)):
                raise InvalidState('Invalid owner file grants')
            if not token:
                if old.get('url') != origin:
                    raise InvalidState('Provide an access token for this server')
                token = old.get('token')
            if not isinstance(token, str) or not 20 <= len(token) <= 256 or any(c.isspace() for c in token):
                raise InvalidState('Invalid access token')
            if project_id:
                _id(project_id)
            if not project_id and old.get('url') == origin and old.get('token') == token:
                binding_id = hashlib.sha256((str(self.workspace)+'\0'+thread_id).encode()).hexdigest()
                auto_pid = hashlib.sha256(binding_id.encode()).hexdigest()[:24]
                if old.get('project_id') == auto_pid:
                    # Replaying the original automatic configure form is the
                    # same binding, even after its server ID was filled in.
                    project_id = auto_pid
            same_binding = (old.get('url') == origin and old.get('project_id') == project_id
                            and old.get('token') == token)
            device_id = recover_binding_device_id(self.root, thread_id, old if same_binding else {})
            initial_bases = old.get('initial_bases', []) if same_binding else []
            retired_transfers=validate_retired_transfers(old.get('retired_transfers',[])) if same_binding else []
            if same_binding and old.get('root') != str(selected):
                initial_bases = recover_binding_bases(self.root, thread_id, old) or initial_bases
                retired_transfers=validate_retired_transfers(retired_transfers+recover_binding_transfers(self.root,thread_id,old))
            config = {'config_id':secrets.token_hex(16), 'thread_id':thread_id,
                      'url':origin, 'project_id':project_id, 'root':str(selected),
                      'token':token, 'approved_roots':approved, 'automatic':bool(automatic),
                      'owner_references':list(dict.fromkeys(owner_references)),
                      'device_id':device_id, 'initial_bases':initial_bases,
                      'retired_transfers':retired_transfers,
                      'offline_enabled':bool(offline_enabled), 'offline_pending':True}
            if same_binding and old.get('_checkpoint'):
                if old.get('root') != str(selected):
                    raise InvalidState('An existing reauthenticated checkpoint requires its saved root')
                config.update(_checkpoint=old['_checkpoint'], _reauth_rollback=old['_reauth_rollback'],
                              _reauth_started=old['_reauth_started'])
            _write(self.root / (thread_id+'.json'), config)
            return config

    def update(self, thread_id, fields, *, config_id=None):
        with self._mutation(thread_id):
            config = self.load(thread_id)
            if not config or config_id and config['config_id'] != config_id:
                return
            config.update(fields)
            if {'offline_enabled','offline_pending','automatic','owner_references'} & fields.keys() and config_id is None:
                config['config_id'] = secrets.token_hex(16)
            _write(self.root / (thread_id+'.json'), config)

    def record(self, thread_id, config_id, status):
        with _BOOK_LOCK:
            config = self.load(thread_id)
            if config and config['config_id'] == config_id:
                _write(self.root / (thread_id+'.status.json'), {**status, 'config_id':config_id})

    def configured_threads(self):
        if not self.root.exists():
            return []
        return [p.stem for p in self.root.glob('*.json') if '.status.' not in p.name and not p.name.startswith('.')]


def record_owner_reference(core, thread_id, path, *, allowed=True):
    """Only explicit protected local file actions may amend source authority."""
    book = BindingBook(core)
    with book._mutation(thread_id):
        config = book.load(thread_id)
        if not config:
            return
        references = list(config.get('owner_references',[]))
        reference = path.strip()
        if allowed and reference not in references:
            references.append(reference)
        if not allowed:
            references = [value for value in references if value != reference]
        book.update(thread_id,{'owner_references':references})


def single_binding():
    """Both launch inputs absent means normal mode. Neither alone is authority.

    The owner provisions a private .once-<32 hex> JSON receipt independently:
    scope = [absolute workspace, thread, project, HTTPS origin, config_id],
    config_sha256 = SHA-256 of the approved canonical binding JSON.
    """
    raw = os.getenv('THREADDESK_SYNC_ONLY')
    ticket = os.getenv('THREADDESK_SYNC_ONCE')
    if raw is None and ticket is None:
        return None
    if not raw or not ticket or len(ticket) != 32 or ticket.strip('0123456789abcdef'):
        raise InvalidState('Incomplete single binding launch')
    try:
        scope = json.loads(raw)
    except ValueError:
        raise InvalidState('Invalid single binding') from None
    if not isinstance(scope, list) or len(scope) != 5 or not all(
            isinstance(v, str) and v.strip() for v in scope):
        raise InvalidState('Invalid single binding')
    root, tid, project, origin, _ = scope
    from threaddesk.storage.portable_backup import base_root, selected_profile
    workspace, _ = selected_profile(base_root())
    directory = workspace.resolve() / 'server-sync-private'
    if (str(directory.parent) != root or directory.is_symlink() or
            not origin.startswith('https://') or check_origin(origin) != origin):
        raise InvalidState('Unexpected workspace or origin')
    _id(project)
    permit = directory / ('.once-' + ticket)
    used = permit.with_suffix('.used')
    approval = _read(permit)
    if not isinstance(approval, dict) or approval.get('scope') != scope or used.exists():
        raise InvalidState('Single binding not approved')
    config = _read(directory / (_id(tid) + '.json'))
    if not config or approval.get('config_sha256') != _binding_digest(config):
        raise InvalidState('Single binding changed')
    return scope, permit, used, approval


def _binding_digest(config):
    return hashlib.sha256(json.dumps(config, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def background_failure(exc, replica):
    import httpx
    if isinstance(exc, SyncError) and exc.code in ('metadata_too_large', 'metadata_notes_too_large', 'sync_too_large'):
        return dict(state='metadata_blocked', error=exc.code, http_status=413)
    if isinstance(exc, httpx.HTTPStatusError):
        if exc.response.status_code == 413:
            return dict(state='metadata_blocked', error='sync_too_large', http_status=413)
        return None
    if replica is not None and replica.has_pending():
        return dict(state='metadata_blocked', error='metadata_unconfirmed')


class DesktopSyncManager:
    def __init__(self, service_factory):
        self.service_factory = service_factory
        self._only = single_binding()
        self._confirmed = None
        self.stop_event = threading.Event()
        self.worker = None

    def view(self, core, thread_id):
        book = BindingBook(core)
        view = book.view(thread_id)
        worker = self.worker
        if self._only is not None:
            scope = self._only[0]
            view['worker_missing'] = False
            if thread_id != scope[1] or str(book.workspace) != scope[0]:
                phase = 'excluded'
            elif worker and worker.is_alive():
                phase = 'running'
            elif (self._confirmed and self._matches(book, thread_id, view, scope)
                  and view['status'] == self._confirmed and not view['trashed']):
                phase = 'success'
            else:
                phase = 'stopped'
            view['once_state'] = phase
            return view
        view['profile_sync'] = pause_overview(book.workspace)
        view['worker_missing'] = bool(
            view.get('automatic') and not view['trashed']
            and (self.stop_event.is_set() or worker is None or not worker.is_alive())
        )
        return view

    def start(self):
        with _BOOK_LOCK:
            if self.worker and (self._only is not None or self.worker.is_alive()):
                return
            self.stop_event.clear()
            self.worker = threading.Thread(target=self._loop, name='threaddesk-project-sync', daemon=True)
            self.worker.start()

    def stop(self):
        self.stop_event.set()
        if self.worker:
            self.worker.join(timeout=2)
            if self.worker.is_alive():
                _LOG.warning("sync_shutdown_pending")

    @staticmethod
    def _matches(book, tid, config, scope):
        return bool(config and config.get('thread_id') == tid
                    and [str(book.workspace), tid, config.get('project_id'),
                         config.get('url'), config.get('config_id')] == scope
                    and config.get('automatic') is True and config.get('offline_enabled') is False)

    def _single_pass(self, core):
        scope = self._only[0]
        tid = scope[1]
        book = BindingBook(core)
        if str(book.workspace) != scope[0]:
            raise InvalidState('Unexpected workspace')
        if (self.stop_event.is_set() or getattr(os, 'O_NOFOLLOW', None) is None
                or not self._matches(book, tid, book.load(_id(tid)), scope)
                or core.store.object_in_trash('thread', tid)):
            raise InvalidState('Single binding unavailable')
        with book.sync_lease(tid, blocking=False):
            if self.stop_event.is_set():
                return
            result = self._run_once(core, tid, scope=scope)
            if (result.get('state') == 'metadata_only' and result.get('metadata_state') == 'synced'
                    and result.get('metadata_conflict_count') == 0 and not result.get('local_issues')
                    and not result.get('issues') and not result.get('missing_files')):
                if result.get('metadata_confirmed_at'):
                    self._confirmed = {**result, 'config_id': scope[4]}

    def _loop(self):
        from threaddesk.storage.maintenance import participant
        while not self.stop_event.is_set():
            with participant():
                if self.stop_event.is_set() or self._cycle():
                    return
            self.stop_event.wait(5)

    def _cycle(self):
        # Include service creation, binding reads and cleanup, never idle sleep.
        core = None
        try:
            core = self.service_factory()
            if paused(BindingBook(core).root):
                return self._only is not None
            if self._only is not None:
                self._single_pass(core)
                return True
            book = BindingBook(core)
            for tid in book.configured_threads():
                if self.stop_event.is_set():
                    break
                try:
                    config = book.load(tid)
                    if config and config.get('automatic'):
                        if core.store.object_in_trash('thread', tid):
                            self.reconcile_lifecycle(core, tid)
                        else:
                            self.run_once(core, tid)
                except Exception as exc:
                    # Keep a broken binding out of the other projects' paths.
                    # Do not log configuration values or exception text.
                    tag = hashlib.sha256(tid.encode()).hexdigest()[:12]
                    _LOG.warning("sync_binding_failed %s %s", tag, type(exc).__name__)
                    continue
        except Exception:
            if self._only is not None:
                _LOG.warning('single_binding_stopped')
                return True
            # Each bound run records its bounded error; workspace selection
            # errors retry on the next loop without starting any other task.
            pass
        finally:
            if core and hasattr(core.store, 'connection'):
                core.store.connection.close()
        return False

    def run_once(self, core, thread_id):
        if self._only is not None:
            raise InvalidState('Single binding worker owns this pass')
        book = BindingBook(core)
        with book.sync_lease(thread_id):
            # A scheduled pass may have waited while the owner paused sync.
            if threading.current_thread() is self.worker and (
                self.stop_event.is_set() or (book.load(thread_id) or {}).get('automatic') is not True
            ):
                return {'state': 'paused'}
            return self._run_once(core, thread_id)

    def _run_once(self, core, thread_id, *, scope=None):
        core.store.get_thread(thread_id)
        import httpx
        from threaddesk.server_sync.client import SyncClient
        from threaddesk.server_sync.metadata import MetadataReplica
        book = BindingBook(core)
        config = book.load(thread_id)
        if not config:
            raise InvalidState('Configure this project first')
        with _BOOK_LOCK:
            lock = _RUN_LOCKS.setdefault((str(book.workspace),thread_id), threading.Lock())
        if not lock.acquire(blocking=False):
            return {'state':'syncing'}
        background = threading.current_thread() is self.worker
        replica = client = None
        try:
            # A directory/configuration may have changed after the optimistic
            # first read but before this pass acquired its per-binding lock.
            current_config=book.load(thread_id)
            if not current_config:
                return {'state':'unconfigured'}
            config=current_config
            if self._only is not None and (self.stop_event.is_set() or
                    not self._matches(book, thread_id, config, scope)):
                _LOG.warning('single_binding_stopped')
                return {'state': 'blocked'}
            if self._only is not None:
                _, permit, used, approval = self._only
                if (_read(permit) != approval or _binding_digest(config) != approval['config_sha256']
                        or core.store.object_in_trash('thread', thread_id)):
                    return {'state': 'blocked'}
                # Exclusive across processes. Never re-arm after an uncertain result.
                try:
                    os.close(os.open(used, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
                except OSError:
                    return {'state': 'blocked'}
            if not _has_token(config):
                status = {'state': 'disconnected', 'error': 'sync_credentials_missing'}
                book.record(thread_id, config['config_id'], status)
                return status
            if not config.get('device_id'):
                config['device_id'] = recover_binding_device_id(book.root, thread_id, config)
                book.update(thread_id, {'device_id':config['device_id']}, config_id=config['config_id'])
            book.record(thread_id,config['config_id'],{'state':'syncing'})
            # Owner grants are separate from the mutable replicated context.
            references = list(config.get('owner_references',[]))
            requirements = [ref for ref in core.get(thread_id).context.files if ref not in references]
            bootstrap = config.get('bootstrap_document')
            from threaddesk.server_sync.lifecycle_sync import replica_state
            anchored = config.get('_checkpoint', {})
            anchored_state = replica_state(book, thread_id, config) if anchored else None
            from threaddesk.server_sync.reauth import claim_sync
            claim_sync(book, thread_id, config)
            with _http_client(base_url=config['url'], headers={'Authorization':'Bearer '+config['token']},
                              timeout=httpx.Timeout(10, read=90), follow_redirects=False, trust_env=False) as http:
                pid = config['project_id']
                if not pid:
                    if background:
                        from threaddesk.server_sync.metadata import export_document
                        with core.store.transaction():
                            export_document(core, thread_id)
                    binding_id = hashlib.sha256((str(book.workspace)+'\0'+thread_id).encode()).hexdigest()
                    response = http.post('/api/projects/bind', json={'binding_id':binding_id,'title':core.get(thread_id).title})
                    response.raise_for_status()
                    bound = response.json()
                    pid = bound['id']
                    bootstrap = bound.get('bootstrap_document')
                    _id(pid)
                    book.update(thread_id, {'project_id':pid,'bootstrap_document':bootstrap}, config_id=config['config_id'])
                identity, state = anchored_state or replica_state(book, thread_id, {**config, 'project_id':pid})
                file_state = state / 'files' / hashlib.sha256(str(Path(config['root']).resolve()).encode()).hexdigest()
                replica = MetadataReplica(core, thread_id, state/'metadata', remote_identity=identity,
                                          existing_identity=anchored.get('metadata_id'), background=background)
                if bootstrap is not None:
                    replica.seed_base(bootstrap)
                client = SyncClient(config['url'],config['token'],pid,Path(config['root']),state_dir=file_state,
                                    transport=http,allow_insecure_loopback=os.environ.get('THREADDESK_SYNC_ALLOW_HTTP')=='1',
                                    metadata_replica=replica,local_references=references,approved_roots=config['approved_roots'],
                                    required_references=requirements,device_id=config['device_id'],
                                    initial_bases=config.get('initial_bases',[]),
                                    existing_identity=anchored.get('files_id'))
                def prepare_files():
                    if config['offline_pending']:
                        response = http.put('/api/projects/'+pid+'/offline', json={'enabled':config['offline_enabled']})
                        response.raise_for_status()
                        book.update(thread_id, {'offline_pending':False}, config_id=config['config_id'])
                    if config.get('retired_transfers'):
                        client.close_retired_transfers(config['retired_transfers'])
                        book.update(thread_id,{'retired_transfers':[]},config_id=config['config_id'])
                if background:
                    result = client.sync_once(after_metadata=prepare_files)
                else:
                    prepare_files()
                    result = client.sync_once()
                book.update(thread_id, {'bootstrap_document':None,'initial_bases':[]}, config_id=config['config_id'])
                book.update(thread_id, {'offline_enabled':result['offline_enabled']}, config_id=config['config_id'])
                book.record(thread_id,config['config_id'],result)
                return result
        except Exception as exc:
            if background:
                status = background_failure(exc, replica)
                if status:
                    book.record(thread_id, config['config_id'], status)
                    return status
            status = {'state':'disconnected','error':exc.code} if isinstance(exc, ManagementError) else {'state':'disconnected','error':type(exc).__name__}
            if isinstance(exc, httpx.HTTPStatusError):
                status['http_status'] = exc.response.status_code
                try:
                    value = exc.response.json()
                    detail = value.get('detail') or value.get('error')
                except (ValueError,AttributeError):
                    detail = None
            else:
                detail = str(exc) if isinstance(exc,(InvalidState,SyncError,ValueError,RuntimeError)) else None
            if isinstance(detail,str):
                token = config.get('token')
                status['detail'] = (detail.replace(token, '[redacted]') if token else detail)[:500]
            book.record(thread_id,config['config_id'],status)
            return status
        finally:
            if client:
                client.close()
            if replica and hasattr(replica,'close'):
                replica.close()
            lock.release()

    def reconcile_lifecycle(self, core, thread_id):
        if self._only is not None:
            raise InvalidState('Lifecycle sync disabled for single binding')
        from threaddesk.server_sync.lifecycle_sync import synchronize_lifecycle
        return synchronize_lifecycle(core, thread_id, background=threading.current_thread() is self.worker)


def install_routes(app, service_factory, render):
    # Bindings are also read by the owner CLI and stdio without the HTTP extras.
    from fastapi import HTTPException, Request
    from starlette.concurrency import run_in_threadpool

    manager = DesktopSyncManager(service_factory)
    app.state.server_sync_manager = manager

    @contextmanager
    def worker_service():
        # SQLite connections are created, used and closed on this SAME worker.
        # The async request handler must never construct a core on the event loop
        # and then hand that thread-bound connection to the pool.
        core = service_factory()
        try:
            yield core
        finally:
            connection = getattr(core.store, 'connection', None)
            if connection is not None:
                connection.close()

    @app.get('/threads/{thread_id}/server-sync')
    def sync_page(thread_id: str, request: Request):
        with worker_service() as core:
            core.store.get_thread(thread_id, include_trashed=True)
            return render(request, {'sync_binding':manager.view(core, thread_id),
                                    'lifecycle_operation_id':secrets.token_hex(16)})

    @app.get('/api/desktop/replica-overview')
    def replica_overview(probe: bool = False):
        from threaddesk.server_sync.overview import overview
        if manager._only is not None:
            raise HTTPException(409, 'Single binding only')
        with worker_service() as core:
            return overview(core, probe=probe)

    @app.get('/api/threads/{thread_id}/server-sync')
    def sync_status(thread_id: str):
        with worker_service() as core:
            core.store.get_thread(thread_id, include_trashed=True)
            return manager.view(core, thread_id)

    def perform_action(thread_id, request, form):
        if manager._only is not None:
            raise HTTPException(409, 'Manual actions disabled for single binding')
        with worker_service() as core:
            action = form.get('action')
            if action in ('pause_profile','resume_profile'):
                core.store.get_thread(thread_id, include_trashed=True)
                workspace = BindingBook(core).workspace
                if os.name != 'posix' or form.get('profile') != profile_id(workspace):
                    raise HTTPException(409, 'Profile changed')
                try:
                    control(workspace, 'pause' if action == 'pause_profile' else 'resume',
                            expected=form.get('pause_id'), seconds=0)
                except (OSError, ValueError, TypeError, KeyError):
                    raise HTTPException(409, 'Check profile sync status') from None
                return render(request, {'sync_binding':manager.view(core, thread_id),
                                        'lifecycle_operation_id':secrets.token_hex(16)})
            core.store.get_thread(thread_id, include_trashed=action in {'resolve_local', 'lifecycle_sync'})
            book = BindingBook(core)
            if action in ('review_remote', 'resolve_remote'):
                from .remote_conflicts import review
                try:
                    remote, code = review(book, thread_id, form)
                except ManagementError as exc:
                    if exc.code != 'sync_busy':
                        raise
                    remote, code = {'message': 'sync.remote.busy'}, 409
                if form.get('native') == '1':
                    # The desktop needs the checked choices, never the private binding.
                    from fastapi.responses import JSONResponse
                    from threaddesk.core.i18n import translate
                    payload = {'remote_review': remote, 'thread_id': thread_id,
                               'config_id': form.get('config_id')}
                    if code != 200:
                        payload['error'] = translate(remote['message'], 'de')
                    return JSONResponse(payload, status_code=code, headers={'Cache-Control': 'no-store'})
                response = render(request, {'sync_binding': manager.view(core, thread_id),
                                            'remote_review': remote,
                                            'lifecycle_operation_id': secrets.token_hex(16)})
                response.status_code = code
                response.headers['Cache-Control'] = 'no-store'
                return response
            if action == 'configure':
                try:
                    book.save(thread_id,url=str(form.get('url','')),project_id=str(form.get('project_id','')).strip(),
                              root=str(form.get('root','')),token=str(form.get('token','')),
                              approved_roots=[s.strip() for s in str(form.get('approved_roots','')).splitlines() if s.strip()],
                              owner_references=[s.strip() for s in str(form.get('owner_references','')).splitlines() if s.strip()],
                              automatic=form.get('automatic')=='on',offline_enabled=form.get('offline')=='on')
                except ManagementError as exc:
                    if exc.code != 'sync_busy':
                        raise
                    raise HTTPException(409, str(exc)) from None
                manager.run_once(core,thread_id)
            elif action == 'sync':
                manager.run_once(core,thread_id)
            elif action == 'offline':
                if not book.load(thread_id):
                    raise HTTPException(409,'Configure project first')
                with book.sync_lease(thread_id, blocking=False):
                    book.update(thread_id, {'offline_enabled':form.get('offline')=='on','offline_pending':True})
                manager.run_once(core,thread_id)
            elif action == 'resolve_local':
                from threaddesk.server_sync.metadata import resolve_conflict
                try:
                    expected = json.loads(str(form.get('expected_current','')))
                    chosen = json.loads(str(form.get('chosen_value','')))
                except ValueError as exc:
                    raise HTTPException(400,'Invalid conflict value') from exc
                resolve_conflict(core,thread_id,str(form.get('conflict_id','')),expected,chosen,str(form.get('operation_id','')))
            elif action == 'lifecycle_sync':
                from threaddesk.services.commands import CommandApplication
                try:
                    expected = int(form.get('expected_revision', ''))
                except ValueError as exc:
                    raise HTTPException(400, 'Invalid revision') from exc
                application = CommandApplication(core, transport='http')
                application.call({'version':1, 'workspace_id':application.workspace_id,
                    'command':'server_sync.lifecycle_sync', 'arguments':{'thread_id':thread_id},
                    'expected_revision':expected, 'operation_id':str(form.get('operation_id',''))})
            else:
                raise HTTPException(400,'Unsupported sync action')
            return render(request, {'sync_binding':manager.view(core, thread_id), 'lifecycle_operation_id':secrets.token_hex(16)})

    @app.post('/threads/{thread_id}/server-sync')
    async def sync_action(thread_id: str, request: Request):
        form = await request.form()
        # Inventory hashing, SQLite and remote HTTP all belong to the worker;
        # unrelated desktop requests must keep their event loop available.
        try:
            return await run_in_threadpool(perform_action, thread_id, request, dict(form))
        except ManagementError as exc:
            if exc.code != 'sync_busy':
                raise
            raise HTTPException(409, str(exc)) from None
