#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Static host regression test for the S5z2 display/AKS diagnostics.

This is a source-level test: it does not execute the probe, open a display or
publish AppleKeyStore.  It checks the properties that matter for the next
hardware rung:

* the corrected presence fields compare the 0/1 process lookup result;
* the summary retains the pre-swap observations (client failures, selector
  calls/errors, AKS failures and per-selector attribution) without capturing
  key material or raw pointers;
* selectors 4/5/6/72 are always named, failures precede successes, and AKS
  reports untracked callers plus the last selector-10/31 failing caller;
* the stable display detail (pw=/pm=, zero-call clients, the transfer triple
  and client in-flight counts) is gone, while a real transfer is still
  reported.

The test also rejects the old always-true ``>= 0`` presence comparison, a
missing guaranteed swap selector, a missing AKS untracked counter, missing
selector-31 attribution, the first-other-only trap bucket, a raw
object-pointer print and the removed stable fields.
"""
import argparse
import ast
from pathlib import Path
import re
import sys

DEVICE = Path(__file__).resolve().parents[1]
# The summary is read from the applied kernel source, not an old patch file.
APPLIED = DEVICE.parent / 'UniXNU/out/gta4l/ipados-17.7.11-21H461/gta4l/tree/.cache/xnu-work'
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
        'last_fail_selector': 'last returned failure selector',
        'F%u/%03x': 'first failure print',
        'L%u/%03x': 'last failure print',
        'h=': 'selector histogram',
        '",%u:%u/%u"': 'trimmed selector histogram',
        'static const uint32_t guaranteed[]={4,5,6,72};':
            'guaranteed swap selectors',
        'failureCount': 'failure-first selector ordering',
        'otherActive': 'bounded selector omission count',
        'c=%u/%u n=%u': 'client open summary',
        'no-client': 'empty-client marker',
        'if(!client->calls&&!client->fails)continue;':
            'zero-call client omission',
        'x%x/%llu/%u': 'conditional transfer detail',
        'native_legacy_transfer_bytes||native_legacy_retirement_calls':
            'transfer-detail guard',
    }
    for needle, why in required.items():
        require(needle in text, f'probe lacks {why}: {needle}')
    for banned in ('obj=%llx', 'nub=%llx', 'gop=%llx', 'pw=%u/%u',
                   'pm=%x/%x', 'object+5836', 'object+5840'):
        require(banned not in text,
                f'probe still prints a removed field: {banned}')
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
        'AksSelectorFail': 'bounded per-selector failure record',
        'aks_selector_fail_slot': 'selector-10/31 routing',
        'attributed[] = {10, 31}': 'attributed selector set',
        'f%u=%u:%.8s/%u/%x': 'per-selector failing caller summary',
        'aks_untracked_errors': 'untracked caller errors',
        'u=%u/%u/%u': 'untracked caller summary',
        'native_keyevents_open_refused': 'gate-refused open counter',
        'native_aks_calls': 'call counter',
    }
    for needle, why in required.items():
        require(needle in text, f'key probe lacks {why}: {needle}')
    for banned in ('sel=', ' err=', ' p=%d:%.8s'):
        require(banned not in text,
                f'key probe still prints a removed field: {banned}')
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



def joined_literals(patch):
    return patch.replace('"\n\t    "', '').replace('"\n\t\t    "', '')


def check_format(patch):
    """Return only for the S5z15 label, order and bounded tail."""
    patch = joined_literals(patch)
    require(any(l in patch for l in ('gta4l s5z15:', 'gta4l s5z16:',
                                          'gta4l s5z17:', 'gta4l s5z19:',
                                          'gta4l s5z20:', 'gta4l s5z21:', 'gta4l s5z22:',
                                          'gta4l s5z24:', 'gta4l s5z25:', 'gta4l s5z26:')),
            'panic label is not s5z15-s5z26')
    require('char dsp[608]' in patch and 'char pres[96]' in patch,
            'display/presence buffer caps changed')
    require('cap > 176' in patch and 'cap - 176' in patch,
            'AKS reserve changed')
    require('m1=%s' in patch, 'post-ready wait sample is missing')
    require('w=%s,%u/%d/%c' in patch,
            'special-reply detail or backboardd wait is missing')
    require('abn4=%s lc=%s/%s lw=%s/%s lo=%s tramp=%llu ln=%s ls=%s bs=%s tl=%s sbo=%s brk=%s' in patch,
            'fixed tail is not before the trap record')
    require('s2=%s j=%llu' in patch,
            'signal/jetsam fields are missing')
    return True


def test_sample_tail():
    source = read(DEVICE / 'scripts/check-gta4l-legacy-display.py')
    function = next(node for node in ast.parse(source).body
                    if isinstance(node, ast.FunctionDef) and
                    node.name == 'has_sample_tail')
    namespace = {}
    exec(compile(ast.Module(body=[function], type_ignores=[]),
                 '<display-summary-check>', 'exec'), namespace)
    check = namespace['has_sample_tail']
    fields = b'm1=%s tramp=%llu ln=%s ls=%s bs=%s tl=%s sbo=%s brk=%s'
    for label in (b'gta4l s5z6:', b'gta4l s5z7:', b'gta4l s5z8:',
                  b'gta4l s5z9:', b'gta4l s5z10:', b'gta4l s5z11:', b'gta4l s5z12:',
                  b'gta4l s5z13:', b'gta4l s5z14:', b'gta4l s5z15:', b'gta4l s5z16:',
                  b'gta4l s5z17:', b'gta4l s5z19:', b'gta4l s5z20:', b'gta4l s5z21:', b'gta4l s5z22:', b'gta4l s5z24:', b'gta4l s5z25:', b'gta4l s5z26:'):
        valid = label + fields
        require(check(valid), 'known sample/tail label rejected')
        for field in (b'm1=%s ', b'tramp=%llu ln=%s ls=%s bs=%s tl=%s sbo=%s brk=%s'):
            require(not check(valid.replace(field, b'')),
                    'missing sample/tail field accepted')
    for label in (b'', b'gta4l s5z:', b'gta4l s5za:', b'gta4l s5z100:',
                  b'gta4l s5z110:', b'gta4l s5z120:', b'gta4l s5z130:', b'gta4l s5z140:',
                  b'gta4l s5z150:', b'gta4l s5z160:', b'gta4l s5z170:', b'gta4l s5z190:'):
        require(not check(label + fields), 'unknown sample/tail label accepted')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=APPLIED,
                        help='prepared XNU tree whose kern_exec.c carries the summary')
    parser.add_argument('--trap-patch', type=Path, default=TRAP_PATCH)
    parser.add_argument('--probe', type=Path, default=PROBE)
    parser.add_argument('--key-probe', type=Path, default=KEY_PROBE)
    parser.add_argument('--component', type=Path, default=COMPONENT)
    args = parser.parse_args()

    patch = read(args.source / 'bsd/kern/kern_exec.c') + read(args.source / 'bsd/kern/bsd_init.c')
    trap_patch = read(args.trap_patch)
    probe = read(args.probe)
    key_probe = read(args.key_probe)
    component = read(args.component)

    check_format(patch)
    test_sample_tail()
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
        check_format(patch.replace('m1=%s ', '', 1))
    except SystemExit:
        pass
    else:
        raise SystemExit('missing post-ready sample negative control was '
                         'not rejected')
    try:
        check_format(joined_literals(patch).replace(
            'abn4=%s lc=%s/%s lw=%s/%s lo=%s tramp=%llu ln=%s ls=%s bs=%s tl=%s sbo=%s brk=%s',
            'brk=%s abn4=%s lc=%s/%s lw=%s/%s lo=%s tramp=%llu ln=%s ls=%s bs=%s tl=%s sbo=%s', 1))
    except SystemExit:
        pass
    else:
        raise SystemExit('trap-record-order negative control was not '
                         'rejected')
    try:
        check_key_probe(key_probe.replace('f%u=%u:%.8s/%u/%x',
                                          'f%u=%u/%u', 1))
    except SystemExit:
        pass
    else:
        raise SystemExit('AKS attribution negative control was not rejected')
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
        check_probe(probe + ' pw=%u/%u')
    except SystemExit:
        pass
    else:
        raise SystemExit('removed power-field negative control was not '
                         'rejected')
    try:
        check_key_probe(key_probe + ' sel=7:1/0')
    except SystemExit:
        pass
    else:
        raise SystemExit('removed AKS selector-list negative control was not '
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

    print('PASS: S5z2 diagnostics retain presence, guaranteed selectors '
          '4/5/6/72, client failures, selector calls/errors, AKS '
          'selector-10/31 failing-caller attribution, untracked totals and '
          'the all-other-process trap count; stable fields and negative '
          'controls rejected')
    return 0


if __name__ == '__main__':
    sys.exit(main())
