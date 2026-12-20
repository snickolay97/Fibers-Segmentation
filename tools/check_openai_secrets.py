"""Fail closed on OpenAI key patterns in the Git index, a revision, or a staged app."""

import argparse
from pathlib import Path
import re
import subprocess

if __package__:
    from .local_executables import find_program
else:
    from local_executables import find_program

KEY = re.compile(rb'sk-[a-zA-Z0-9_-]{16,}')


def unsafe(name, data):
    filename = Path(name).name.lower()
    return (filename == '.env' or filename.startswith(('.env.', 'usage.sqlite3', 'manual.sqlite3', 'chats.sqlite3'))
            or KEY.search(name.encode()) or KEY.search(data.replace(b'\x00', b'')))


def snapshot(revision):
    # Use blobs, not working files. Never print matches, filenames or file contents.
    if revision is not None and (not revision.strip() or revision.startswith('-')):
        raise ValueError('Expected a Git revision.')
    git = find_program('git')
    cmd = [git, 'ls-tree', '-r', '-z', revision] if revision else [git, 'ls-files', '-s', '-z']
    listing = subprocess.check_output(cmd)  # noqa: S603 - Absolute Git path, fixed options and a single non-option revision, without a shell.
    with subprocess.Popen(  # noqa: S603 - The same Git executable receives fixed arguments and reads object IDs via stdin.
        [git, 'cat-file', '--batch'], stdin=subprocess.PIPE, stdout=subprocess.PIPE
    ) as proc:
        try:
            for entry in listing.split(b'\0'):
                if not entry:
                    continue
                meta, name = entry.split(b'\t', 1)
                oid = meta.split()[2 if revision else 1]
                proc.stdin.write(oid + b'\n')
                proc.stdin.flush()
                _, kind, size = proc.stdout.readline().split()
                data = proc.stdout.read(int(size))
                if kind != b'blob' or len(data) != int(size) or proc.stdout.read(1) != b'\n':
                    raise ValueError('Invalid Git object')
                yield name.decode('utf-8'), data
        finally:
            proc.stdin.close()
    if proc.returncode:
        raise RuntimeError('Git inspection failed')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--revision')
    group.add_argument('--payload', type=Path)
    args = parser.parse_args()
    if args.payload:
        files = ((p.name, p.read_bytes()) for p in args.payload.rglob('*') if p.is_file())
    else:
        files = snapshot(args.revision)
    count = 0
    for name, data in files:
        if unsafe(name, data):
            raise SystemExit('Blocked: possible OpenAI key or local settings in snapshot.')
        count += 1
    if not count:
        raise SystemExit('No files verified.')
    print(f'OpenAI secret check passed for {count} files.')


if __name__ == '__main__':
    main()
