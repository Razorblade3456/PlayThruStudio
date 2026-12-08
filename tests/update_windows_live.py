"""Exercise an extracted update against a disposable older Windows installation."""
import argparse
from contextlib import contextmanager
import ctypes
from ctypes import wintypes as w
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from urllib.request import Request, urlopen
import re

from test_references import refs, reference, screenshot
import ai_local


@contextmanager
def prevent_replace(path):
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    create = kernel.CreateFileW
    create.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, w.LPVOID, w.DWORD, w.DWORD, w.HANDLE]
    create.restype = w.HANDLE
    handle = create(str(path), 0x80000000, 1, None, 3, 0x80, None)
    if handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        yield
    finally:
        kernel.CloseHandle.argtypes = [w.HANDLE]
        kernel.CloseHandle(handle)


def invoke(package, target, env, *flags, answer=None, expected=0):
    result = subprocess.run(['cmd.exe', '/d', '/c', 'UPDATE_WINDOWS.bat', str(target), *flags],
                            cwd=package, env=env, input=answer, text=True, encoding='utf-8', errors='replace',
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=420)
    if result.returncode != expected:
        raise AssertionError(result.stdout)
    return result.stdout


def old_install(folder):
    files = {'studio.py': b'# Older studio source\n',
             'web/index.html': b'<html>Older test install</html>',
             'START_PLAYTHRU.bat': b'@echo off\r\nREM Older launcher\r\n',
             'README.txt': b'Older installation notes\n'}
    for name, contents in files.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(contents)
    return files


def run(package, root):
    target = root / 'Existing studio ! folder'
    old = old_install(target)
    data = root / 'Saved library'
    with refs.database(data) as db:
        refs.change(db, reference(screenshot()))
        refs.change(db, {'action': 'select', 'game': 'valorant'})
    ai_local.configure(data, {'action': 'settings', 'model': 'qwen3-vl:2b-instruct', 'storage': str(data / 'ai')})
    for path in (data / 'cache' / 'analysis', data / 'exports' / 'my clip.mp4',
                 data / 'ai' / 'model.bin', target / 'my-recording.mkv',
                 target / 'local-settings.json'):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'User-managed data sentinel')
    preserved = {p: p.read_bytes() for p in data.rglob('*') if p.is_file()}
    preserved.update({target / p: (target / p).read_bytes() for p in ('my-recording.mkv', 'local-settings.json')})
    env = {**os.environ, 'PLAYTHRU_DATA': str(data), 'PYTHONUTF8': '1'}
    assert 'cancelled' in invoke(package, target, env, answer='n\n')
    assert not (target / '.venv').exists()
    broken = root / 'Damaged package'
    shutil.copytree(package, broken)
    (broken / 'payload' / 'studio.py').write_bytes(b'Corrupt staging file')
    assert 'damaged package file' in invoke(broken, target, env, '-Yes', expected=1)
    assert all((target / name).read_bytes() == content for name, content in old.items())
    print('PASS: cancellation and damaged-package rejection before changes', flush=True)

    output = invoke(package, target, env, '-Yes')
    assert re.search(r'Updated [1-9][0-9]* files', output), output
    backups = list((target / '_update_backups').glob('*/files'))
    assert len(backups) == 1
    for name, content in old.items():
        assert (backups[0] / name).read_bytes() == content
    manifests = json.loads((package / 'MANIFEST.json').read_text())
    assert all((target / i['path']).read_bytes() == (package / 'payload' / i['path']).read_bytes()
               for i in manifests['files'])
    assert all(p.read_bytes() == content for p, content in preserved.items())
    python = target / '.venv' / 'Scripts' / 'python.exe'
    subprocess.run([python, '-B', '-c',
                    "import cv2, faster_whisper, psutil, scenedetect, studio, subtitles; "
                    "studio.tool('ffmpeg'); studio.tool('ffprobe'); subtitles.tesseract_path()"],
                   cwd=target, env=env, check=True, timeout=45)
    print('PASS: installed missing Python libraries, backed up replaced files and preserved app/data bytes', flush=True)

    with subprocess.Popen([python, '-B', 'studio.py', '--no-browser'], cwd=target, env=env,
                          text=True, encoding='utf-8', stdout=subprocess.PIPE, stderr=subprocess.PIPE) as server:
        try:
            url = re.search(r'http://127\.0\.0\.1:\d+/', server.stdout.readline())[0]
            with urlopen(url, timeout=10) as reply:
                html = reply.read().decode()
            assert 'Live Activity Monitor' in html and 'Automatic Subtitles' in html
            token = re.search(r'name="studio-token" content="([^"]+)', html)[1]
            with urlopen(Request(url + 'api/library', headers={'X-Studio-Token': token}), timeout=10) as reply:
                library = json.load(reply)
            assert library['active'] == 'valorant' and library['games'][0]['refs'][0]['label'] == 'Kill'
            try:
                output = invoke(package, target, env, '-Yes', '-CoreOnly', expected=1)
                if 'did not allow checking' not in output:
                    assert 'appears to be running' in output, output
            except AssertionError as exc:
                if 'did not allow checking' not in str(exc):
                    raise
                print('Windows process enumeration unavailable to this test account.', flush=True)
        finally:
            server.terminate()
            server.wait(timeout=15)
    assert 'Updated 0 files' in invoke(package, target, env, '-Yes', '-CoreOnly')
    print('PASS: updated app serves saved library and a repeat update is idempotent', flush=True)

    pre_rollback = {'activity.py': b'# Local change before failed update', 'web/index.html': b'<html>Locked</html>'}
    for name, content in pre_rollback.items():
        (target / name).write_bytes(content)
    new_path = target / 'ai_analysis.py'
    new_path.unlink()
    with prevent_replace(target / 'web' / 'index.html'):
        failure = invoke(package, target, env, '-Yes', '-CoreOnly', expected=1)
        assert 'Update failed' in failure and 'Backup and update records' in failure, failure
    assert all((target / name).read_bytes() == content for name, content in pre_rollback.items())
    assert not new_path.exists()
    assert all(p.read_bytes() == content for p, content in preserved.items())
    print('PASS: Windows file lock triggered rollback of both an earlier replacement and a new file', flush=True)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('package', type=Path)
    args = p.parse_args()
    with tempfile.TemporaryDirectory(prefix='playthru-update-test-') as directory:
        run(args.package.resolve(), Path(directory))

