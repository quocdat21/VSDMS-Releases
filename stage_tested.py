"""Stage one immutable, already tested binary artifact; never publishes it."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import urllib.request
from urllib.parse import urlparse
import zipfile


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def gh(*args):
    return subprocess.run(['gh', *args], check=True, capture_output=True, text=True).stdout


def stage(inputs):
    url, expected, tag = (inputs[k] for k in ('artifact_url', 'artifact_sha256', 'release_tag'))
    assert re.fullmatch(r'[0-9a-f]{64}', expected)
    assert re.fullmatch(r'v[0-9A-Za-z._+-]+', tag)
    parsed = urlparse(url)
    assert parsed.scheme == 'https' and (parsed.hostname.endswith('.blob.core.windows.net') or parsed.hostname == 'release-assets.githubusercontent.com')
    print('::add-mask::' + url, flush=True)
    repo = os.environ['GITHUB_REPOSITORY']
    assert repo == 'quocdat21/VSDMS-Releases'
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        archive = root / 'tested.zip'
        with urllib.request.urlopen(url, timeout=120) as response, archive.open('wb') as output:
            shutil.copyfileobj(response, output, 1024 * 1024)
        assert digest(archive) == expected, 'Artifact hash mismatch'
        with zipfile.ZipFile(archive) as z:
            payload = json.loads(z.read('release-payload.json'))
            assert payload['schema'] == 1 and payload['platform'] == 'win-x64' and payload['release_id'] == tag
            components = payload['components']
            assert len(components) == 3 and {c['name'] for c in components} == {'app', 'runtime', 'browser'}
            names = {c['name'] + '-' + c['id'] + '.zip' for c in components} | {'VSDMS_Setup.exe'}
            assert len(z.namelist()) == 5 and set(z.namelist()) == names | {'release-payload.json'}
            for name in names:
                assert Path(name).name == name
                with z.open(name) as source, (root / name).open('wb') as target:
                    shutil.copyfileobj(source, target, 1024 * 1024)
        for component in components:
            file = root / (component['name'] + '-' + component['id'] + '.zip')
            assert file.stat().st_size == component['size'] and digest(file) == component['sha256']
        notes = root / 'notes.txt'
        notes.write_text('VSDMS ' + payload['version'] + '\n\nBộ cài Windows x64 đã hoàn tất kiểm thử. Tải VSDMS_Setup.exe để cài đặt; bộ cài tự tải đủ thành phần. Dữ liệu và nháp được giữ riêng trong AppData.\n', encoding='utf-8')
        gh('release', 'create', tag, '--repo', repo, '--draft', '--title', 'VSDMS ' + payload['version'], '--notes-file', str(notes))
        gh('release', 'upload', tag, '--repo', repo, *(str(root / name) for name in sorted(names)))
        print(json.dumps({'staged': True, 'published': False, 'artifact_sha256': expected,
            'files': {name: {'size': (root / name).stat().st_size, 'sha256': digest(root / name)} for name in sorted(names)}}, indent=2))


def stage_setup_only(inputs):
    url, expected, tag = (inputs[k] for k in ('artifact_url', 'artifact_sha256', 'release_tag'))
    assert re.fullmatch(r'[0-9a-f]{64}', expected)
    assert re.fullmatch(r'v[0-9A-Za-z._+-]+', tag)
    parsed = urlparse(url)
    assert parsed.scheme == 'https' and (parsed.hostname.endswith('.blob.core.windows.net') or parsed.hostname == 'release-assets.githubusercontent.com')
    assert os.environ['GITHUB_REPOSITORY'] == 'quocdat21/VSDMS-Releases'
    print('::add-mask::' + url, flush=True)
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        archive = root / 'tested.zip'
        with urllib.request.urlopen(url, timeout=120) as response, archive.open('wb') as output:
            shutil.copyfileobj(response, output, 1024 * 1024)
        assert digest(archive) == expected, 'Artifact hash mismatch'
        setup = root / 'VSDMS_Setup.exe'
        with zipfile.ZipFile(archive) as z:
            assert z.namelist().count(setup.name) == 1
            assert 0 < z.getinfo(setup.name).file_size < 100 * 1024 * 1024
            with z.open(setup.name) as source, setup.open('wb') as output:
                shutil.copyfileobj(source, output, 1024 * 1024)
        gh('release', 'create', tag, '--repo', os.environ['GITHUB_REPOSITORY'], '--draft',
            '--title', 'VSDMS — sửa riêng bộ cài', '--notes', 'Bộ cài sửa lỗi tạo biểu tượng; giữ nguyên chương trình V2 đã phát hành.')
        gh('release', 'upload', tag, '--repo', os.environ['GITHUB_REPOSITORY'], str(setup))
        print(json.dumps({'staged': True, 'setup_only': True, 'published': False,
            'size': setup.stat().st_size, 'sha256': digest(setup)}, indent=2))


if __name__ == '__main__':
    event = json.loads(Path(os.environ['GITHUB_EVENT_PATH']).read_text())
    inputs = event['inputs']
    if str(inputs.get('setup_only', 'false')).lower() == 'true':
        stage_setup_only(inputs)
    else:
        stage(inputs)
