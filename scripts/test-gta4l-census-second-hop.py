#!/usr/bin/env python3
"""Compile the unselected second-hop patch on isolated prepared XNU source."""
import argparse
import importlib.util
import os
from pathlib import Path
import runpy
import shlex
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    'owner_seam', ROOT / 'scripts/test-gta4l-census-owner.py')
owner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(owner)

EXTRA = r'''
static void reset(void) {
    setup(); fake_total = 1; fake_count = 1; fake_mix = false;
}
static void reuse_peer(void) { ++procs[3].version; }
static void lose_peer(void) { missing = true; }
static void lose_peer_task(void) { procs[3].task = NULL; }
int main(void) {
    CHECK(owner_tests() == 0);
    char output[48];
    reset();
    CHECK(gta4l_task_census_second(100, 9, output, sizeof(output)) == 1);
    CHECK(!strcmp(output, "61:mcm-s>1:1/0/0/0 r=2:61:mcm-s"));
    CHECK(enumerations == 2); balanced();
    reset(); fake_count = 32; fake_total = 64;
    CHECK(gta4l_task_census_second(100, 9, output, sizeof(output)) == 1);
    CHECK(strstr(output, ">64:32/0/0/0+") != NULL);
    CHECK(enumerations == 2); balanced();
    reset(); fake_count = 0; fake_total = 0;
    CHECK(gta4l_task_census_second(100, 9, output, sizeof(output)) == 1);
    CHECK(!strchr(output, '>') && enumerations == 2); balanced();
    reset();
    strlcpy(procs[3].p_name, "containermanagerd", sizeof(procs[3].p_name));
    CHECK(gta4l_task_census_second(100, 9, output, sizeof(output)) == 1);
    CHECK(!strcmp(output, "61:mcm-u>1:1/0/0/0 r=2:61:mcm-u"));
    CHECK(enumerations == 2); balanced();
    reset(); on_deallocate = reuse_peer;
    CHECK(gta4l_task_census_second(100, 9, output, sizeof(output)) == 0);
    CHECK(!output[0] && enumerations == 1); balanced();
    reset(); on_deallocate = lose_peer;
    CHECK(gta4l_task_census_second(100, 9, output, sizeof(output)) == 0);
    CHECK(!output[0] && enumerations == 1); balanced();
    reset(); on_deallocate = lose_peer_task;
    CHECK(gta4l_task_census_second(100, 9, output, sizeof(output)) == 0);
    CHECK(!output[0] && enumerations == 1); balanced();
    reset(); on_deallocate = interleave;
    CHECK(gta4l_task_census_second(100, 9, output, sizeof(output)) == 1);
    CHECK(!strcmp(output, "61:mcm-s>1:1/0/0/0 r=2:61:mcm-s"));
    CHECK(nested_pid == 61 && nested_version == 10 && enumerations == 2);
    balanced();
    reset();
    CHECK(gta4l_task_census_second(100, 99, output, sizeof(output)) == 0);
    CHECK(!output[0] && enumerations == 0); balanced();
    reset(); procs[2].task = NULL;
    CHECK(gta4l_task_census_second(100, 9, output, sizeof(output)) == 0);
    CHECK(!output[0] && enumerations == 0); balanced();
    reset();
    strlcpy(procs[3].p_name, "containermanagerd_extra", sizeof(procs[3].p_name));
    CHECK(gta4l_task_census_second(100, 9, output, sizeof(output)) == 1);
    CHECK(!strchr(output, '>') && enumerations == 2); balanced();
    reset(); kqueues[2].kq_p = &procs[2];
    strlcpy(procs[2].p_name, "containermanagerd", sizeof(procs[2].p_name));
    CHECK(gta4l_task_census_second(100, 9, output, sizeof(output)) == 1);
    CHECK(!strchr(output, '>') && enumerations == 2); balanced();
    reset(); procs[2].pid = 1;
    CHECK(gta4l_task_census_second(1, 9, output, sizeof(output)) == 0);
    CHECK(!output[0] && enumerations == 0); balanced();
    reset();
    CHECK(gta4l_task_census_second(100, 9, output, 47) == 0);
    CHECK(!output[0] && enumerations == 0); balanced();
    output[0] = 'X';
    CHECK(gta4l_task_census_second(100, 9, output, 0) == 0);
    CHECK(output[0] == 'X');
    CHECK(gta4l_task_census_second(100, 9, NULL, 48) == 0); balanced();
    reset(); missing = true;
    CHECK(gta4l_task_census_second(100, 9, output, sizeof(output)) == 0);
    CHECK(!output[0] && enumerations == 0); balanced();
    reset(); fake_total = UINT32_MAX;
    CHECK(gta4l_task_census_second(100, 9, output, sizeof(output)) == 0);
    CHECK(!output[0] && enumerations == 2); balanced();
    reset(); fake_total = UINT32_MAX; fake_count = 32; fake_mix = true;
    struct test_service_label service_label = {"abcdefghijklmno"};
    ports[2].ip_sync_link_state = PORT_SYNC_LINK_PORT;
    ports[2].ip_sync_inheritor_port = &ports[1];
    ports[1].ip_service_port = true; ports[1].ip_splabel = &service_label;
    ports[0].ip_specialreply = false;
    queues[1].type = WQT_PORT_SET; threads[3].state = 0;
    CHECK(gta4l_task_census_second(100, 9, output, sizeof(output)) == 0);
    CHECK(!output[0] && enumerations == 2); balanced();
    return 0;
}
'''


