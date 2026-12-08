"""Launch a single-model loopback Ollama instance for the AMD startup option."""
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time

import ai_local
import studio


def main():
    ai_local.require_packages({'psutil':'psutil'})
    executable=shutil.which('ollama') or Path.home()/'AppData/Local/Programs/Ollama/ollama.exe'
    if not Path(executable).is_file():
        raise ValueError('Run SETUP_AI_WINDOWS.bat to install Ollama.')
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0))
        port=sock.getsockname()[1]
    os.environ['PLAYTHRU_OLLAMA_PORT']=str(port)
    env={**os.environ,'OLLAMA_HOST':f'127.0.0.1:{port}','OLLAMA_MAX_LOADED_MODELS':'1',
         'OLLAMA_NUM_PARALLEL':'1','OLLAMA_VULKAN':'1','OLLAMA_NO_CLOUD':'1'}
    studio.CACHE.mkdir(parents=True,exist_ok=True)
    with (studio.CACHE/'ollama-amd.log').open('w',encoding='utf-8') as log:
        server=subprocess.Popen([executable,'serve'],stdout=log,stderr=log,env=env,creationflags=studio.CREATE_FLAGS)
        try:
            deadline=time.monotonic()+75
            while server.poll() is None:
                try:
                    ai_local.rpc('tags',timeout=2)
                    break
                except ValueError:
                    if time.monotonic()>deadline:raise
                    time.sleep(.5)
            if server.poll() is not None:raise ValueError('Ollama could not start. See ollama-amd.log in the preview cache.')
            studio.main()
        finally:
            import psutil
            try:
                parent=psutil.Process(server.pid)
                children=parent.children(recursive=True)
                parent.kill()
                for child in children:
                    try:child.kill()
                    except psutil.NoSuchProcess:pass
            except psutil.NoSuchProcess:pass
            server.wait()


if __name__=='__main__':
    try:main()
    except (ValueError,OSError) as exc:
        print(exc,file=sys.stderr)
        sys.exit(1)
