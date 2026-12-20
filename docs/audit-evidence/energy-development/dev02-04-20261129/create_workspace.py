"""Restore the reviewed source selection into a new, private /tmp workspace.

Uses the immutable input archive when present, otherwise the checked source root.
No application imports, network, shell commands, production writes or links.
"""
import argparse
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import stat
import tarfile

HERE = Path(__file__).resolve().parent


def checked_path(root, relative):
    parts = PurePosixPath(relative)
    if parts.is_absolute() or not parts.parts or '..' in parts.parts or '\\' in relative:
        raise ValueError('Unsafe source path')
    path = root
    for part in parts.parts:
        path = path / part
        if path.is_symlink():
            raise ValueError('Symlink source: ' + relative)
    return path


def create(output, source=None, archive=None, selection=None):
    selection = selection or json.loads((HERE / 'source-selection.json').read_text())
    output = Path(output).absolute()
    if output.parent != Path('/tmp') or output.exists() or output.is_symlink():
        raise ValueError('Use a new directory directly under /tmp')
    contents = {}
    if archive is not None:
        with tarfile.open(archive, 'r:gz') as bundle:
            for member in bundle:
                if not member.isfile() or member.name not in selection['files'] or member.name in contents:
                    raise ValueError('Unexpected archive member')
                contents[member.name] = bundle.extractfile(member).read()
    else:
        source = Path(source or selection['source_root'])
        if source.is_symlink() or source.resolve() != source.absolute():
            raise ValueError('Symlink source root')
        for name in selection['files']:
            path = checked_path(source, name)
            if not stat.S_ISREG(path.stat().st_mode):
                raise ValueError('Nonregular source: ' + name)
            contents[name] = path.read_bytes()
    if contents.keys() != selection['files'].keys():
        raise ValueError('Incomplete source archive')
    for name, data in contents.items():
        checked_path(output, name)
        expected = selection['files'][name]
        if len(data) != expected['bytes'] or hashlib.sha256(data).hexdigest() != expected['sha256']:
            raise ValueError('Source changed: ' + name)
    output.mkdir(mode=0o700)
    for name, data in contents.items():
        target = checked_path(output, name)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        target.chmod(0o644)
    (output / '.hc-energy-input.json').write_text(json.dumps(selection, indent=2) + '\n')
    return output


def save_archive(source, destination, selection):
    # Re-read and verify before preserving the original inputs. Never archive
    # a changed candidate as though it were the original baseline.
    with Path(destination).open('xb') as stream, tarfile.open(fileobj=stream, mode='w:gz') as bundle:
        for name, expected in selection['files'].items():
            data = checked_path(Path(source), name).read_bytes()
            if hashlib.sha256(data).hexdigest() != expected['sha256']:
                raise ValueError('Source changed: ' + name)
            member = tarfile.TarInfo(name)
            member.size, member.mode, member.mtime = len(data), 0o644, 0
            bundle.addfile(member, io.BytesIO(data))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--source', type=Path)
    parser.add_argument('--archive', type=Path)
    args = parser.parse_args()
    archived = HERE / 'input-source.tar.gz'
    archive = args.archive or (archived if archived.exists() and args.source is None else None)
    print(create(args.output, args.source, archive))
