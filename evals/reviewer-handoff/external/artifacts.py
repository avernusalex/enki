"""Pack and load the two content-addressed archives of a Reviewer suite."""
import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import tarfile
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from urllib.request import urlopen

if __package__:
    from .prepare import snapshot_digest
else:
    from prepare import snapshot_digest


HERE = Path(__file__).resolve().parent
DEFAULT_SUITE = HERE / 'suites/reviewer-external-40-v1.json'
PARTS = ('inputs', 'answers')


def sha256(path):
    with path.open('rb') as file:
        return hashlib.file_digest(file, 'sha256').hexdigest()


def artifact_store():
    return os.environ.get('ENKI_BENCHMARK_ARTIFACT_STORE') or str(
        Path.home() / '.local/share/enki/benchmarks/artifacts'
    )


def cache_root():
    return Path(os.environ.get('ENKI_BENCHMARK_CACHE') or
                Path.home() / '.cache/enki/benchmarks').expanduser()


def is_digest(value):
    return isinstance(value, str) and bool(re.fullmatch(r'[a-f0-9]{64}', value))


def object_key(digest):
    return f'sha256/{digest}.tar.zst'


def load_suite(path):
    suite = json.loads(path.read_text())
    if (not isinstance(suite, dict) or suite.get('schema_version') != 1
            or not re.fullmatch(r'[a-z0-9][a-z0-9-]*', suite.get('suite', ''))
            or not isinstance(suite.get('artifacts'), dict)
            or set(suite['artifacts']) != set(PARTS)):
        raise ValueError(f'Invalid suite manifest: {path}')
    counts = suite.get('datasets', {})
    if (not isinstance(counts, dict) or not counts
            or any(type(n) is not int or n < 1 for n in counts.values())
            or not all(isinstance(key, str) and key for key in counts)):
        raise ValueError(f'Invalid dataset counts: {path}')
    for kind, item in suite['artifacts'].items():
        if not isinstance(item, dict):
            raise ValueError(f'Invalid artifact metadata for {kind}: {path}')
        digest = item.get('sha256')
        if (not is_digest(digest) or not is_digest(item.get('tree_sha256'))
                or item.get('object_key') != object_key(digest)
                or type(item.get('bytes')) is not int or item['bytes'] < 1):
            raise ValueError(f'Invalid artifact metadata for {kind}: {path}')
    return suite


def check_tree(path):
    if path.is_symlink() or not path.is_dir():
        raise ValueError(f'Expected a regular artifact directory: {path}')
    for item in path.rglob('*'):
        if item.is_symlink() or not (item.is_file() or item.is_dir()):
            raise ValueError(f'Unsupported artifact entry: {item}')


def pack_archive(source, scratch, store):
    check_tree(source)
    raw = scratch / f'{source.name}.tar'
    compressed = raw.with_suffix('.tar.zst')
    with tarfile.open(raw, 'w', format=tarfile.PAX_FORMAT) as tar:
        for path in [source, *sorted(source.rglob('*'))]:
            info = tarfile.TarInfo(path.relative_to(source.parent).as_posix())
            if path.is_dir():
                info.type = tarfile.DIRTYPE
                info.mode = 0o755
                tar.addfile(info)
            else:
                info.size = path.stat().st_size
                info.mode = 0o644
                with path.open('rb') as data:
                    tar.addfile(info, data)
    with compressed.open('wb') as output:
        subprocess.run(['zstd', '-q', '-T1', '-10', '-c', str(raw)],
                       stdout=output, check=True)
    digest = sha256(compressed)
    key = object_key(digest)
    target = store / key
    target.parent.mkdir(parents=True, exist_ok=True)
    compressed.chmod(0o400)
    try:
        os.link(compressed, target)
    except FileExistsError:
        if sha256(target) != digest:
            raise ValueError(f'Stored artifact is corrupt: {target}') from None
    return {'object_key': key, 'sha256': digest, 'bytes': compressed.stat().st_size,
            'tree_sha256': snapshot_digest(source)}


def pack_suite(fixtures, store, manifest, version):
    lock_path = HERE / 'fixtures-lock.json'
    lock = json.loads(lock_path.read_text())
    inputs, answers = (fixtures / name for name in PARTS)
    for path in (inputs, answers):
        check_tree(path)
    if ({path.name for path in inputs.iterdir()} != set(lock)
            or {path.name for path in answers.iterdir()} != {f'{case}.json' for case in lock}):
        raise ValueError('Fixture IDs and answer IDs must match the fixture lock')
    counts = {}
    for case, expected in lock.items():
        if snapshot_digest(inputs / case) != expected['fixture_sha256']:
            raise ValueError(f'Fixture checksum mismatch: {case}')
        answer = json.loads((answers / f'{case}.json').read_text())
        if ({k: v for k, v in answer.items() if k not in ('case', 'gold')}
                != {k: v for k, v in expected.items() if k != 'fixture_sha256'}
                or answer.get('case') != case or not isinstance(answer.get('gold'), list)):
            raise ValueError(f'Answer provenance mismatch: {case}')
        dataset = expected['dataset']
        counts[dataset] = counts.get(dataset, 0) + 1
    store.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='.pack-', dir=store) as work:
        artifacts = {kind: pack_archive(fixtures / kind, Path(work), store) for kind in PARTS}
    suite = {'schema_version': 1, 'suite': version, 'datasets': counts,
             'fixture_lock_sha256': sha256(lock_path),
             'selection_sha256': sha256(HERE / 'selection.json'),
             'sources': read_provenance(),
             'artifacts': artifacts}
    encoded = json.dumps(suite, indent=2, sort_keys=True) + '\n'
    write_manifest(store / 'suites' / f'{version}.json', encoded)
    write_manifest(manifest, encoded)


