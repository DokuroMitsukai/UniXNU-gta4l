// SPDX-License-Identifier: BSD-2-Clause-Patent
//
// Host driver for the portable gta4l Data-store policy. It prints one line
// per invocation so the Python test can assert accept/deny and the exact
// reason without touching a device.

#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "Gta4lEmmcStore.h"

static int
usage(void)
{
	fprintf(stderr,
	    "usage: harness plan FIRST LAST ROOT DISK RESERVE GUARD\n"
	    "       harness extent FIRST LAST ROOT DISK RESERVE GUARD "
	    "REL COUNT MODE\n"
	    "       harness sector FIRST LAST ROOT DISK RESERVE GUARD "
	    "LBA SECTORS MODE\n"
	    "       harness pages BLOCKS\n"
	    "       harness reason N\n");
	return 2;
}

static uint64_t
arg(const char *text)
{
	return strtoull(text, 0, 0);
}

static int
build(char *const *argv, struct gta4l_emmc_store_plan *plan, uint32_t *reason)
{
	struct gta4l_emmc_store_geometry geometry;

	memset(&geometry, 0, sizeof(geometry));
	geometry.partition_first_lba = arg(argv[2]);
	geometry.partition_last_lba = arg(argv[3]);
	geometry.root_image_bytes = arg(argv[4]);
	geometry.disk_bytes = arg(argv[5]);
	geometry.reserve_blocks = (uint32_t)arg(argv[6]);
	geometry.guard_blocks = (uint32_t)arg(argv[7]);
	return gta4l_emmc_store_plan_build(&geometry, plan, reason);
}

int
main(int argc, char **argv)
{
	struct gta4l_emmc_store_plan plan;
	uint32_t reason = GTA4L_EMMC_STORE_OK;
	int ok;

	if (argc < 2) {
		return usage();
	}
	if (strcmp(argv[1], "pages") == 0) {
		uint64_t pages = 0;

		if (argc != 3) {
			return usage();
		}
		if (gta4l_emmc_store_pages(arg(argv[2]), &pages) != 0) {
			printf("ok pages=%llu\n",
			    (unsigned long long)pages);
		} else {
			printf("deny\n");
		}
		return 0;
	}
	if (strcmp(argv[1], "reason") == 0) {
		if (argc != 3) {
			return usage();
		}
		printf("%s\n", gta4l_emmc_store_reason_string(
		    (uint32_t)arg(argv[2])));
		return 0;
	}
	if (argc < 8) {
		return usage();
	}
	if (strcmp(argv[1], "plan") == 0) {
		if (argc != 8) {
			return usage();
		}
		ok = build(argv, &plan, &reason);
		if (ok == 0) {
			printf("deny reason=%u text=%s\n", reason,
			    gta4l_emmc_store_reason_string(reason));
			return 0;
		}
		printf("ok first_block=%llu blocks=%llu first_lba=%llu "
		    "last_lba=%llu usable=%llu\n",
		    (unsigned long long)plan.first_block,
		    (unsigned long long)plan.blocks,
		    (unsigned long long)plan.first_lba,
		    (unsigned long long)plan.last_lba,
		    (unsigned long long)plan.usable_blocks);
		return 0;
	}
	if (strcmp(argv[1], "extent") == 0) {
		uint64_t first = 0;
		uint64_t last = 0;

		if (argc != 11) {
			return usage();
		}
		if (build(argv, &plan, &reason) == 0) {
			printf("deny reason=%u text=%s\n", reason,
			    gta4l_emmc_store_reason_string(reason));
			return 0;
		}
		ok = gta4l_emmc_store_extent(&plan,
		    arg(argv[8]), (uint32_t)arg(argv[9]),
		    (uint32_t)arg(argv[10]), &first, &last, &reason);
		if (ok == 0) {
			printf("deny reason=%u text=%s\n", reason,
			    gta4l_emmc_store_reason_string(reason));
			return 0;
		}
		printf("ok first=%llu last=%llu\n",
		    (unsigned long long)first, (unsigned long long)last);
		return 0;
	}
	if (strcmp(argv[1], "sector") == 0) {
		if (argc != 11) {
			return usage();
		}
		if (build(argv, &plan, &reason) == 0) {
			printf("deny reason=%u text=%s\n", reason,
			    gta4l_emmc_store_reason_string(reason));
			return 0;
		}
		ok = gta4l_emmc_store_sector(&plan, arg(argv[8]),
		    (uint32_t)arg(argv[9]), (uint32_t)arg(argv[10]), &reason);
		if (ok == 0) {
			printf("deny reason=%u text=%s\n", reason,
			    gta4l_emmc_store_reason_string(reason));
			return 0;
		}
		printf("ok\n");
		return 0;
	}
	return usage();
}
