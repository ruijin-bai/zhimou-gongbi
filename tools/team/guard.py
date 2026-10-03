"""Reject tracked private/runtime paths without reading their contents."""
import argparse
from pathlib import PurePosixPath
import subprocess


def forbidden(name: str) -> bool:
    path = PurePosixPath(name)
    private_dirs = {'.runtime', 'uploads', 'effect-attachments', 'backups', 'node_modules', '.venv', 'venv'}
    if any(part in private_dirs for part in path.parts):
        return True
    if path.name.startswith('.env') and not path.name.endswith('.example'):
        return True
    return path.name.lower().endswith(('.db', '.db-wal', '.db-shm', '.dump', '.pem', '.pfx', '.key'))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--repo', default='.')
    args = parser.parse_args()
    result = subprocess.run(['git', '-C', args.repo, 'ls-files', '-z'], check=True, capture_output=True)
    rejected = [name for name in result.stdout.decode('utf-8').split('\0') if name and forbidden(name)]
    if rejected:
        print('Private/runtime paths tracked; fix in a reviewed change before sharing:')
        print('\n'.join(rejected))
        return 1
    print('Tracked-file boundary passed (path check only; not a secret-content scan).')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