def check_budget():
    # Total may exceed 32; the four categories partition at most 32 samples.
    # ip_sync_link_state is a three-bit field, so its printed value is 0..7.
    maximum = 0
    for special in range(33):
        for port in range(33 - special):
            for pset in range(33 - special - port):
                for other in range(33 - special - port - pset):
                    text = f'4294967295:{special}/{port}/{pset}/{other}+'
                    if special:
                        text += ' r=7:abcdefghijklmno'
                    maximum = max(maximum, len(text))
    assert maximum <= 42, maximum
    path = ROOT / 'scripts/test-gta4l-panic-bound.py'
    argv = sys.argv
    sys.argv = [str(path)]
    try:
        bounds = runpy.run_path(str(path), run_name='budget')
    finally:
        sys.argv = argv
    fixed = bounds['S5Z_FIXTURE'].split(' brk=', 1)[0]
    old = '32:32/32/32/32+ r=5:99999:abcdef'
    assert fixed.count(old) == 2
    fixed = fixed.replace('l0=' + old, 'l0=' + 'X' * maximum)
    fixed = fixed.replace('l=' + old, 'l=' + 'X' * 40)
    assert len(fixed) < 1000, len(fixed)
    print(f'PASS first census <={maximum}, final <=40 bytes; '
          f'fixed panic prefix {len(fixed)}/1000')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=owner.SOURCE)
    parser.add_argument('--require', action='store_true',
                        help='require the patch in candidate source; never self-apply it')
    args = parser.parse_args()
    original_main = owner.MAIN
    owner.MAIN = original_main.replace('int main(void)', 'int owner_tests(void)', 1) + EXTRA
    owner.PRELUDE = owner.PRELUDE.replace(
        'static unsigned int enumerations;',
        'static unsigned int enumerations;\n'
        'static unsigned int fake_total = 1, fake_count = 1;\n'
        'static bool fake_mix;')
    owner.PRELUDE = owner.PRELUDE.replace(
        '#define CONFIG_SERVICE_PORT_INFO 0', '#define CONFIG_SERVICE_PORT_INFO 1')
    owner.PRELUDE = owner.PRELUDE.replace(
        '#define PORT_SYNC_LINK_PORT 3', '#define PORT_SYNC_LINK_PORT 1')
    owner.PRELUDE += (
        '\n#define MACH_SERVICE_PORT_INFO_STRING_NAME_MAX_BUF_LEN 255\n'
        'struct test_service_label { const char *ispl_service_name; };\n'
        'typedef struct test_service_label *ipc_service_port_label_t;\n')
    owner.PRELUDE = owner.PRELUDE.replace(
        '++enumerations; *total = 1; out[0] = task->thread;\n'
        '    thread_reference(out[0]); return 1;',
        '++enumerations; *total = fake_total;\n'
        '    CHECK(fake_count <= max);\n'
        '    for (unsigned i = 0; i < fake_count; ++i) {\n'
        '        out[i] = fake_mix ? &threads[i < 10 ? 2 : '
        '(i < 20 ? 0 : (i < 30 ? 1 : 3))] : task->thread;\n'
        '        thread_reference(out[i]);\n'
        '    }\n'
        '    return fake_count;')
    compiler = shlex.split(os.environ.get('CC', 'cc'))
    with tempfile.TemporaryDirectory(prefix='gta4l-second-hop-') as directory:
        work = Path(directory)
        source = work / 'source'
        for name in ('bsd/kern/kern_exec.c', 'bsd/kern/kern_event.c',
                     'osfmk/kern/thread.c'):
            target = source / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(args.source / name, target)
        execute = source / 'bsd/kern/kern_exec.c'
        if 'gta4l_task_census_second(int pid' not in execute.read_text():
            if args.require:
                raise SystemExit('candidate source lacks the second-hop helper')
            patch = ROOT / 'patches/xnu/gta4l-census-second-hop.patch'
            subprocess.run(['git', 'apply', '--check', str(patch)], cwd=source, check=True)
            subprocess.run(['git', 'apply', str(patch)], cwd=source, check=True)
        text = execute.read_text()
        assert 'gta4l_task_census_second(sb_owner_pid, sb_owner_version, census,' in text
        assert 'gta4l_task_census(gta4l_first_sample.sb_owner_pid,' in text
        parts = owner.bodies(source)
        parts.append(owner.function(text, 'gta4l_task_census_second(int pid', 'static int'))
        result = owner.run(compiler, work, 'positive', parts)
        if result.returncode:
            raise SystemExit(result.stdout + result.stderr)
        controls = (
            ('origin-reuse', 'proc_pidversion(p) != version', '0'),
            ('missing-release', 'thread_deallocate(threads[i]);', '(void)threads[i];'),
            ('lost-generation', 'next_version = generation;', 'next_version = 0;'),
            ('self-cycle', '(peer != pid)', '1'),
            ('impostor-name', 'if (strcmp(service, expected) == 0)', 'if (service[0])'),
            ('recursive-hop',
             'gta4l_task_census(next_pid, next_version, second, sizeof(second))',
             '(next_pid != pid ? gta4l_task_census_second(next_pid, next_version, '
             'second, sizeof(second)) : gta4l_task_census(next_pid, next_version, '
             'second, sizeof(second)))'),
            ('small-buffer', '(size < 48)', '0'),
            ('initproc', '(pid <= 1)', '0'),
            ('encoding-cap', '(used > 40)', '0'),
            ('early-break-leak', 'strlcpy(owner, service, sizeof(owner));',
             'strlcpy(owner, service, sizeof(owner)); break;'),
        )
        for name, old, new in controls:
            variant = owner.changed(parts, len(parts) - 1, old, new)
            result = owner.run(compiler, work, name, variant)
            if result.returncode != 1 or 'owner seam:' not in result.stderr:
                raise SystemExit(f'{name}: missing runtime rejection\n{result.stderr}')
    check_budget()
    print('PASS second-hop actual helper: both aliases, reuse, cycle, fallback, '
          'buffers, 0/32-reference batches, cleanup; ten compiled runtime controls rejected')


if __name__ == '__main__':
    main()
