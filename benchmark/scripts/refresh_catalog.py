#!/usr/bin/env python3
"""Read benchmark files/archives and rebuild catalog CSVs without running them."""
import csv
import hashlib
import json
import os
import tarfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

HUB = Path(__file__).resolve().parents[1]
CATALOG = HUB / 'catalog'


def digest(stream):
    value = hashlib.sha256()
    for block in iter(lambda: stream.read(1024 * 1024), b''):
        value.update(block)
    return value.hexdigest()


def write_csv(name, fields, rows):
    path = CATALOG / name
    temporary = path.with_suffix('.tmp')
    with temporary.open('w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    temporary.replace(path)


def files_in(root):
    if root.is_file():
        yield root
        return
    if not root.is_dir():
        raise FileNotFoundError(root)
    def fail(error):
        raise error
    for base, dirs, files in os.walk(root, onerror=fail):
        dirs[:] = sorted(d for d in dirs if d not in {'.git', '__pycache__'})
        for name in sorted(files):
            if not name.endswith(('.pyc', '.pyo')):
                yield Path(base) / name
        # Record directory links, but never traverse them into other checkouts.
        for name in dirs:
            p = Path(base) / name
            if p.is_symlink():
                yield p


def role(path):
    name = path.name
    if '.perf.data' in name:
        return 'binary-profile'
    if path.suffix in {'.wasm', '.cwasm', '.native'}:
        return 'build-artifact'
    if path.suffix in {'.csv', '.md', '.html', '.svg'} or name == 'summary.txt':
        return 'report-or-table'
    if path.suffix in {'.py', '.sh', '.c', '.h', '.rs', '.grate'}:
        return 'source-or-script'
    if path.suffix in {'.conf', '.json'} or name in {'config.txt', '.appbench-env'}:
        return 'configuration-or-metadata'
    return 'raw-or-supporting-file'


def archive_target(spec, member):
    prefix = spec['prefix']
    if not member.startswith(prefix):
        return None
    relative = member[len(prefix):]
    if spec.get('layout') == 'app-bench':
        if relative.startswith('raw/'):
            relative = relative[4:]
        elif relative.startswith('csv/'):
            name = Path(relative).name
            relative = str(Path(Path(name).stem) / name)
        elif relative.startswith('harness/'):
            return HUB / spec['harness'] / relative[len('harness/'):]
    return HUB / spec['local'] / relative


def main():
    config = json.loads((CATALOG / 'sources.json').read_text())
    rows, hashes, seen = [], {}, set()
    for source in config['sources']:
        root = HUB / source['path']
        for p in files_in(root):
            canonical = str(p.resolve())
            identity = ('link', str(p.absolute())) if p.is_symlink() else ('file', canonical)
            if identity in seen:
                continue
            seen.add(identity)
            if p.is_symlink():
                sha = ''
                size = p.lstat().st_size
                kind = 'symlink'
                read_status = 'link-only'
            else:
                try:
                    with p.open('rb') as stream:
                        sha = digest(stream)
                    read_status = 'hashed'
                except PermissionError:
                    sha = ''
                    read_status = 'permission-denied'
                size = p.stat().st_size
                if sha:
                    hashes[canonical] = sha
                kind = role(p)
            rows.append(dict(collection=source['id'], path=os.path.relpath(p, HUB),
                             original_path=canonical, role=kind, bytes=size,
                             sha256=sha, read_status=read_status))
    write_csv('files.csv', ['collection', 'path', 'original_path', 'role', 'bytes', 'sha256', 'read_status'], rows)

    members, summaries = [], []
    for spec in config['archives']:
        archive = HUB / spec['path']
        counts = Counter()
        with archive.open('rb') as stream:
            archive_sha = digest(stream)
        with tarfile.open(archive) as bundle:
            for member in bundle:
                if not member.isfile():
                    continue
                with bundle.extractfile(member) as stream:
                    sha = digest(stream)
                target = archive_target(spec, member.name)
                if target is not None and target.is_file():
                    key = str(target.resolve())
                    if key not in hashes:
                        with target.open('rb') as stream:
                            hashes[key] = digest(stream)
                    status = 'identical' if sha == hashes[key] else 'different'
                else:
                    status = 'archive-only'
                counts[status] += 1
                members.append(dict(archive=spec['path'], member=member.name,
                                    bytes=member.size, sha256=sha,
                                    local_path=os.path.relpath(target, HUB) if target else '',
                                    comparison=status))
        summaries.append(dict(archive=spec['path'], sha256=archive_sha,
                              regular_files=sum(counts.values()),
                              identical=counts['identical'], different=counts['different'],
                              archive_only=counts['archive-only']))
    write_csv('archive-members.csv', ['archive', 'member', 'bytes', 'sha256', 'local_path', 'comparison'], members)
    write_csv('archive-summary.csv', ['archive', 'sha256', 'regular_files', 'identical', 'different', 'archive_only'], summaries)
    metadata = dict(generated_utc=datetime.now(timezone.utc).isoformat(),
                    indexed_files=len(rows), indexed_bytes=sum(r['bytes'] for r in rows),
                    archive_members=len(members),
                    read_status=dict(Counter(r['read_status'] for r in rows)),
                    collections=dict(Counter(r['collection'] for r in rows)))
    (CATALOG / 'summary.json').write_text(json.dumps(metadata, indent=2) + '\n')
    print(json.dumps(metadata, indent=2))
    for row in summaries:
        print(row['archive'], 'identical=', row['identical'],
              'different=', row['different'], 'archive-only=', row['archive_only'])


if __name__ == '__main__':
    main()
