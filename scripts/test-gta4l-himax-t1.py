#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Check the T1 Himax touch board wiring without a device.

The gate pins the board.toml arguments and archive line, the kernel patch that
calls the board glue and appends the gta4l t1: line, the staged board glue
(clocks before QUP, ID before any SRAM write, GPIO reset last, HID off), the
build script's firmware hash binding and the report fields. Every pin is
removed once as a control. No kernel, image or device is touched.
"""
import argparse
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BOARD = ROOT / 'board.toml'
PATCH = ROOT / 'patches' / 'xnu' / 'gta4l-himax-touch.patch'
SERIES = ROOT / 'patches' / 'xnu' / 'series'
GLUE = ROOT / 'package' / 'Gta4lHimaxTouch.c'
HEADER = ROOT / 'package' / 'Gta4lHimaxTouch.h'
PROTOCOL = ROOT / 'package' / 'HimaxTddiTouch.c'
BUILD = ROOT / 'scripts' / 'build-gta4l-himax-touch.py'

NEEDLES = [
    ('board-touch', 'board', '"gta4l-touch=1"'),
    ('board-spimode', 'board', '"gta4l-touch-spimode=1"'),
    ('board-hid-off', 'board', '"gta4l-touch-hid=0"'),
    ('board-reset', 'board', '"gta4l-touch-reset=1"'),
    ('board-archive', 'board', '"build-gta4l-himax-touch.py"'),
    ('series-entry', 'series', 'gta4l-himax-touch.patch'),
    ('patch-preflight', 'patch', 'gta4l_himax_preflight();'),
    ('patch-run', 'patch', 'gta4l_himax_start();'),
    ('patch-report', 'patch', 'gta4l_himax_report(out + written,'),
    ('arg-touch', 'header', '#define GTA4L_HIMAX_ARG "gta4l-touch"'),
    ('arg-spimode', 'header', '#define GTA4L_HIMAX_SPIMODE_ARG '
     '"gta4l-touch-spimode"'),
    ('arg-hid', 'header', '#define GTA4L_HIMAX_HID_ARG "gta4l-touch-hid"'),
    ('arg-reset', 'header', '#define GTA4L_HIMAX_RESET_ARG '
     '"gta4l-touch-reset"'),
    ('stage-clock', 'header', '#define GTA4L_HIMAX_STAGE_CLOCK 1u'),
    ('stage-upload', 'header', '#define GTA4L_HIMAX_STAGE_UPLOAD 8u'),
    ('stage-version', 'header', '#define GTA4L_HIMAX_STAGE_VERSION 9u'),
    ('stage-events', 'header', '#define GTA4L_HIMAX_STAGE_EVENTS 10u'),
    ('gcc-vote', 'glue', 'GTA4L_GCC_VOTE_SE0'),
    ('rcg-snapshot', 'glue', 'gta4l_himax.rcg_cfg'),
    ('halt-check', 'glue', 'GTA4L_GCC_HALT_SE0'),
    ('tlmm-qup', 'glue', 'GTA4L_TLMM_CTL_MUX_QUP0'),
    ('tlmm-irq', 'glue', 'GTA4L_TLMM_INTR_ACTIVE_LOW'),
    ('geni-init', 'glue', 'geni_spi_init(&gta4l_spi)'),
    ('geni-clock', 'glue', 'geni_spi_set_clock(&gta4l_spi'),
    ('id-match', 'glue', 'gta4l_himax_id_matches(id)'),
    ('id-83', 'glue', '(id[3] == 0x83u)'),
    ('id-2e', 'glue', '(id[1] == 0x2Eu)'),
    ('upload', 'glue', 'himax_upload(&gta4l_bus, &blob'),
    ('version-read', 'glue', 'gta4l_himax_read_info(&panel, &fw, &cid'),
    ('irq-attach', 'glue', 'armcpu_spi_attach(GTA4L_TLMM_SUMMARY_SPI'),
    ('poll-thread', 'glue', 'kernel_thread_start(gta4l_himax_poll_thread'),
    ('hid-publish', 'glue', 'native_touch_xs[index]'),
    ('hid-report', 'glue', 'gta4l_himax.hid_reports++'),
    ('start-thread', 'glue', 'kernel_thread_start(gta4l_himax_thread'),
    ('start-delay', 'glue', 'IOSleep(60000u);'),
    ('report-stage', 'glue', '"\\ngta4l t1: st=%u/%d id=%02x%02x%02x%02x'),
    ('report-crc', 'glue', 'mc=%08x cc=%08x/%08x'),
    ('report-events', 'glue', 'up=%u ck=%u raw=%u last=%u'),
    ('firmware-hash', 'build', 'bb4ae5973d32dfffa26506aac0f415e457a4daa3'
     'a21eb49da7f6339e9975d286'),
    ('firmware-bytes', 'build', 'FIRMWARE_BYTES = 131072'),
    ('firmware-generated', 'build', 'gta4l_himax_firmware_djn_jdi'),
    ('entry-preflight', 'build', "'gta4l_himax_preflight'"),
    ('entry-run', 'build', "'gta4l_himax_run'"),
    ('main-crc-protocol', 'protocol', 'local.main_crc != 0u'),
]


def load():
    return {
        'board': BOARD.read_text(),
        'series': SERIES.read_text(),
        'patch': PATCH.read_text(),
        'glue': GLUE.read_text(),
        'header': HEADER.read_text(),
        'protocol': PROTOCOL.read_text(),
        'build': BUILD.read_text(),
    }


def structural(texts):
    bad = []
    glue = texts['glue']
    board = tomllib.loads(texts['board'])
    args = board['payload']['kernel_args'] if 'payload' in board else []
    if 'gta4l-touch=1' not in args:
        bad.append('touch-not-in-payload')
    if 'gta4l-touch-hid=0' not in args:
        bad.append('hid-not-off')
    archives = board.get('kernel', {}).get('archives', [])
    if 'build-gta4l-himax-touch.py' not in archives:
        bad.append('archive-not-in-kernel')

    # The clock vote must precede the first QUP access.
    vote = glue.find('gta4l_himax_vote_clocks()')
    qup = glue.find('gta4l_himax_spi_init()')
    if (vote < 0) or (qup < 0) or (vote > qup):
        bad.append('qup-before-clock')

    # The ID gate must precede the blob parse and the upload.
    identify = glue.find('gta4l_himax_identify(&path)')
    blob = glue.find('himax_blob_parse(gta4l_panel->blob')
    upload = glue.find('himax_upload(&gta4l_bus, &blob')
    if (identify < 0) or (blob < 0) or (identify > blob):
        bad.append('blob-before-id')
    if (blob < 0) or (upload < 0) or (blob > upload):
        bad.append('upload-before-blob')
    if 'if (result != HIMAX_OK) {\n\t\tgta4l_himax.error = result;\n' \
            '\t\treturn;\n\t}\n\tgta4l_himax.stage = (path == 0u)' \
            not in glue:
        bad.append('id-not-gated')
    if 'if (gta4l_himax_id_matches(id)) {\n\t\t*path = 0u;' not in glue:
        bad.append('id-no-reset-first')

    # GPIO reset must be the last identification path.
    soft = glue.find('/* Software reset, no GPIO. */')
    gpio = glue.find('/* GPIO pulse last')
    if (soft < 0) or (gpio < 0) or (soft > gpio):
        bad.append('gpio-not-last')
    if '(path == 2u) ? 1 : 0' not in glue:
        bad.append('upload-pin-not-gated')

    # The upload must be refused before any write on a bad main CRC.
    if 'if ((gta4l_himax.main_crc != 0u) ||' not in glue:
        bad.append('main-crc-not-gated')
    if 'himax_upload(&gta4l_bus, &blob, gta4l_cfg' not in glue:
        bad.append('upload-missing')
    if 'himax_reg_write32(bus, HIMAX_ADDR_SYSTEM_RESET' in glue:
        bad.append('board-writes-chip')

    # HID is compiled but off by default.
    if 'static uint32_t gta4l_touch_hid;' not in glue:
        bad.append('hid-default-missing')
    if 'gta4l_touch_hid = 1u;' not in glue:
        bad.append('hid-arg-missing')

    return bad


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--require', action='store_true')
    args = parser.parse_args()
    for path in (BOARD, PATCH, SERIES, GLUE, HEADER, PROTOCOL, BUILD):
        if not path.is_file():
            if args.require:
                raise SystemExit(f'missing input: {path}')
            print('SKIP: missing input ' + str(path))
            return
    texts = load()
    bad = [name for name, key, needle in NEEDLES
           if needle not in texts[key]] + structural(texts)
    if bad:
        raise SystemExit('T1 touch wiring missing: ' + ', '.join(bad))

    for name, key, needle in NEEDLES:
        mutated = dict(texts)
        mutated[key] = texts[key].replace(needle, '')
        hit = [item[0] for item in NEEDLES
               if item[2] not in mutated[item[1]]]
        if name not in hit:
            raise SystemExit(f'{name}: removal was not detected')

    controls = [
        ('gpio-first', 'glue',
         '\t/* Software reset, no GPIO. */\n', ''),
        ('id-not-gated', 'glue',
         '\tif (result != HIMAX_OK) {\n\t\tgta4l_himax.error = result;\n'
         '\t\treturn;\n\t}\n\tgta4l_himax.stage = (path == 0u) ? '
         'GTA4L_HIMAX_STAGE_ID :', '\tif (0) {\n\t}\n\tgta4l_himax.stage = '
         '(path == 0u) ? GTA4L_HIMAX_STAGE_ID :'),
        ('upload-pin-always', 'glue',
         '(path == 2u) ? 1 : 0', '1'),
        ('main-crc-open', 'glue',
         'if ((gta4l_himax.main_crc != 0u) ||', 'if (0 ||'),
        ('hid-on', 'glue',
         'static uint32_t gta4l_touch_hid;',
         'static uint32_t gta4l_touch_hid = 1u;'),
        ('board-arg-dropped', 'board', '"gta4l-touch=1",\n', ''),
    ]
    for name, key, old, new in controls:
        mutated = dict(texts)
        assert old in mutated[key], f'{name}: control anchor missing'
        mutated[key] = mutated[key].replace(old, new, 1)
        if not structural(mutated):
            raise SystemExit(f'{name}: control was not detected')

    print('PASS T1 Himax touch wiring: boot args and archive, kernel calls '
          'and line, clocks before QUP, ID before blob/upload, GPIO reset '
          'last and opt-in, main CRC before any write, HID off, firmware '
          f'hash binding; controls rejected: {len(NEEDLES)} needles + '
          f'{len(controls)} structural')


if __name__ == '__main__':
    main()
