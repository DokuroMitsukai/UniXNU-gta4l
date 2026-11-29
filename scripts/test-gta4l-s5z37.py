#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Check the S5z37 verified-read run cache and width report.

S5z36 measured the window path: 425,648 verified reads moved about 5.6 GB in
207 s, one CMD18 per ~13 KiB request, at 27 MB/s. S5z37 added four direct-mapped
36 KiB runs per window and, once a run had been seen before (hot), read the
whole run so the requests inside it were served from RAM. A history ring kept
random access from paying for readahead. A new `bw=` field prints the eMMC
width state.

The device boot showed the cache is a regression (first frame 349 -> 372 s,
verified-read io 207 -> 250 s), so the cache is now opt-in:
`gta4l-emmc-runcache=1` enables it and the default is the S5z36 per-group
read. This gate pins:

  - the run geometry, the four slots and the history ring;
  - the direct-mapped slot index, the hit test and the hit skip;
  - the hot-only extension, the image end and the core MAX_BLOCKS cap;
  - the cache-relative span offset and the verify-before-copy order;
  - the `gta4l-emmc-runcache` selector, its off default and every gate that
    keeps the cache out of the default path;
  - the speed summary export behind the report lock;
  - the `bw=` field and its weak import in the kernel;
  - the series entry.

