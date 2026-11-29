#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Check the S5z25 console-base mask in the applied XNU source.

DarwinBoot marks the physical GOP base with bit 0 so that
``initialize_screen()`` maps it; ``video_console.c`` masks the marker only in
its own copy. ``PE_current_console()`` must copy ``PE_state.video`` and then
clear the low two bits of ``v_baseAddr`` so every console consumer sees the
aligned physical base. ``PE_create_console()`` must still hand the tagged
``PE_state.video`` to ``PE_initialize_console()``.

The extracted function is re-checked against mutation controls. No kernel,
image or device is touched.
"""
import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT.parent / 'UniXNU/out/gta4l/ipados-17.7.11-21H461'
          '/gta4l/tree/.cache/xnu-work')
MASK = 'info->v_baseAddr &= ~3UL;'
COPY = '*info = PE_state.video;'


def function(text, marker):
    start = text.index(marker)
    brace = text.index('{', start)
    depth = 0
    for index in range(brace, len(text)):
        if text[index] == '{':
            depth += 1
        elif text[index] == '}':
            depth -= 1
            if depth == 0:
                return text[start:index + 1]
    raise SystemExit(f'unterminated function: {marker}')


def normalized(body):
    return ' '.join(body.split())


def check(body):
    """Return None when the console base contract holds, else a message."""
    text = normalized(body)
    if COPY not in text:
        return 'PE_current_console must copy PE_state.video'
    if MASK not in text:
        return 'PE_current_console must mask info->v_baseAddr with ~3UL'
    if text.index(MASK) < text.index(COPY):
        return 'the mask runs before the copy and is overwritten'
    if text.count(MASK) != 1:
        return 'the mask must appear exactly once'
    if 'PE_state.video.v_baseAddr &=' in text:
        return 'the mask must not modify the stored tagged PE_state.video'
    return None


def check_create(body):
    text = normalized(body)
    if 'PE_initialize_console(&PE_state.video, kPEGraphicsMode)' not in text:
        return 'PE_create_console must keep the graphics call on PE_state.video'
    if 'PE_initialize_console(&PE_state.video, kPETextMode)' not in text:
        return 'PE_create_console must keep the text call on PE_state.video'
    if 'v_baseAddr' in text:
        return 'PE_create_console must not clear the tagged console base'
    return None


def mutate(name, body, old, new):
    if body.count(old) != 1:
        raise SystemExit(f'{name}: mutation site not unique ({body.count(old)})')
    return name, body.replace(old, new, 1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=SOURCE)
    parser.add_argument('--require', action='store_true',
                        help='fail when the applied source is missing')
    args = parser.parse_args()
    if not (args.source / 'pexpert/arm/pe_init.c').is_file():
        if args.require:
            raise SystemExit('missing applied XNU source')
        print('SKIP: missing applied XNU source')
        return

    pe_init = (args.source / 'pexpert/arm/pe_init.c').read_text()
    video = (args.source / 'osfmk/console/video_console.c').read_text()
    current = function(pe_init, 'PE_current_console(PE_Video * info)')
    create = function(pe_init, 'PE_create_console(void)')

    error = check(current)
    if error:
        raise SystemExit(error)
    error = check_create(create)
    if error:
        raise SystemExit(error)
    if 'new_vinfo.v_physaddr = boot_vinfo->v_baseAddr & ~3UL;' not in video:
        raise SystemExit('initialize_screen no longer masks the base with ~3UL; '
                         'the console convention changed')

    current = normalized(current)
    create = normalized(create)
    masked_first = current.replace(MASK, '').replace(
        COPY, MASK + ' ' + COPY, 1)
    controls = [
        ('missing-mask', current.replace(MASK, '')),
        ('wrong-mask', current.replace('~3UL', '~1UL')),
        ('no-long-suffix', current.replace('~3UL', '~3')),
        ('set-bit', current.replace('&= ~3UL', '|= 1')),
        ('mask-before-copy', masked_first),
        ('mask-stored-state', current.replace(
            MASK, 'PE_state.video.v_baseAddr &= ~3UL;')),
        ('mask-console-create', create.replace(
            'PE_initialize_console(&PE_state.video, kPEGraphicsMode);',
            'PE_initialize_console(&PE_state.video, kPEGraphicsMode); '
            'PE_state.video.v_baseAddr &= ~3UL;')),
    ]
    rejected = []
    for name, body in controls:
        original = create if name == 'mask-console-create' else current
        if body == original:
            raise SystemExit(f'{name}: mutation did not change the body')
        if name == 'mask-console-create':
            failed = check_create(body) is not None
        else:
            failed = check(body) is not None
        if not failed:
            raise SystemExit(f'{name}: mutation was accepted')
        rejected.append(name)

    print('PASS console base: PE_current_console masks v_baseAddr after the '
          'copy, PE_create_console keeps the tagged PE_state.video, '
          'initialize_screen masks with ~3UL; controls rejected: '
          + ', '.join(rejected))


if __name__ == '__main__':
    main()
