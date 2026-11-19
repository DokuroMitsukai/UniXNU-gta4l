#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Static host regression test for the S5w display/AKS diagnostics.

This is a source-level test: it does not execute the probe, open a display or
publish AppleKeyStore.  It checks the two properties that matter for the next
hardware rung:

* the corrected presence fields compare the 0/1 process lookup result;
* the summary retains the pre-swap observations (client failures, in-flight
  calls, power/block arguments, AKS failures and per-process attribution)
  without capturing key material or raw pointers;
* selectors 4/5/6/72 are always named, failures precede successes, and AKS
  reports untracked callers plus the last selector-10/31 failing caller.

The test also rejects the old always-true ``>= 0`` presence comparison, a
missing guaranteed swap selector, a missing AKS untracked counter, missing
selector-31 attribution, the first-other-only trap bucket and a raw
object-pointer print.  Those negative controls prove the checks are not
vacuous.
"""
import argparse
from pathlib import Path
import re
import sys

DEVICE = Path(__file__).resolve().parents[1]
PATCH = DEVICE / 'patches/xnu/gta4l-legacy-display-panic.patch'
TRAP_PATCH = DEVICE / 'patches/xnu/gta4l-owner-root-panic2.patch'
PROBE = DEVICE / 'package/Gta4lLegacyDisplayProbe.cpp'
KEY_PROBE = DEVICE / 'package/Gta4lKeyStoreProbe.cpp'
COMPONENT = (DEVICE.parent / 'UniXNU/drivers/AppleKeyStoreState'
             / 'NativeKeyStoreEvents.cpp')


def require(value, message):
    if not value:
        raise SystemExit(message)


def read(path):
    require(path.is_file(), f'missing input: {path}')
    return path.read_text()


def check_presence(text):
    """Return True only for the corrected 0/1 comparisons."""
    require('gta4l_proc_named("chronod") >= 0' not in text,
            'presence still uses the always-true >= 0 comparison')
    for name in ('chronod', 'liveactivitiesd', 'contextstored', 'locationd',
                 'identityservicesd', 'keybagd'):
        require(f'gta4l_proc_named("{name}") != 0' in text,
                f'presence does not compare {name} against zero')
    require('pres=' in text and 'wait=' not in text,
            'presence field is not named pres')
    return True


def check_probe(text):
    required = {
        'selector_entered[kSelectors]': 'per-selector entry counter',
        'selector_returned[kSelectors]': 'per-selector return counter',
        'statInflight': 'in-flight computation',
        'last_fail_selector': 'last returned failure selector',
        'F%u/%03x': 'first failure print',
        'L%u/%03x': 'last failure print',
        'native_legacy_power_calls': 'power request count',
        'native_legacy_power_ordinal': 'power request ordinal',
        'native_legacy_block_key': 'block request key',
        'native_legacy_block_index': 'block request index',
        'native_legacy_block_scalar_count': 'block scalar count',
        'native_legacy_block_out_size': 'block output size',
        'object+5836': 'requested state word',
        'object+5840': 'powered state word',
        'reg_overflow': 'notification registration overflow',
        'reg=%u': 'notification registration summary',
        'h=': 'selector histogram',
        'static const uint32_t guaranteed[]={4,5,6,72};':
            'guaranteed swap selectors',
        'failureCount': 'failure-first selector ordering',
        'otherActive': 'bounded selector omission count',
        'pw=%u/%u': 'power request field',
        'pm=%x/%x': 'power-state field',
        'blk=%llx/%llx': 'block request field',
        'c=%u/%u n=%u': 'client open summary',
        'no-client': 'empty-client marker',
    }
    for needle, why in required.items():
        require(needle in text, f'probe lacks {why}: {needle}')
    for banned in ('obj=%llx', 'nub=%llx', 'gop=%llx'):
        require(banned not in text,
                f'probe still prints a raw pointer: {banned}')
    # AKS/display data must not capture key material or whole user buffers.
    for banned in ('scalarInput[0] == 0', 'structureInput', 'keybag',
                   'passcode', 'secret'):
        require(banned not in text,
                f'probe unexpectedly handles sensitive data: {banned}')
    return True


def check_key_probe(text):
    required = {
        'AKS_PROC_MAX': 'bounded process table',
        'aks_read_identity': 'current-process identity lookup',
        'aks_proc_for': 'bounded process attribution',
        'proc_best_name': 'process name lookup',
        'aks_selector_errors': 'failed selector table',
        'err=': 'failed selector summary',
        'AksSelectorFail': 'bounded per-selector failure record',
        'aks_selector_fail_slot': 'selector-10/31 routing',
        'attributed[] = {10, 31}': 'attributed selector set',
        'f%u=%u:%.8s/%u/%x': 'per-selector failing caller summary',
        'p=%d:%.8s:%u/%u/%u': 'top failing process summary',
        'aks_untracked_errors': 'untracked caller errors',
        'u=%u/%u/%u': 'untracked caller summary',
        'native_keyevents_open_refused': 'gate-refused open counter',
        'native_aks_calls': 'call counter',
    }
    for needle, why in required.items():
        require(needle in text, f'key probe lacks {why}: {needle}')
    # No secret capture in the board probe; the component owns the only
    # external-method implementation and keeps key operations refused.
    for banned in ('scalarInput', 'structureInput'):
        require(banned not in text,
                f'key probe unexpectedly captures method arguments: {banned}')
    return True


def check_component(text):
    """The exact component must keep selector 10 (key wrapping) refused."""
    require(not re.search(r'case 10\s*:', text),
            'AppleKeyStoreState now claims selector 10 success')
    for selector in (0, 4, 5, 9, 12, 13, 26, 27, 55, 101, 102):
        require(re.search(rf'case {selector}\b', text),
                f'AppleKeyStoreState lost selector {selector} bookkeeping')
    require('kAksUnsupported' in text and '0xe00002c7' in text,
            'AppleKeyStoreState lost its unsupported default')
    return True


def check_trap(patch):
    """The first-other bucket must count every later other-process trap."""
    require('else if (!gta4l_brk_other.used)' not in patch,
            'other-process trap bucket still ignores later traps')
    require(patch.count('gta4l_note_brk_site(&gta4l_brk_other') == 1,
            'other-process trap bucket is missing or duplicated')
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--patch', type=Path, default=PATCH)
    parser.add_argument('--trap-patch', type=Path, default=TRAP_PATCH)
    parser.add_argument('--probe', type=Path, default=PROBE)
    parser.add_argument('--key-probe', type=Path, default=KEY_PROBE)
    parser.add_argument('--component', type=Path, default=COMPONENT)
    args = parser.parse_args()

    patch = read(args.patch)
    trap_patch = read(args.trap_patch)
    probe = read(args.probe)
    key_probe = read(args.key_probe)
    component = read(args.component)

    require('gta4l s5w:' in patch, 'panic label is not s5w')
    require('char dsp[608]' in patch and 'char pres[96]' in patch,
            'display/presence buffer caps changed')
    require('cap > 176' in patch and 'cap - 176' in patch,
            'AKS reserve changed')
    require('dsp=%s pres=%s brk=%s' in patch,
            'display/presence/brk field order changed')
    check_presence(patch)
    check_probe(probe)
    check_key_probe(key_probe)
    check_component(component)
    check_trap(trap_patch)

    # Negative controls: each mutation must be rejected by the corresponding
    # check.  They run on strings only; no source file is modified.
    try:
        check_presence(patch.replace('gta4l_proc_named("chronod") != 0',
                                     'gta4l_proc_named("chronod") >= 0', 1))
    except SystemExit:
        pass
    else:
        raise SystemExit('presence negative control was not rejected')
    try:
        check_key_probe(key_probe.replace(' err=', ' errors=', 1))
    except SystemExit:
        pass
    else:
        raise SystemExit('AKS failure-list negative control was not rejected')
    try:
        check_probe(probe.replace('" c=%u/%u n=%u"',
                                  '" c=%u/%u n=%u obj=%llx"', 1))
    except SystemExit:
        pass
    else:
        raise SystemExit('raw-pointer negative control was not rejected')
    try:
        check_probe(probe.replace('{4,5,6,72}', '{4,5,6}', 1))
    except SystemExit:
        pass
    else:
        raise SystemExit('guaranteed-swap-selector negative control was not '
                         'rejected')
    try:
        check_key_probe(key_probe.replace(' u=%u/%u/%u', '', 1))
    except SystemExit:
        pass
    else:
        raise SystemExit('AKS untracked-counter negative control was not '
                         'rejected')
    try:
        check_key_probe(key_probe.replace('attributed[] = {10, 31}',
                                          'attributed[] = {10}', 1))
    except SystemExit:
        pass
    else:
        raise SystemExit('AKS selector-31 attribution negative control was '
                         'not rejected')
    try:
        check_trap(trap_patch.replace(
            'gta4l_note_brk_site(&gta4l_brk_other',
            'gta4l_note_brk_site(&gta4l_brk_missing', 1))
    except SystemExit:
        pass
    else:
        raise SystemExit('other-process trap-counter negative control was '
                         'not rejected')

    print('PASS: S5w diagnostics retain presence, guaranteed selectors '
          '4/5/6/72, client failures, in-flight calls, power/block arguments, '
          'AKS selector-10/31 failing-caller attribution, untracked totals and '
          'the all-other-process trap count; negative controls rejected')
    return 0


if __name__ == '__main__':
    sys.exit(main())