Every pinned needle is removed once as a control and must be reported.
No kernel, image or device is touched.
"""
import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT.parent / 'UniXNU'
TREE = (SHARED / 'out/gta4l/ipados-17.7.11-21H461'
        '/gta4l/tree/.cache/xnu-work')
PATCH = ROOT / 'patches/xnu/gta4l-s5z37-readahead.patch'
SERIES = ROOT / 'patches/xnu/series'
BLOCK = ROOT / 'package/Gta4lEmmcBlock.cpp'
HEADER = ROOT / 'package/Gta4lEmmcBlock.h'

NEEDLES = [
    ('run-slots', 'block', '#define GTA4L_EMMC_BLOCK_RUN_SLOTS 4u'),
    ('run-history', 'block', '#define GTA4L_EMMC_BLOCK_RUN_HISTORY 16u'),
    ('run-bytes', 'block', 'GTA4L_EMMC_BLOCK_RUN_BYTES'),
    ('cache-start', 'block',
     'uint64_t runCacheStart[GTA4L_EMMC_BLOCK_RUN_SLOTS] = {};'),
    ('cache-bytes', 'block',
     'uint32_t runCacheBytes[GTA4L_EMMC_BLOCK_RUN_SLOTS] = {};'),
    ('slot-index', 'block',
     '(groupStart / GTA4L_EMMC_BLOCK_RUN_BYTES) &'),
    ('cache-gate', 'block', 'cacheHit = windowOwner->runCacheMode &&'),
    ('cache-hit', 'block',
     'cacheHit = windowOwner->runCacheMode &&\n'
     '\t\t    (runCacheBytes[slot] != 0u) &&'),
    ('hot', 'block', 'hot = 0u;'),
    ('hot-gate', 'block', '} else if (windowOwner->runCacheMode) {'),
    ('history-store', 'block', 'runHistory[runHistoryNext %'),
    ('core-cap', 'block', '(uint64_t)GTA4L_EMMC_BLOCK_MAX_BLOCKS *'),
    ('read-run', 'block', 'ownerReadInto(runBuffer,'),
    ('store-gate', 'block',
     'if (!cacheHit && windowOwner->runCacheMode) {'),
    ('publish-cache', 'block', 'runCacheStart[slot] = readStart;'),
    ('span-offset', 'block',
     '(verifySpans[index].start - readStart);'),
    ('hit-skip', 'block', '\t\t\tif (cacheHit) {'),
    ('runcache-arg', 'header',
     '#define GTA4L_EMMC_BLOCK_RUNCACHE_ARG "gta4l-emmc-runcache"'),
    ('runcache-off', 'header',
     '#define GTA4L_EMMC_BLOCK_RUNCACHE_OFF 0'),
    ('runcache-parse', 'block',
     'runcacheParsed = PE_parse_boot_argn('
     'GTA4L_EMMC_BLOCK_RUNCACHE_ARG,'),
    ('runcache-default', 'block', 'bool runCacheMode = false;'),
    ('runcache-select', 'block',
     'runcache = GTA4L_EMMC_BLOCK_RUNCACHE_OFF;'),
    ('speed-method', 'block', 'Gta4lEmmcBlock::speedSummary(uint64_t out[6]) const'),
    ('speed-export', 'block', 'native_gta4l_emmc_speed(uint64_t out[6])'),
    ('speed-trylock', 'block', 'locked = IOLockTryLock(reportLock);'),
    ('speed-width', 'block', 'out[1] = report.speed_wid;'),
    ('kernel-weak', 'exec', 'native_gta4l_emmc_speed(uint64_t *)'),
    ('kernel-field', 'exec',
     '"t=%d/%d/%d bw=%llu/%llu/%llu/%llu/%llx/%llx"'),
    ('kernel-call', 'exec', 'speed_report(bw);'),
    ('series-entry', 'series', 'gta4l-s5z37-readahead.patch'),
    ('patch-field', 'patch', 'bw=%llu/%llu/%llu/%llu/%llx/%llx'),
]


def load(device, tree):
    return {
        'block': (device / 'package/Gta4lEmmcBlock.cpp').read_text(),
        'header': (device / 'package/Gta4lEmmcBlock.h').read_text(),
        'exec': (tree / 'bsd/kern/kern_exec.c').read_text(),
        'series': SERIES.read_text(),
        'patch': PATCH.read_text(),
    }


def structural(texts):
    bad = []
    block = texts['block']

    start = block.find('Gta4lEmmcBlock::verifiedWindowRead(')
    end = block.find('\ngta4l_lifetime_transport_error(', start)
    if (start < 0) or (end < 0):
        bad.append('function-missing')
        return bad
    body = block[start:end]

    hit = body.find('cacheHit = windowOwner->runCacheMode &&')
    read = body.find('ownerReadInto(runBuffer,')
    skip = body.find('\t\t\tif (cacheHit) {')
    if (hit < 0) or (read < 0) or (hit > read):
        bad.append('cache-after-read')
    if (skip < 0) or (skip > read):
        bad.append('hit-still-reads')
    if 'runBytes, windowBaseBlock + readStart /' not in body:
        bad.append('read-not-run')
    if '(actual != runBytes)' not in body:
        bad.append('actual-not-run')

    # The run may only be extended for a hot run, inside the image and below
    # the core request cap, and only when the cache is enabled.
    hot_at = body.find('if ((hot != 0u) &&')
    gate = body.find('} else if (windowOwner->runCacheMode) {')
    if (hot_at < 0) or (gate < 0) or (gate > hot_at):
        bad.append('hot-not-gated')
    if 'if (runEnd > runStart + coreMax) {' not in body:
        bad.append('extend-past-core-cap')
    if 'if (runEnd > imageBytes) {' not in body:
        bad.append('extend-past-image')
    if 'if (!cacheHit && windowOwner->runCacheMode) {' not in body:
        bad.append('store-not-gated')
    if 'runcache = GTA4L_EMMC_BLOCK_RUNCACHE_OFF;' not in block:
        bad.append('cache-default-on')
    if 'bool runCacheMode = false;' not in block:
        bad.append('cache-default-on')

    # Verification must stay before the copy of every span.
    verify = body.find('if (vr_verify_block(&state->view,')
    copy = body.find('if (buffer->writeBytes(')
    if (verify < 0) or (copy < 0) or (verify > copy):
        bad.append('copy-before-verify')

    if 'runBuffer +\n\t\t\t    (verifySpans[index].start - readStart)' not in body:
        bad.append('offset-not-cache')

    method = block.find('Gta4lEmmcBlock::speedSummary(')
    unlock = block.find('IOLockUnlock(reportLock);', method)
    if (method < 0) or (unlock < 0) or \
            (block.find('out[1] = report.speed_wid;', method) > unlock):
        bad.append('speed-unlocked')

    exec_text = texts['exec']
    call = exec_text.find('speed_report(bw);')
    check = exec_text.find('if (speed_report != NULL) {')
    if (call < 0) or (check < 0) or (check > call):
        bad.append('speed-ungated')
    return bad


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--device', type=Path, default=ROOT)
    parser.add_argument('--tree', type=Path, default=TREE)
    parser.add_argument('--require', action='store_true')
    args = parser.parse_args()
    for path in (args.device / 'package/Gta4lEmmcBlock.cpp',
                 args.device / 'package/Gta4lEmmcBlock.h',
                 args.tree / 'bsd/kern/kern_exec.c', PATCH, SERIES):
        if not path.is_file():
            if args.require:
                raise SystemExit(f'missing input: {path}')
            print('SKIP: missing input ' + str(path))
            return
    texts = load(args.device, args.tree)
    bad = [name for name, key, needle in NEEDLES
           if needle not in texts[key]] + structural(texts)
    if bad:
        raise SystemExit('S5z37 wiring missing: ' + ', '.join(bad))

    for name, key, needle in NEEDLES:
        mutated = dict(texts)
        mutated[key] = texts[key].replace(needle, '')
        hit = [item[0] for item in NEEDLES
               if item[2] not in mutated[item[1]]]
        if name not in hit:
            raise SystemExit(f'{name}: removal was not detected')

    controls = [
        ('extend-always', 'block',
         '\t\t\tif ((hot != 0u) &&\n'
         '\t\t\t    ((groupStart + groupBytes) <= runEnd)) {',
         '\t\t\tif ((groupStart + groupBytes) <= runEnd) {'),
        ('offset-group', 'block',
         '\t\t\t    (verifySpans[index].start - readStart);',
         '\t\t\t    spanOffset;'),
        ('core-cap-dropped', 'block',
         '\t\t\tif (runEnd > runStart + coreMax) {\n'
         '\t\t\t\trunEnd = runStart + coreMax;\n'
         '\t\t\t}\n',
         ''),
        ('hit-reads', 'block',
         '\t\t\tif (cacheHit) {\n\t\t\t\tbreak;\n\t\t\t}\n',
         ''),
        ('cache-ungated', 'block',
         '\t\tcacheHit = windowOwner->runCacheMode &&\n'
         '\t\t    (runCacheBytes[slot] != 0u) &&',
         '\t\tcacheHit = (runCacheBytes[slot] != 0u) &&'),
        ('hot-ungated', 'block',
         '\t\t} else if (windowOwner->runCacheMode) {',
         '\t\t} else {'),
        ('store-ungated', 'block',
         '\t\tif (!cacheHit && windowOwner->runCacheMode) {',
         '\t\tif (!cacheHit) {'),
        ('default-on', 'block',
         'bool runCacheMode = false;', 'bool runCacheMode = true;'),
        ('speed-ungated', 'exec',
         '\t\tif (speed_report != NULL) {\n\t\t\tspeed_report(bw);\n\t\t}\n',
         '\t\tspeed_report(bw);\n'),
    ]
    for name, key, old, new in controls:
        mutated = dict(texts)
        assert old in mutated[key], f'{name}: control anchor missing'
        mutated[key] = mutated[key].replace(old, new, 1)
        if not structural(mutated):
            raise SystemExit(f'{name}: control was not detected')
    print('PASS S5z37 verified-read run cache: opt-in through '
          'gta4l-emmc-runcache=1 with the S5z36 read as the default, four '
          'direct-mapped 36 KiB slots, hot-only extension inside the image '
          'and the core cap, hit-before-read, cache-relative span offsets, '
          'verify-before-copy, locked width summary and the bw= field; '
          f'controls rejected: {len(NEEDLES)} needles + '
          f'{len(controls)} structural')


if __name__ == '__main__':
    main()
