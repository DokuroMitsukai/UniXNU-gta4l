# gta4l WCN3990 Wi-Fi W0 audit (partial, host-only)

Status: W0 host inventory and protocol core are implemented and host-tested;
the read-only device pass and the SM-T500 delta remain pending. The tablet was
not available. No device, boot image, firmware, partition or build configuration
was modified.

Sources: the SM-T505N `NON-HLOS` firmware extract, the pinned local read-only
partition dumps, the 22H390 `com.apple.wifid.plist`, the 22H390 dyld shared
cache `IO80211` image, the pinned Linux gta4l source tree (constants and wire
formats only), Trogdor-ipadOS BSD-2-Clause protocol headers (behavioral
reference), and the gta4l pmaports firmware recipe. No private identifiers,
home paths, MAC addresses, SSIDs or credentials are recorded here.

## 1. Firmware pins (SM-T505N extract)

The extracted `NON-HLOS` image contains 245 files. The WLAN-relevant entries
are `wlanmdsp.mbn`, 37 `bdwlan*` files (all 26,328 bytes; 32 distinct hashes
because several names share content; note the count includes the stem
`bdwlan.bin`) and `modemuw.jsn`. There is no `modem.mdt` or `modem.b*` in this
extract; those are expected in the `modem` partition and remain `[U]` until a
read-only device dump.

Pinned in `package/Gta4lWifiCore.h`:

| File | Bytes | SHA-256 |
| --- | ---: | --- |
| `wlanmdsp.mbn` | 3,834,560 | `aa262bdc483997a0865041e191220e28de770ae07b9af15e491458c8acc8649d` |
| `bdwlan.bin` | 26,328 | `a18a7fce954ca5b4e7758a4853844d1bdc48e9dbec793c54356e4667c44834e8` |
| `modemuw.jsn` | 713 | `e75d94b61df3e86c5b3f7a976d93f726cb85f2b897a8ea80a0924b9bb9c1a3bf` |

`bdwlan.bin` is the initial W3 download candidate. The firmware may select
one of the other `bdwlan.*` variants from the board id returned by WLFW
`CAP`/service registry; the selected file must be confirmed before enabling a
download. All variant hashes are recorded in the appendix so an SM-T500 delta
can be compared later.

`modemuw.jsn` (`1.1.1`): `sr_domain` `soc=msm`, `domain=modem`,
`subdomain=wlan_pd`, `qmi_instance_id=180`; `sr_provider` services
`kernel/elf_loader`, `tms/servreg`, `wlan/fw`. This confirms the WLFW service
lives in the `wlan_pd` protection domain. It does not yet prove whether MPSS
needs `pd-mapper`/servreg or only `rmtfs` + `tqftpserv`; the pmaports gta4l
`rproc` dependency lists `rmtfs` and `tqftpserv` and no `pd-mapper`, so device
logs must decide.

### 1.1 Partition dump hashes

Read-only local SM-T505N dumps were hashed and left untouched:

| Partition | Bytes | SHA-256 |
| --- | ---: | --- |
| `fsg` | 14,221,312 | `dfd4e1edc7c0be8e62c5af24c51df87244aaf721fb30907ef05cd3d8ab261f68` |
| `fsc` | 3,407,872 | `fc77dda0e6e0aaf12128f8c7749f5b934cf0574a024b08db8ea774fd3ca36900` |
| `modemst1` | 4,194,304 | `2ab1cff69dd6473bea7569b1ee7091fbc7fb6f9f75c1b4c9f11c9aaa650c5dfc` |
| `modemst2` | 4,194,304 | `75c933d0cebaae38cf35f722413a09d7d500af5691c0a1b4fcdb45cf0d301240` |
| `persist` | 33,554,432 | `8a79aa3f1b9b2441fd4dcb1b424da79866a30a9332163d76e9371ae2e14b20bb` |

`persist` is ext4. Its top-level directories (`coresight`, `sensors`, `data`,
`time`, `secnvm`, `iar_db`, `display`, `vpp`, `hvdcp_opti`, `rfs`,
`hlos_rfs`) contain no Wi-Fi, BDF or modem files at the top level. A recursive
inventory is still part of the device read-only pass if needed.

## 2. Firmware source and packing evidence

The pmaports `device-samsung-gta4l/gta4l-firmware-import` script reads the FAT
`apnhlos` and `modem` partitions through mtools without mounting them, and
copies `wlanmdsp`, `bdwlan` and `modem*.jsn` files. The
`firmware-samsung-gta4l` `radio` package installs `modem*.jsn` and
`wlanmdsp.mbn` under `/lib/firmware/qcom/sm6115/Samsung/gta4l/`. This matches
the W0 extraction and supports a read-only FAT/GPT reader for the kernel path.
It does not yet establish which of `apnhlos`, `modem` or `super/vendor` holds
each file on the actual SM-T505N and SM-T500 units `[U]`.

## 3. 22H390 `wifid` and `IO80211` ABI evidence

