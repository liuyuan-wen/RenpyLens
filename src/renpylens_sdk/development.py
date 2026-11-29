"""Attach authoring tools to the running application; never starts another host."""
import json
from pathlib import Path
import queue
import socket
import sys
import threading
import time

from .contracts import PROTOCOL, ServiceError
from .developer import check_plugin
from .paths import profile_directory
from .rpc import RpcPeer, receive, send


class DevelopmentClient:
    def __init__(self, directory=None, *, on_event=None):
        path=profile_directory(directory)/'plugin-development.json'
        if not path.is_file():raise ValueError('No running RenpyLens in this profile. Start the application or use --config-dir.')
        descriptor=json.loads(path.read_text('utf-8'))
        if descriptor['protocol']!=PROTOCOL:raise ValueError('Development protocol differs; use the SDK shipped with this application')
        connection=socket.create_connection(('127.0.0.1',descriptor['port']),timeout=5)
        send(connection,{'protocol':PROTOCOL,'token':descriptor['token']})
        self.host=receive(connection)
        connection.settimeout(None)
        self.peer=RpcPeer(connection,lambda *_:None,on_event=on_event)
        self.plugin_id=None
    def call(self, method, params=None):return self.peer.call(method,params or {},timeout=45)
    def mount(self, directory, *, replace=False):
        result=self.call('mount',{'directory':str(Path(directory).resolve()),'replace':replace})
        self.plugin_id=result['plugin_id']
        return result
    def reload(self):return self.call('reload',{'plugin_id':self.plugin_id})
    def close(self):
        try:
            if self.plugin_id and not self.peer.closed.is_set():self.call('unmount',{'plugin_id':self.plugin_id})
        finally:self.peer.close()
    def __enter__(self):return self
    def __exit__(self,*_):self.close()


def fingerprint(root):
    ignored={'vendor','data','node_modules','__pycache__','.git','.venv','venv','.pytest_cache','frontend','.cache'}
    return tuple(sorted((str(path.relative_to(root)),path.stat().st_mtime_ns,path.stat().st_size)
        for path in root.rglob('*') if path.is_file() and not ignored.intersection(path.relative_to(root).parts)))


def develop(root, *, config_dir=None, replace=False, watch=False):
    root=Path(root).resolve()
    check_plugin(root)
    stopped=threading.Event()
    def event(name,payload):
        if name=='stopped':stopped.set();return
        if name=='log':
            locations=' '.join(f"{row.get('file','')}:{row.get('line','')}" for row in payload.get('locations',[]))
            print(f"[{payload.get('level','INFO')}] {locations} {payload.get('message',payload['event'])}",flush=True)
            if payload.get('traceback'):print(payload['traceback'],flush=True)
    with DevelopmentClient(config_dir,on_event=event) as client:
        print(json.dumps(client.mount(root,replace=replace),ensure_ascii=False),flush=True)
        print('r + Enter: reload; q + Enter: stop. Ctrl+C also stops development.',flush=True)
        commands=queue.Queue()
        def read():
            for line in sys.stdin:commands.put(line.strip().lower())
            commands.put('q')
        threading.Thread(target=read,name='developer-input',daemon=True).start()
        previous=fingerprint(root)
        changed_at=None
        try:
            while not stopped.is_set() and not client.peer.closed.is_set():
                try:command=commands.get(timeout=.2)
                except queue.Empty:command=''
                if command in ('q','quit','exit'):break
                if watch:
                    current=fingerprint(root)
                    if current!=previous:previous,changed_at=current,time.monotonic()
                reload=command in ('r','reload') or changed_at is not None and time.monotonic()-changed_at>.35
                if reload:
                    changed_at=None
                    try:
                        check_plugin(root)
                        client.reload()
                        print('Reloaded.',flush=True)
                    except (ValueError,OSError,SyntaxError,ServiceError) as error:print(str(error),flush=True)
        except KeyboardInterrupt:pass
        if stopped.is_set():client.plugin_id=None