def write_manifest(manifest, encoded):
    manifest.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='.manifest-', dir=manifest.parent) as work:
        ready = Path(work) / 'suite.json'
        ready.write_text(encoded)
        try:
            os.link(ready, manifest)
        except FileExistsError:
            if manifest.read_text() != encoded:
                raise ValueError(f'Suite manifest already exists with different contents: {manifest}')


def read_provenance():
    selection = json.loads((HERE / 'selection.json').read_text())
    sources = json.loads((HERE / 'sources.json').read_text())
    return {name: dict(sources[name], revision=item['revision'])
            for name, item in selection.items()}


def copy_archive(store, item, destination):
    url = urlsplit(store)
    if url.scheme == 'https':
        stream = urlopen(store.rstrip('/') + '/' + item['object_key'], timeout=60)
        if urlsplit(stream.geturl()).scheme != 'https':
            stream.close()
            raise ValueError('Artifact download redirected away from HTTPS')
    elif not url.scheme:
        stream = (Path(store).expanduser() / item['object_key']).open('rb')
    else:
        raise ValueError('Artifact store must be a directory or an HTTPS URL')
    with closing(stream), destination.open('xb') as file:
        remaining = item['bytes']
        while remaining:
            block = stream.read(min(remaining, 1024 * 1024))
            if not block:
                break
            file.write(block)
            remaining -= len(block)
        if remaining or stream.read(1):
            raise ValueError('Artifact size differs from its manifest')
    if sha256(destination) != item['sha256']:
        raise ValueError('Artifact SHA-256 differs from its manifest')


def extract_archive(compressed, scratch, output, kind):
    raw = scratch / 'download.tar'
    with raw.open('wb') as file:
        subprocess.run(['zstd', '-q', '-d', '-c', str(compressed)], stdout=file, check=True)
    with tarfile.open(raw, 'r:') as tar:
        for member in tar:
            path = PurePosixPath(member.name)
            if (path.is_absolute() or '..' in path.parts or not path.parts
                    or path.parts[0] != kind or '\\' in member.name
                    or not (member.isfile() or member.isdir())):
                raise ValueError(f'Invalid archive member: {member.name}')
            destination = output.joinpath(*path.parts)
            if member.isdir():
                destination.mkdir(parents=True, exist_ok=True)
            else:
                destination.parent.mkdir(parents=True, exist_ok=True)
                with destination.open('xb') as file, tar.extractfile(member) as data:
                    shutil.copyfileobj(data, file)


def validate_cached(root, kind, item):
    check_tree(root)
    if ({path.name for path in root.iterdir()} != {kind}
            or snapshot_digest(root / kind) != item['tree_sha256']):
        raise ValueError(f'Cached {kind} failed verification: {root}')


def resolve(suite, kind, store=None, cache=None):
    """Return a verified corpus root containing only the requested bundle."""
    item = suite['artifacts'][kind]
    cache = cache or cache_root()
    target = cache / item['sha256']
    if os.path.lexists(target):
        validate_cached(target, kind, item)
        return target
    if store is None:
        if kind == 'answers':
            store = os.environ.get('ENKI_BENCHMARK_ANSWERS_STORE')
        store = store or artifact_store()
    cache.mkdir(parents=True, exist_ok=True, mode=0o700)
    with TemporaryDirectory(prefix='.fetch-', dir=cache) as work:
        scratch = Path(work)
        archive = scratch / 'download.tar.zst'
        output = scratch / 'payload'
        output.mkdir(mode=0o700)
        copy_archive(str(store), item, archive)
        extract_archive(archive, scratch, output, kind)
        validate_cached(output, kind, item)
        try:
            output.rename(target)
        except OSError:
            if not target.is_dir():
                raise
            validate_cached(target, kind, item)
    return target


def suite_identity(suite):
    return {'suite': suite['suite'],
            'inputs_sha256': suite['artifacts']['inputs']['sha256'],
            'answers_sha256': suite['artifacts']['answers']['sha256']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    pack = commands.add_parser('pack')
    pack.add_argument('fixtures', type=Path)
    pack.add_argument('--manifest', type=Path, required=True)
    pack.add_argument('--version', required=True)
    pack.add_argument('--store', type=Path, help='Local or mounted artifact directory.')
    fetch = commands.add_parser('fetch')
    fetch.add_argument('kind', choices=PARTS)
    fetch.add_argument('--suite', type=Path, default=DEFAULT_SUITE)
    fetch.add_argument('--store', help='Artifact directory or HTTPS base URL.')
    fetch.add_argument('--cache', type=Path)
    args = parser.parse_args()
    try:
        if args.command == 'pack':
            if not re.fullmatch(r'[a-z0-9][a-z0-9-]*', args.version):
                parser.error('Invalid suite version')
            store_setting = artifact_store()
            if args.store is None and urlsplit(store_setting).scheme:
                parser.error('pack requires a local or mounted --store')
            store = args.store or Path(store_setting).expanduser()
            pack_suite(args.fixtures, store, args.manifest, args.version)
        else:
            print(resolve(load_suite(args.suite), args.kind, args.store, args.cache))
    except (OSError, ValueError, subprocess.SubprocessError, tarfile.TarError) as error:
        parser.exit(1, f'{error}\n')


if __name__ == '__main__':
    main()
