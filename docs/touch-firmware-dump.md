# Collecting the other touch firmwares (read-only)

Every SM-T500-family tablet has one of 15 panels with three touch controller
families. A single image should support all of them, but each controller
needs its own firmware file. Only `Himax_firmware_djn_jdi.bin` has been
collected so far.

This page is for someone with the tablet and a computer, in TWRP. Everything
here is **read-only**: no flash, no wipe, no reboot command.

## 1. Boot TWRP

Power the tablet into TWRP as usual and connect USB. On the computer:

```sh
adb devices          # must list the tablet as "recovery"
adb shell getprop ro.product.device    # expect: gta4l
```

If `adb devices` shows `unauthorized`, accept the prompt on the tablet. Do not
continue otherwise.

## 2. Which panel and controller is fitted

```sh
adb shell cat /proc/cmdline | tr ' ' '\n' | grep -i msm_drm
adb shell 'dmesg | grep -iE "panel|touch|himax|novatek|focal" | tail -40'
adb shell 'cat /proc/android_touch/vendor 2>/dev/null'
```

The `msm_drm.dsi_display0=…` line names the panel, for example
`hx83102e_djn_jdi_video` or `nt36523_lide_hsd_video`. Save that text.

## 3. List and hash the touch firmware

```sh
adb shell 'for f in /vendor/firmware/Himax_firmware_*.bin \
                       /vendor/firmware/novatek_ts_fw_*.bin \
                       /vendor/firmware/focal_ts_fw_*.bin; do
              [ -f "$f" ] && echo "$(sha256sum "$f") $(stat -c %s "$f")"
            done'
```

Copy that output too — it is the record of what the vendor partition holds.

## 4. Pull the files

```sh
mkdir -p touch-fw
for f in $(adb shell 'ls /vendor/firmware 2>/dev/null' | tr -d '\r' |
           grep -iE '^(Himax_firmware_|novatek_ts_fw_|focal_ts_fw_)'); do
  adb pull "/vendor/firmware/$f" "touch-fw/$f"
done
ado shell 'sha256sum /vendor/firmware/*' > touch-fw/vendor-sha256.txt 2>/dev/null
```

(If the last line has a typo, just run
`adb shell 'sha256sum /vendor/firmware/*' > touch-fw/vendor-sha256.txt` by
itself after the loop.)

## Windows

`adb` works the same; only the shell syntax changes. Install the Android
platform-tools (Google's zip is enough, no Android Studio) and open PowerShell
in that folder.

```powershell
.\adb.exe devices
.\adb.exe shell getprop ro.product.device
.\adb.exe shell "cat /proc/cmdline" | Select-String msm_drm
.\adb.exe shell "for f in /vendor/firmware/Himax_firmware_*.bin /vendor/firmware/novatek_ts_fw_*.bin /vendor/firmware/focal_ts_fw_*.bin; do [ -f \"`$f\" ] && sha256sum \"`$f\"; done"
```

Save that output first. Then copy the files. The loop above runs inside the
tablet's own shell, so no PowerShell quoting tricks are needed for the glob:

```powershell
New-Item -ItemType Directory -Force touch-fw | Out-Null
$files = .\adb.exe shell "ls /vendor/firmware" | ForEach-Object { $_.Trim() } |
         Where-Object { $_ -match '^(Himax_firmware_|novatek_ts_fw_|focal_ts_fw_)' }
foreach ($f in $files) { .\adb.exe pull "/vendor/firmware/$f" "touch-fw/$f" }
```

Verify what arrived, then zip it:

```powershell
Get-ChildItem touch-fw | ForEach-Object {
  "{0}  {1}" -f (Get-FileHash $_.FullName -Algorithm SHA256).Hash.ToLower(), $_.Name
} | Set-Content touch-fw\SHA256SUMS.txt
Compress-Archive -Path touch-fw -DestinationPath gta4l-touch-fw.zip -Force
```

Send `gta4l-touch-fw.zip` and the `msm_drm` line. On Windows 10/11 the tablet
normally appears without extra drivers; if `adb devices` stays empty, install
the Samsung USB driver or use a Linux/macOS machine instead of fighting it.

## 5. Send back

```sh
cd touch-fw && sha256sum *.bin > SHA256SUMS && cd ..
tar czf gta4l-touch-fw.tgz touch-fw
```

Send `gta4l-touch-fw.tgz`. It contains only vendor firmware files, which are
not redistributable; keep it out of any public repository or issue.

## What happens next

- Himax blobs: drop them into `out/gta4l/firmware-hx83102e/` and rebuild. The
  panel table picks them up automatically.
- Novatek blobs: run
  `python3 scripts/check-gta4l-novatek-firmware.py --firmware <dir>` first;
  the NT36523 driver is not implemented yet.
- FocalTech blobs: no driver yet.
- Include the panel name from step 2. It decides which controller and blob
  the image must use.
