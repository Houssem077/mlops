"""Seed a disposable Docker volume for CLEAN_DISK demonstrations only.

Never operate on host mounts or existing production data.
"""
from pathlib import Path
import os
import time

root = Path('/sandbox')
if not root.is_dir():
    raise SystemExit('Missing /sandbox volume')
files = {
    'aiops-tmp-old-1.tmp': (131072, 7200),
    'aiops-tmp-old-2.tmp': (65536, 7200),
    'aiops-tmp-recent.tmp': (4096, 5),
    'keep-important.txt': (1024, 7200),
}
for name, (size, age) in files.items():
    path = root / name
    if path.exists():
        raise SystemExit(f'Sandbox file already exists; refusing overwrite: {name}')
    with path.open('xb') as out:
        out.write(b"X" * size)
    stamp = time.time() - age
    os.utime(path, (stamp, stamp))
print('Sandbox seeded:', ', '.join(files))
