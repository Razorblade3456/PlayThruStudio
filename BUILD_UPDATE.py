"""Stage the source-only update and archive an already staged package."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import zipfile


ROOT = Path(__file__).resolve().parent
BOOTSTRAP = ('UPDATE_WINDOWS.bat', 'UPDATE_WINDOWS.ps1', 'UPDATE_README.txt')
APP = ('VERSION.txt', 'assistant_tools.py', 'cleaner_export.py', 'frame_steps.py', 'git_updater.py', 'image_reveal.py', 'text_overlays.py', 'activity.py', 'ai_analysis.py', 'ai_hybrid.py', 'ai_local.py', 'ai_quality.py', 'highlight_search.py', 'ai_response.py',
       'ai_server.py', 'ai_worker.py', 'cinematics.py', 'mascot.py', 'editor.py', 'references.py', 'sequence_finder.py', 'studio.py', 'subtitles.py',
       'README.txt', 'TEST_REPORT.txt', 'requirements.txt', 'requirements-ai.txt',
       'SETUP_WINDOWS.bat', 'SETUP_AI_WINDOWS.bat', 'START_PLAYTHRU.bat', 'START_PLAYTHRU_AMD.bat')


def stage(directory):
    directory.mkdir(parents=True)
    app_files = [ROOT / name for name in APP]
    app_files.extend(sorted(p for p in (ROOT / 'web').iterdir() if p.suffix in {'.js', '.css', '.html', '.woff'}))
    app_files.extend(sorted((ROOT / 'tests').glob('*.py')))
    files = []
    for source in app_files:
        path = source.relative_to(ROOT)
        dest = directory / 'payload' / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, dest)
        files.append({'path': path.as_posix(), 'sha256': hashlib.sha256(dest.read_bytes()).hexdigest()})
    for name in BOOTSTRAP:
        shutil.copyfile(ROOT / name, directory / name)
    (directory / 'MANIFEST.json').write_text(json.dumps({'files': files}, indent=2) + '\n', encoding='ascii')


def archive(directory, output):
    manifest = json.loads((directory / 'MANIFEST.json').read_text(encoding='ascii'))
    paths = [f'payload/{item["path"]}' for item in manifest['files']]
    for path, item in zip(paths, manifest['files']):
        if hashlib.sha256((directory / path).read_bytes()).hexdigest() != item['sha256']:
            raise ValueError(f'Staged file changed: {path}')
    members = [*BOOTSTRAP, 'MANIFEST.json', *paths]
    with zipfile.ZipFile(output, 'x', compression=zipfile.ZIP_DEFLATED, compresslevel=9) as package:
        for name in members:
            package.write(directory / name, name)
    with zipfile.ZipFile(output) as package:
        if package.testzip() or package.namelist() != members:
            raise ValueError('Archive verification failed.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage', type=Path)
    parser.add_argument('--archive', type=Path, help='Archive and verify this existing staging directory.')
    args = parser.parse_args()
    if args.archive:
        archive(args.stage, args.archive)
    else:
        stage(args.stage)

