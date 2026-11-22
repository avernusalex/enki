import io
import json
import shutil
import subprocess
import tarfile

import pytest

import artifacts
from prepare import snapshot_digest


pytestmark = pytest.mark.skipif(shutil.which('zstd') is None, reason='zstd is required')


@pytest.fixture
def bundle(tmp_path, monkeypatch):
    metadata = tmp_path / 'metadata'
    metadata.mkdir()
    case = 'test-case'
    fixtures = tmp_path / 'fixtures'
    source = fixtures / 'inputs' / case
    source.mkdir(parents=True)
    (source / 'fixture.py').write_text('print("fixture")\n')
    answer_dir = fixtures / 'answers'
    answer_dir.mkdir()
    provenance = {'dataset': 'test', 'pin': 'just-a-test'}
    lock = {case: {**provenance, 'fixture_sha256': snapshot_digest(source)}}
    (metadata / 'fixtures-lock.json').write_text(json.dumps(lock))
    (metadata / 'selection.json').write_text(json.dumps({'test': {'revision': 'some-revision'}}))
    (metadata / 'sources.json').write_text(json.dumps({'test': {'name': 'Example suite'}}))
    answer = {'case': case, **provenance, 'gold': ['answer key']}
    (answer_dir / f'{case}.json').write_text(json.dumps(answer))
    monkeypatch.setattr(artifacts, 'HERE', metadata)
    store = tmp_path / 'store'
    manifest = tmp_path / 'manifest.json'
    artifacts.pack_suite(fixtures, store, manifest, 'review-v1')
    assert manifest.read_bytes() == (store / 'suites/review-v1.json').read_bytes()
    return artifacts.load_suite(manifest), store, fixtures, manifest


def test_separate_downloads_and_cache_reuse(bundle, tmp_path):
    suite, store, fixtures, manifest = bundle
    cache = tmp_path / 'cache'
    inputs = artifacts.resolve(suite, 'inputs', str(store), cache)
    assert {path.name for path in inputs.iterdir()} == {'inputs'}
    assert not (cache / suite['artifacts']['answers']['sha256']).exists()
    answers = artifacts.resolve(suite, 'answers', str(store), cache)
    assert {path.name for path in answers.iterdir()} == {'answers'}
    assert inputs != answers
    artifacts.pack_suite(fixtures, store, manifest, 'review-v1')
    absent_store = str(tmp_path / 'absent')
    assert artifacts.resolve(suite, 'inputs', absent_store, cache) == inputs
    assert artifacts.resolve(suite, 'answers', absent_store, cache) == answers


def test_invalid_download_leaves_no_cache_entry(bundle, tmp_path):
    suite, store, _, _ = bundle
    item = suite['artifacts']['inputs']
    archive = store / item['object_key']
    archive.chmod(0o600)
    payload = archive.read_bytes()
    archive.write_bytes(payload[:-1] + bytes([payload[-1] ^ 1]))
    cache = tmp_path / 'cache'
    with pytest.raises(ValueError, match='SHA-256'):
        artifacts.resolve(suite, 'inputs', str(store), cache)
    assert not list(cache.iterdir())


def test_invalid_cache_is_rejected(bundle, tmp_path):
    suite, store, _, _ = bundle
    cache = tmp_path / 'cache'
    root = artifacts.resolve(suite, 'answers', str(store), cache)
    (root / 'answers/test-case.json').write_text('{}')
    with pytest.raises(ValueError, match='Cached answers failed verification'):
        artifacts.resolve(suite, 'answers', str(store), cache)


@pytest.mark.parametrize('name,entry_type', [
    ('inputs/../../outside', tarfile.REGTYPE),
    ('inputs/redirect', tarfile.SYMTYPE),
    ('answers/test-case.json', tarfile.REGTYPE),
])
def test_unsafe_archive_members_are_rejected(tmp_path, name, entry_type):
    raw = tmp_path / 'unsafe.tar'
    with tarfile.open(raw, 'w') as archive:
        member = tarfile.TarInfo(name)
        member.type = entry_type
        member.linkname = '../outside' if entry_type == tarfile.SYMTYPE else ''
        archive.addfile(member, io.BytesIO())
    compressed = tmp_path / 'unsafe.tar.zst'
    with compressed.open('wb') as output:
        subprocess.run(['zstd', '-q', '-c', str(raw)], stdout=output, check=True)
    target = tmp_path / 'payload'
    target.mkdir()
    with pytest.raises(ValueError, match='Invalid archive member'):
        artifacts.extract_archive(compressed, tmp_path, target, 'inputs')
    assert not list(target.iterdir())


def test_https_store_uses_immutable_key(bundle, tmp_path, monkeypatch):
    suite, store, _, _ = bundle
    item = suite['artifacts']['answers']
    url = 'https://artifacts.example.invalid/suites/' + item['object_key']
    calls = []

    class Payload(io.BytesIO):
        def geturl(self):
            return url

    def download(requested_url, timeout):
        calls.append(requested_url)
        return Payload((store / item['object_key']).read_bytes())

    monkeypatch.setattr(artifacts, 'urlopen', download)
    answers = artifacts.resolve(suite, 'answers', 'https://artifacts.example.invalid/suites',
                                tmp_path / 'cache')
    assert calls == [url]
    assert (answers / 'answers/test-case.json').is_file()
