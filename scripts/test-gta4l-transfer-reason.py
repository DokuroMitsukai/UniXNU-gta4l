#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Check the S5z20 exact scanout-rejection capture.

The component calls ``native_legacy_transfer_failed()`` at the three
``kIOReturnBadArgument`` sites with the exact arguments the copy or fill
helper used.  This test keeps two properties honest:

* every reason bit agrees with the actual helper over a geometry grid and
  targeted cases for each clause;
* the component calls the hook once per site, and the probe keeps the first
  record, the request's surface slot, and the bounded panic/deadline forms.

The C part includes the real header; the source checks read the real files.
No kernel build, display or device operation is involved.
"""
import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

DEVICE = Path(__file__).resolve().parents[1]
IN_TREE = (DEVICE / 'kits' / 'XnuPrelink' / 'native_prelink.py').is_file()
SHARED = DEVICE if IN_TREE else DEVICE.parent / 'UniXNU'
HEADER = SHARED / 'drivers' / 'GopFramebuffer' / 'NativeLegacyRequest.h'
COMPONENT = SHARED / 'drivers' / 'GopFramebuffer' / 'NativeLegacyDisplay.cpp'
PROBE = ((DEVICE / 'kits' / 'gta4l' / 'Gta4lLegacyDisplayProbe.cpp')
         if IN_TREE else (DEVICE / 'package' / 'Gta4lLegacyDisplayProbe.cpp'))

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--header', type=Path, default=HEADER)
parser.add_argument('--component', type=Path, default=COMPONENT)
parser.add_argument('--probe', type=Path, default=PROBE)
parser.add_argument('--require', action='store_true',
                    help='fail instead of only reporting a mismatch')
args = parser.parse_args()

C_SOURCE = r'''
#include <stdio.h>

static unsigned char destination[65536] __attribute__((aligned(64)));
static unsigned char source[65536] __attribute__((aligned(64)));
static unsigned checks, failures;

static void
check(const char *name, int condition)
{
    checks++;
    if (!condition) {
        printf("FAIL %s\n", name);
        failures++;
    }
}

static unsigned
copy_reason(volatile void *dst, uint64_t dst_bytes, uint64_t dst_stride,
    const void *src, uint64_t src_bytes, uint64_t src_stride,
    uint32_t width, uint32_t height)
{
    return native_legacy_copy_reason(dst, dst_bytes, dst_stride, src,
        src_bytes, src_stride, width, height);
}

static void
check_copy(const char *name, volatile void *dst, uint64_t dst_bytes,
    uint64_t dst_stride, const void *src, uint64_t src_bytes,
    uint64_t src_stride, uint32_t width, uint32_t height,
    unsigned expected)
{
    unsigned reason = copy_reason(dst, dst_bytes, dst_stride, src, src_bytes,
        src_stride, width, height);
    int layout = native_legacy_copy_layout(dst, dst_bytes, dst_stride, src,
        src_bytes, src_stride, width, height);

    check(name, (reason == 0) == (layout != 0));
    check(name, (reason & expected) == expected);
    if (expected != 0) {
        check(name, reason != 0);
    }
}

static void
check_fill(const char *name, volatile void *dst, uint64_t dst_bytes,
    uint64_t dst_stride, uint32_t width, uint32_t height, unsigned expected)
{
    unsigned reason = native_legacy_fill_reason(dst, dst_bytes, dst_stride,
        width, height);
    int filled = native_legacy_fill_pixels(dst, dst_bytes, dst_stride,
        width, height, 0xff000000U);

    check(name, (reason == 0) == (filled != 0));
    check(name, (reason & expected) == expected);
    if (expected != 0) {
        check(name, reason != 0);
    }
}

int
main(void)
{
    const uintptr_t top = UINTPTR_MAX;

    /* A valid 4x4 frame: both helpers accept it and the reason is zero. */
    check_copy("copy normal", destination, 64, 16, source, 64, 16, 4, 4, 0);
    check_fill("fill normal", destination, 64, 16, 4, 4, 0);

    /* Target every clause with the other clauses satisfied where possible. */
    check_copy("copy dst null", NULL, 0, 0, source, 64, 16, 4, 4,
        kNativeLegacyCopyDstNull);
    check_copy("copy src null", destination, 64, 16, NULL, 0, 0, 4, 4,
        kNativeLegacyCopySrcNull);
    check_copy("copy dst align", destination + 1, 64, 16, source, 64, 16,
        4, 4, kNativeLegacyCopyDstAlign);
    check_copy("copy dst stride align", destination, 68, 17, source, 64, 16,
        4, 4, kNativeLegacyCopyDstStrideAlign);
    check_copy("copy dst bounds", destination, 60, 16, source, 64, 16, 4, 4,
        kNativeLegacyCopyDstBounds);
    check_copy("copy src bounds", destination, 64, 16, source, 60, 16, 4, 4,
        kNativeLegacyCopySrcBounds);
    check_copy("copy dst wrap", (volatile void *)(top - 31), 64, 16, source,
        64, 16, 4, 4, kNativeLegacyCopyDstWrap);
    check_copy("copy src wrap", destination, 64, 16,
        (const void *)(top - 31), 64, 16, 4, 4, kNativeLegacyCopySrcWrap);

    check_fill("fill dst null", NULL, 0, 0, 4, 4, kNativeLegacyCopyDstNull);
    check_fill("fill dst align", destination + 1, 64, 16, 4, 4,
        kNativeLegacyCopyDstAlign);
    check_fill("fill dst stride align", destination, 68, 17, 4, 4,
        kNativeLegacyCopyDstStrideAlign);
    check_fill("fill dst bounds", destination, 60, 16, 4, 4,
        kNativeLegacyCopyDstBounds);
    check_fill("fill dst wrap", (volatile void *)(top - 31), 64, 16, 4, 4,
        kNativeLegacyCopyDstWrap);

    /* Geometry grid: every accepted combination must agree with the helpers. */
    for (uint32_t width = 1; width <= 8; width++) {
        for (uint32_t height = 1; height <= 8; height++) {
            const uint64_t stride = (uint64_t)width * 4;
            const uint64_t bytes = stride * height;
            unsigned reason;
            int layout;

            reason = copy_reason(destination, bytes, stride, source, bytes,
                stride, width, height);
            layout = native_legacy_copy_layout(destination, bytes, stride,
                source, bytes, stride, width, height);
            check("grid copy", (reason == 0) == (layout != 0));
            reason = native_legacy_fill_reason(destination, bytes, stride,
                width, height);
            layout = native_legacy_fill_pixels(destination, bytes, stride,
                width, height, 0);
            check("grid fill", (reason == 0) == (layout != 0));

            if (layout == 0) {
                continue;
            }
            /* One byte short, one stride short, and an unaligned base must
             * all be refused by both the reason and the helper. */
            check_copy("grid short bytes", destination, bytes - 1, stride,
                source, bytes, stride, width, height,
                kNativeLegacyCopyDstBounds);
            check_copy("grid short stride", destination, bytes, stride - 1,
                source, bytes, stride, width, height,
                kNativeLegacyCopyDstBounds);
            check_copy("grid unaligned", destination + 1, bytes, stride,
                source, bytes, stride, width, height,
                kNativeLegacyCopyDstAlign);
            check_fill("grid short bytes", destination, bytes - 1, stride,
                width, height, kNativeLegacyCopyDstBounds);
            check_fill("grid unaligned", destination + 1, bytes, stride,
                width, height, kNativeLegacyCopyDstAlign);
        }
    }

    if (failures != 0) {
        printf("FAIL %u of %u checks\n", failures, checks);
        return 1;
    }
    printf("PASS %u checks\n", checks);
    return 0;
}
'''


def require(value, message):
    if not value:
        raise SystemExit(message)


def main():
    header = args.header
    component = args.component
    probe = args.probe
    for path in (header, component, probe):
        require(path.is_file(), f'missing input: {path}')
    component_text = component.read_text()
    probe_text = probe.read_text()

    for site in (1, 2, 3):
        require(f'native_legacy_transfer_failed({site},' in component_text,
                f'component lacks the site-{site} failure hook')
    require('native_legacy_copy_reason(' in component_text,
            'component does not report the copy reason')
    require('native_legacy_fill_reason(' in component_text,
            'component does not report the fill reason')
    require(component_text.count('native_legacy_transfer_failed(') == 4,
            'component must declare once and call at three sites')

    for needle in ('native_legacy_transfer_failed(',
                   'native_legacy_failure_summary(',
                   'native_legacy_failure_detail(',
                   'native_legacy_failure_ready',
                   'request)+2624',
                   'gta4l s5z20: cf='):
        require(needle in probe_text, f'probe lacks {needle}')
    require('native_legacy_failure_calls=seen' in probe_text,
            'probe does not count repeated failures')
    require('\\n%s' in probe_text,
            'guard panic does not put the failure record on its own line')
    require('r=%x' in probe_text and 'd=%llx' in probe_text and
            's=%llx' in probe_text,
            'guard summary does not print the exact geometry')

    with tempfile.TemporaryDirectory(prefix='gta4l-transfer-reason-',
                                     dir='/tmp/opencode') as directory:
        work = Path(directory)
        source = work / 'harness.c'
        binary = work / 'harness'
        source.write_text(f'#include "{header}"\n' + C_SOURCE.lstrip())
        compile_result = subprocess.run(
            ['cc', '-std=gnu11', '-O2', '-Wall', '-Wextra', '-Werror',
             str(source), '-o', str(binary)],
            capture_output=True, text=True)
        if compile_result.returncode:
            raise SystemExit(compile_result.stdout + compile_result.stderr)
        run_result = subprocess.run([str(binary)], capture_output=True,
                                    text=True)
        print(run_result.stdout.strip())
        if run_result.returncode:
            raise SystemExit(run_result.stdout + run_result.stderr)


if __name__ == '__main__':
    main()
