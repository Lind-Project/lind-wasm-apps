#!/usr/bin/env python3
"""Make a portable copy of the benchmark catalog's data for later analysis."""
import csv
import datetime
import hashlib
import json
import os
import shutil
import tarfile
from pathlib import Path

HUB = Path(__file__).resolve().parents[1]
OUT = HUB / 'exports' / ('benchmark-data-' + datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f'))


def sha256(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def write_csv(name, fields, rows):
    with (OUT / name).open('w', newline='', encoding='utf-8-sig') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def main():
    OUT.mkdir(exist_ok=False)
    manifest, missing, links, tables = [], [], [], []

    def copy(source, relative, collection):
        target = OUT / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            # Opening the input first avoids creating empty placeholders on failure.
            with source.open('rb') as inp, target.open('xb') as dest:
                h = hashlib.sha256()
                for block in iter(lambda: inp.read(1024 * 1024), b''):
                    h.update(block)
                    dest.write(block)
        except PermissionError:
            missing.append(dict(collection=collection, source=str(source),
                                intended_path=str(relative), reason='permission-denied'))
            return False
        assert sha256(target) == h.hexdigest(), target
        manifest.append(dict(collection=collection, path=str(relative), source=str(source),
                             bytes=target.stat().st_size, sha256=h.hexdigest()))
        return True

    rows = list(csv.DictReader((HUB / 'catalog/files.csv').open()))
    for row in rows:
        source = HUB / row['path']
        if source.is_symlink():
            links.append(dict(collection=row['collection'], source=str(source),
                              target=os.readlink(source), reason='link metadata; no checkout traversal'))
            continue
        relative = Path('data') / row['path']
        if '..' in relative.parts:
            relative = Path('data/supporting') / row['collection'] / source.name
        if copy(source, relative, row['collection']) and source.suffix == '.csv':
            table_path = Path('tables') / relative.relative_to('data')
            copy(OUT / relative, table_path, row['collection'])
            with source.open(newline='') as stream:
                reader = csv.reader(stream)
                columns = next(reader, [])
                count = sum(1 for _ in reader)
            tables.append(dict(path=str(table_path), collection=row['collection'],
                               rows=count, columns=' | '.join(columns), data_path=str(relative)))

    config = json.loads((HUB / 'catalog/sources.json').read_text())
    for archive in config['archives']:
        copy(HUB / archive['path'], Path(archive['path']), 'archive')

    # Expose archive-only or historically different data without overwriting live results.
    extras = [r for r in csv.DictReader((HUB / 'catalog/archive-members.csv').open())
              if r['comparison'] != 'identical']
    for item in extras:
        parts = Path(item['member'])
        assert not parts.is_absolute() and '..' not in parts.parts
        relative = Path('archive-extras') / Path(item['archive']).name.removesuffix('.tar.gz') / parts
        target = OUT / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        with tarfile.open(HUB / item['archive']) as archive:
            member = archive.getmember(item['member'])
            assert member.isfile()
            with archive.extractfile(member) as inp, target.open('xb') as dest:
                shutil.copyfileobj(inp, dest)
        checksum = sha256(target)
        assert checksum == item['sha256'], target
        manifest.append(dict(collection='archive-extra', path=str(relative),
                             source=item['archive'] + ':' + item['member'],
                             bytes=target.stat().st_size, sha256=checksum))
        if target.suffix == '.csv':
            table_path = Path('tables/archive-extras') / target.name
            copy(target, table_path, 'archive-extra')
            with target.open(newline='') as stream:
                reader = csv.reader(stream)
                columns = next(reader, [])
                count = sum(1 for _ in reader)
            tables.append(dict(path=str(table_path), collection='archive-extra', rows=count,
                               columns=' | '.join(columns), data_path=str(relative)))

    for source in sorted((HUB / 'catalog').iterdir()):
        if source.is_file():
            copy(source, Path('catalog-snapshot') / source.name, 'catalog-snapshot')

    write_csv('manifest.csv', ['collection', 'path', 'source', 'bytes', 'sha256'], manifest)
    write_csv('missing-files.csv', ['collection', 'source', 'intended_path', 'reason'], missing)
    write_csv('source-links.csv', ['collection', 'source', 'target', 'reason'], links)
    write_csv('tables-index.csv', ['path', 'collection', 'rows', 'columns', 'data_path'], tables)
    summary = dict(copied_files=len(manifest), copied_bytes=sum(r['bytes'] for r in manifest),
                   csv_tables=len(tables), unreadable_files=len(missing), recorded_links=len(links))
    (OUT / 'export-summary.json').write_text(json.dumps(summary, indent=2) + '\n')
    print(json.dumps(summary, indent=2), flush=True)


if __name__ == '__main__':
    main()