`com.apple.wifid.plist` has `Program=/usr/sbin/wifid`, `RunAtLoad=1`,
`KeepAlive=1`, `Disabled=0`, `POSIXSpawnType=Interactive`, and
`_LimitLoadToDeviceTree=["wlan","marconi-wifi"]`. The 22H390 ADT must export a
`/arm-io/wlan` node matching one of those names for launchd to start `wifid`.

Static inspection of the 22H390 `IO80211.framework` image in the dyld shared
cache found:

- `SIOCSA80211` `0x802869c8` referenced in the IO80211 user-client path.
- `_addScanResultToList` reads `ssid_length` at `scan_result+0x60`, `ssid` at
  `+0x61` and `flags` at `+0x88`, matching the legacy 1164-byte/24A446
  scan-result layout.
- The accepted `assoc_request` sizes/layouts (592 vs 656 bytes) and runtime
  `assoc_result`/`link_event` checks are not yet confirmed in 22H390 `[U]`;
  they need a `wifid`/ioctl trace on the device before W5.

## 4. Power/protocol corrections from W0

- **RPM XO proxy:** mainline SM6115 maps `RPM_SMD_XO_CLK_SRC` to `bi_tcxo`,
  which is `QCOM_SMD_RPM_MISC_CLK` (`0x306b6c63`), id `0`, key
  `QCOM_RPM_SMD_KEY_ENABLE` (`0x62616e45`), value `1` (the branch handoff
  votes active and sleep). `QCOM_SMD_RPM_CLK_BUF_A` (`0x616b6c63`) is for
  other branch clock sources, not the XO source. `docs/wifi-bringup-plan.md`
  is corrected to match.
- **SMP2P inbound item 435:** magic `$SMP` (`0x504d5324`), version 1/2,
  24-bit features, `local_pid=MODEM(1)`, `remote_pid=APPS(0)`, 16 entries of
  `{u8 name[16], le32 value}`; `slave-kernel` is the MPSS state entry.
- **SMEM v12:** only the global (`0xfffe/0xfffe`) and APPS<->MODEM (`0/1`)
  partitions are parsed; protected processor partitions are skipped without
  reading their headers or payloads. Uncached entries grow up to
  `offset_free_uncached`; cached entries grow down from the partition end to
  `offset_free_cached`.
- **QMI/WLFW:** TLV headers are `{u8 tag, le16 len}`; array counts use 1 byte
  when the protocol data-length element is `u8` (WLAN_CFG) and 2 bytes when it
  is `u16` (BDF data). Top-level QMI strings have no length prefix; nested
  strings have a 1-byte length prefix for the WCN3990 sizes. This matches the
  Linux `qmi_wlfw_v01` element tables and `qmi_encdec.c` encoding.

## 5. Implemented host core and pending W0 items

`package/Gta4lWifiCore.{h,c}` is a pure-C, no-allocation, no-kernel-header
model of SMEM v12 restricted partition/item parsing, SMP2P inbound parsing,
RPM-GLINK serialization, GLINK/QRTR/QMI framing, WLFW request builders and
state machine, `qsmmu-v500` stage-1 page-table building, SHA-256 and the three
firmware pins. `scripts/test-gta4l-wifi-core.c` runs it under ASan/UBSan with
byte-exact wire tests, malformed-input checks and a deterministic fuzz sweep.
`scripts/test-gta4l-wifi.py` compiles and runs that suite and checks the pin
manifest against this audit. `scripts/inventory-gta4l-wifi-firmware.py` is the
read-only host inventory helper for later SM-T500 or device dumps.

Pending W0 completion items (all need the tablet or a larger local dump):

1. Read-only `modem`, `apnhlos`, `super/vendor` and recursive `persist`
   inventory on SM-T505N and SM-T500; pin `modem.mdt`/`modem.b*`, the selected
   `bdwlan*` variant and any SM-T500 delta.
2. Confirm whether the SM-T505N/SM-T500 MPSS path needs `pd-mapper`/servreg
   in addition to `rmtfs` + `tqftpserv`.
3. Runtime 22H390 `IO80211` struct sizes (`assoc_request`, `assoc_result`,
   `link_event`) and `wifid` launch evidence with a `/arm-io/wlan` node.
4. W1 read-only SMEM/SMMU/TZ-PAS probe output on hardware; no writes or
   flashes were performed here.

## Appendix: `bdwlan*` hashes in the SM-T505N extract

Every entry is 26,328 bytes.

