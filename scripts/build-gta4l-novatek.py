#!/usr/bin/env python3
"""Build the gta4l Novatek NT36523 probe archive (identification stage)."""
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEVICE = Path(os.environ['UNIXNU_DEVICE'])
OUT = ROOT / 'build/gta4l-novatek'
GENI = ROOT / 'drivers/QcomGeniSpi'
RECORD = (ROOT / 'build/xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837'
          / 'bsd/DEVELOPMENT/bsd_init.o.json')
ARCHIVE = OUT / 'libGta4lNovatekTouch.a'
SOURCE = DEVICE / 'package/Gta4lNovatekTouch.c'


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    if not RECORD.is_file():
        ARCHIVE.unlink(missing_ok=True)
        print('gta4l Novatek: no compile record yet; skipped')
        return 0
    record = json.loads(RECORD.read_text().strip().rstrip(','))
    arguments = list(record['arguments'])
    arguments[arguments.index(record['file'])] = str(SOURCE)
    arguments[arguments.index('-o') + 1] = str(OUT / 'Gta4lNovatekTouch.o')
    arguments += ['-I', str(DEVICE), '-I', str(GENI),
                  '-Wall', '-Wextra', '-Wno-missing-include-dirs',
                  '-Wno-cast-qual', '-Wno-unsafe-buffer-usage',
                  '-Wno-shadow-header']
    subprocess.run(arguments, cwd=record['directory'], check=True)
    ARCHIVE.unlink(missing_ok=True)
    subprocess.run(['ar', 'rcs', str(ARCHIVE),
                    str(OUT / 'Gta4lNovatekTouch.o')], check=True)
    (OUT / 'build-report.json').write_text(json.dumps({
        'source': SOURCE.name,
        'source_sha256': sha(SOURCE),
        'archive': ARCHIVE.name,
        'archive_sha256': sha(ARCHIVE),
        'mode': 'identify-only NT36523 probe; no firmware download or events',
    }, indent=2) + '\n')
    print('gta4l Novatek: ' + ARCHIVE.name)
    return 0


if __name__ == '__main__':
    sys.exit(main())
