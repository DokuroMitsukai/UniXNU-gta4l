#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Check the Himax HX83102E protocol against the real zero-flash blob.

The harness models the SPI bus registers, the AHB file, both SRAM windows, the
hardware CRC and the report FIFO, then runs the production protocol code from
package/HimaxTddiTouch.c. The scenarios cover the exact framing and ID, the
descriptor/partition parse, the main and config CRCs, refusal before any write
on a bad main CRC, a rejected config CRC, the 56-byte report decode, the
single-window write contract, the 16 x 10 ms detect timing and the ID retry.

The firmware blob is proprietary and stays outside the repository. The test
reads it from the gitignored out/ tree and checks its size and sha256; without
it the test reports SKIP unless --require is given.

Mutation controls recompile the protocol with one safety check removed and
expect the matching scenario to fail. No kernel, image or device is touched.
"""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
PROTOCOL = ROOT / 'package' / 'HimaxTddiTouch.c'
HEADER = ROOT / 'package' / 'HimaxTddiTouch.h'
HARNESS = ROOT / 'scripts' / 'sim-gta4l-himax' / 'harness.c'
FIRMWARE = (ROOT / 'out' / 'gta4l' / 'firmware-hx83102e'
            / 'Himax_firmware_djn_jdi.bin')
FIRMWARE_BYTES = 131072
FIRMWARE_SHA256 = (
    'bb4ae5973d32dfffa26506aac0f415e457a4daa3a21eb49da7f6339e9975d286')

NEEDLES = [
    ('function-select', 'HIMAX_SPI_WRITE 0xF2u'),
    ('function-read', 'HIMAX_SPI_READ 0xF3u'),
    ('id-register', 'HIMAX_ADDR_ICID 0x900000D0u'),
    ('main-crc-check', 'local.main_crc != 0u'),
    ('main-crc-refused', 'return HIMAX_ERR_CRC;'),
    ('config-crc-check', 'crc != local.cfg_crc_sw'),
    ('descriptor-signature', 'data[HIMAX_DESCRIPTOR_MAGIC_BYTE] != '
     'HIMAX_DESCRIPTOR_MAGIC'),
    ('descriptor-checksum', 'if ((sum & 0xFFu) != 0u) {'),
    ('partition-count', 'data[blob->table_offset + 12u]'),
    ('descriptor-table-map', 'case HIMAX_MAP_TP_CONFIG:'),
    ('descriptor-cid-map', 'case HIMAX_MAP_FW_CID:'),
    ('descriptor-fw-map', 'case HIMAX_MAP_FW_VER:'),
    ('event-checksum', 'if ((sum & 0xFFu) != 0u) {'),
    ('event-count', 'raw[HIMAX_POINT_CNT_POS] == 0xFFu'),
    ('event-big-endian', '((uint16_t)raw[index * 4u] << 8)'),
    ('hw-crc-command', 'HIMAX_RELOAD_CMD_CRC | ((len / 4u) & 0xFFFFu)'),
    ('active-reload', 'HIMAX_DATA_ACTIVE_RELOAD'),
    ('reload-done-wait', 'value == HIMAX_RELOAD_DONE'),
    ('safe-mode-password', 'HIMAX_PSW_LB_SAFE'),
]


def load():
    return {
        'protocol': PROTOCOL.read_text(),
        'header': HEADER.read_text(),
    }


def structural(texts):
    bad = []
    protocol = texts['protocol']

    upload = protocol.find('himax_upload(')
    if upload < 0:
        bad.append('upload-missing')
        return bad
    body = protocol[upload:]
    crc = body.find('local.main_crc != 0u')
    reset = body.find('HIMAX_ADDR_SYSTEM_RESET')
    if (crc < 0) or (reset < 0) or (crc > reset):
        bad.append('write-before-main-crc')
    first_write = body.find('himax_reg_write32(')
    if (first_write < 0) or ('HIMAX_ADDR_SYSTEM_RESET' not in
                             body[first_write:first_write + 120]):
        bad.append('reset-not-first')
    cfg = body.find('crc != local.cfg_crc_sw')
    reload = body.find('himax_sense_on(bus)')
    if (cfg < 0) or (reload < 0) or (cfg > reload):
        bad.append('reload-before-config-crc')
    if 'himax_blob_build_cfg(blob, cfg_buffer, cfg_size' not in body:
        bad.append('config-not-built')
    if 'himax_safe_mode(bus, &e_timing, allow_pin_reset)' not in body:
        bad.append('safe-mode-missing')
    sense = protocol.find('himax_sense_on(')
    sense_body = protocol[sense:]
    if (sense < 0) or ('himax_reload_active(bus)' not in sense_body):
        bad.append('sense-on-without-reload')

    parse = protocol.find('himax_blob_parse(')
    parse_body = protocol[parse:]
    sig = parse_body.find('data[HIMAX_DESCRIPTOR_MAGIC_BYTE] !=')
    table = parse_body.find('data[blob->table_offset + 12u]')
    if (sig < 0) or (table < 0) or (sig > table):
        bad.append('table-before-signature')
    if 'himax_crc32c(blob->data + blob->part[0].offset' not in parse_body:
        bad.append('main-crc-not-computed')

    decode = protocol.find('himax_event_decode(')
    decode_body = protocol[decode:]
    sum_at = decode_body.find('if ((sum & 0xFFu) != 0u) {')
    count_at = decode_body.find('event->count = count;')
    if (sum_at < 0) or (count_at < 0) or (sum_at > count_at):
        bad.append('count-before-checksum')
    return bad


def sha256(path):
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b''):
            digest.update(chunk)
    return digest.hexdigest()


def compile_harness(compiler, protocol, target):
    command = [compiler, '-std=c99', '-Wall', '-Wextra', '-Werror',
               '-I', str(ROOT / 'package'), str(HARNESS), str(protocol),
               '-o', str(target)]
    built = subprocess.run(command, text=True, capture_output=True)
    if built.returncode != 0:
        raise SystemExit('harness build failed:\n' + built.stdout +
                         built.stderr)


def run_harness(binary, blob, scenario=None):
    command = [str(binary), str(blob)]
    if scenario is not None:
        command.append(scenario)
    return subprocess.run(command, text=True, capture_output=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--require', action='store_true')
    args = parser.parse_args()
    if not FIRMWARE.is_file():
        if args.require:
            raise SystemExit(f'missing firmware: {FIRMWARE}')
        print('SKIP: missing firmware ' + str(FIRMWARE))
        return 0
    if FIRMWARE.stat().st_size != FIRMWARE_BYTES:
        raise SystemExit('firmware size mismatch')
    if sha256(FIRMWARE) != FIRMWARE_SHA256:
        raise SystemExit('firmware sha256 mismatch')

    texts = load()
    bad = [name for name, needle in NEEDLES
           if needle not in texts['protocol'] + texts['header']]
    bad += structural(texts)
    if bad:
        raise SystemExit('Himax protocol wiring missing: ' + ', '.join(bad))

    compiler = shutil.which('gcc') or shutil.which('clang')
    if not compiler:
        print('SKIP: no C compiler on PATH')
        return 0
    with tempfile.TemporaryDirectory(prefix='gta4l-himax-',
                                     dir='/tmp/opencode') as raw:
        temp = Path(raw)
        binary = temp / 'himax-harness'
        compile_harness(compiler, PROTOCOL, binary)
        run = run_harness(binary, FIRMWARE)
        if run.returncode != 0:
            raise SystemExit('protocol scenarios failed:\n' + run.stdout +
                             run.stderr)
        passes = run.stdout.count('PASS ')
        if passes != 12:
            raise SystemExit(f'expected 12 scenario PASS lines, got {passes}')
        print('PASS Himax protocol: framing/ID, single-window safe mode, '
              '16 x 10 ms detect timing, CONTI/INCR4 readbacks, ID retry, '
              'blob parse, main and config CRC, refusal before writes, bad '
              'config CRC, event decode and FIFO')

        mutations = [
            ('main-crc-gate-dropped',
             [('\tif (local.main_crc != 0u) {\n'
               '\t\t*result = local;\n'
               '\t\treturn HIMAX_ERR_CRC;\n'
               '\t}\n', '')],
             'bad main CRC refused before writes'),
            ('descriptor-checksum-dropped',
             [('\t\tif ((sum & 0xFFu) != 0u) {\n'
               '\t\t\treturn HIMAX_ERR_BLOB;\n'
               '\t\t}\n', '')],
             'blob parse and CRC'),
            ('event-checksum-dropped',
             [('\tif ((sum & 0xFFu) != 0u) {\n'
               '\t\treturn HIMAX_ERR_CRC;\n'
               '\t}\n'
               '\tevent->raw = (uint8_t)(raw[HIMAX_POINT_CNT_POS] >> 4);\n'
               '\tif (raw[HIMAX_POINT_CNT_POS] == 0xFFu) {',
               '\tif (0) {\n'
               '\t\treturn HIMAX_ERR_CRC;\n'
               '\t}\n'
               '\tevent->raw = (uint8_t)(raw[HIMAX_POINT_CNT_POS] >> 4);\n'
               '\tif (raw[HIMAX_POINT_CNT_POS] == 0xFFu) {')],
             'event decode'),
            ('config-crc-gate-dropped',
             [('\tif (crc != local.cfg_crc_sw) {\n'
               '\t\t*result = local;\n'
               '\t\treturn HIMAX_ERR_CRC;\n'
               '\t}\n', '')],
             'bad config CRC rejected'),
        ]
        for name, replacements, expected in mutations:
            mutated = texts['protocol']
            for old, new in replacements:
                assert mutated.count(old) == 1, (
                    f'{name}: anchor count {mutated.count(old)}')
                mutated = mutated.replace(old, new)
            mutated_path = temp / f'{name}.c'
            mutated_path.write_text(mutated)
            mutated_binary = temp / f'{name}-harness'
            compile_harness(compiler, mutated_path, mutated_binary)
            result = run_harness(mutated_binary, FIRMWARE)
            assert result.returncode != 0, (
                f'{name}: mutation was accepted')
            assert 'FAIL' in result.stdout, (
                f'{name}: no failing scenario:\n' + result.stdout)
            print(f'PASS mutation {name} rejected')

    print('PASS Himax protocol gate')


if __name__ == '__main__':
    main()