| File | Bytes | SHA-256 |
| --- | ---: | --- |
| `bdwlan.102` | 26328 | `a73fa517a50b8437eca95b157f17d981d718ee04503ccadd2e63bb8b67ac8c98` |
| `bdwlan.104` | 26328 | `07dbb61452da817aeef4086b84893718dafb2ba3b5fbdcd4788302c086127f9c` |
| `bdwlan.105` | 26328 | `bd9fa4f46eada1b2b9f3c1a55a781c0b7c4d53cd7d3dd5d1252ef9c597b67437` |
| `bdwlan.106` | 26328 | `2d40d79a1c1fd6190db8bd7c54d8437d768afa3ec1ba3632eb5beb20c8fbaca8` |
| `bdwlan.107` | 26328 | `0f809ddf89d3db7dd2a62e036620e9e205b37e99bad386f63e74b53aa688edee` |
| `bdwlan.108` | 26328 | `5f9332bd716279d51f788458d39b69cefb2d1480cd6ae1df0576fec6b364c574` |
| `bdwlan.109` | 26328 | `0f809ddf89d3db7dd2a62e036620e9e205b37e99bad386f63e74b53aa688edee` |
| `bdwlan.10e` | 26328 | `4a811cec63da81a1cad376225c084a296e8b43f37a5fc0b475bd70f92dd47f21` |
| `bdwlan.10f` | 26328 | `4e83c6fec99769a85874c30f0648842e6fab1a848ebbcc1c2dfbdd14e48ab16b` |
| `bdwlan.111` | 26328 | `fd19c1a4439ab5f5a26e54ac68f0b15ddd54997f847d902dc9d10a778de0e2c0` |
| `bdwlan.202` | 26328 | `3cf39d960952d2ff79bba63acc6cd1a79d73e1505a0fd1163f28e5faf94217c5` |
| `bdwlan.203` | 26328 | `6c4297bbe754a57547540d91aafbbf377da3b660ec1efac4aca05753dca0ff07` |
| `bdwlan.204` | 26328 | `67b1eec5d252dffa65737b80f4b55a3a53967af9bfc30ed865e286d2d5393f1a` |
| `bdwlan.206` | 26328 | `4942cf948c58ffcd2a07dc9cefedbbcffbbeb5ff03550e9c32c61c925a86f839` |
| `bdwlan.b04` | 26328 | `a3c5b39c896366d6098835b5b883049555077160c1b93d15392d654c2aff45bf` |
| `bdwlan.b07` | 26328 | `a7977952226a134806ef7bc983f0d051928f196228aadd7a684b168997a32c5c` |
| `bdwlan.b09` | 26328 | `3ccfe3bd6d04f59347852f318a6e87a8d698eb05b6171bb4dffebe1a11cdc98e` |
| `bdwlan.b0a` | 26328 | `279d7df911cb539cf072244bdf4e9cb17d91b94fde64e81044c4d79fa7147458` |
| `bdwlan.b0b` | 26328 | `8317f6d04fc2458e49e3119708771cdb8b477f8c2ce9252b78195197fd1f364c` |
| `bdwlan.b0d` | 26328 | `d1c2b37e2dce923ccb67e7447b1d0a01904e2154570775f2448542a854a3d337` |
| `bdwlan.b0e` | 26328 | `85683cdb4cfc906a743c1d0fdc0255567b4f7c5f315b59d1a943d161f0ca7b14` |
| `bdwlan.b0f` | 26328 | `c71341dad163be8af19f8da53d62f981920a1a4a91a77219de2146e3ce960325` |
| `bdwlan.b14` | 26328 | `d8135c905b249a2f9624eed60ae61a85cfc27e25426ef983ea1f2964c5f0d315` |
| `bdwlan.b15` | 26328 | `475cda6b4a7930faddd5d57d894c07b532ece32127edfc23fae075e67393ea92` |
| `bdwlan.b30` | 26328 | `a7977952226a134806ef7bc983f0d051928f196228aadd7a684b168997a32c5c` |
| `bdwlan.b31` | 26328 | `d1c2b37e2dce923ccb67e7447b1d0a01904e2154570775f2448542a854a3d337` |
| `bdwlan.b32` | 26328 | `85683cdb4cfc906a743c1d0fdc0255567b4f7c5f315b59d1a943d161f0ca7b14` |
| `bdwlan.b33` | 26328 | `595ff9e3432798c64b5b712fd8698b2ce88461936c28337a8bdaba888937fdfd` |
| `bdwlan.b34` | 26328 | `f0d80314f084c7f1a1923211ce8a3f30bd1b03aa259f39a261e6198e07353f5f` |
| `bdwlan.b35` | 26328 | `d76e0f09003b5112563c3bbe3e1af75366d2c4241dbd2f7e59018d3f5fded261` |
| `bdwlan.b36` | 26328 | `12c738f0393672ccfa2acf0d5ee5d80f4d7e868cb1238f003fd563362e009e6e` |
| `bdwlan.b37` | 26328 | `93c6e9f50ec6d3dd3acc88921911dbc68a80aa7a581df28062cba59ca3afb6a2` |
| `bdwlan.b38` | 26328 | `a78d1dd5617ecde2fb2706e4edf57fefda2730c54c066552cb8d2639876ecfae` |
| `bdwlan.bin` | 26328 | `a18a7fce954ca5b4e7758a4853844d1bdc48e9dbec793c54356e4667c44834e8` |
| `bdwlant.202` | 26328 | `61864fa4bb98681bb30f33a1da302a18fccea37d1b02387b0ec0f2cbb2b4c50d` |
| `bdwlanu.202` | 26328 | `3cf39d960952d2ff79bba63acc6cd1a79d73e1505a0fd1163f28e5faf94217c5` |
| `bdwlanu.206` | 26328 | `c8a2e0c617cbe72e3741231dd7e66fce7a1d41f074177bf61ac6f9f10537a63c` |
