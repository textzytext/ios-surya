#!/usr/bin/env bash
# Privacy-conscious, read-only POCO X3 NFC hardware inventory.
# Usage: bash tools/collect-surya-hw.sh
# Requires ADB; rooted Android/recovery is recommended for the live DTB.
set -euo pipefail

command -v adb >/dev/null 2>&1 || { echo "adb is required" >&2; exit 1; }
adb get-state >/dev/null 2>&1 || { echo "No ADB device. Boot Android or recovery and connect ADB." >&2; exit 1; }

stamp="$(date -u +%Y%m%dT%H%M%SZ)"
out="surya-hw-${stamp}"
mkdir -p "$out"

# Whitelist only non-identifying platform/build properties; never dump all getprop.
adb shell getprop 2>/dev/null | awk -F '[][]' '
  NF >= 4 {
    k=$2; v=$4
    if (k ~ /^ro\.product\.(brand|device|manufacturer|model|name)$/ ||
        k ~ /^ro\.(board\.platform|hardware|boot\.hardware|soc\.model|soc\.manufacturer)$/ ||
        k ~ /^ro\.boot\.(hardware|bootdevice|slot_suffix)$/ ||
        k ~ /^ro\.build\.version\.(release|sdk)$/ ||
        k ~ /^ro\.vendor\.build\.fingerprint$/) print k "=" v
  }
' | sort > "$out/platform-properties.txt"

adb shell uname -a 2>/dev/null | tr -d '\r' > "$out/uname.txt" || true
adb shell 'cat /proc/iomem 2>/dev/null' | tr -d '\r' > "$out/iomem.txt" || true
adb shell 'grep -Ev "^[[:space:]]*Serial[[:space:]]*:" /proc/cpuinfo 2>/dev/null' | tr -d '\r' > "$out/cpuinfo-redacted.txt" || true

# Enumerate platform devices and their driver/modalias IDs without collecting user data.
adb shell 'for d in /sys/bus/platform/devices/*; do [ -e "$d" ] || continue; echo "[$(basename "$d")]"; [ -r "$d/modalias" ] && cat "$d/modalias"; [ -r "$d/uevent" ] && cat "$d/uevent"; [ -L "$d/driver" ] && readlink "$d/driver"; done' \
  2>/dev/null | tr -d '\r' > "$out/platform-device-identifiers.txt" || true

# GPU runtime properties. These are read-only sysfs reads; no clocks are changed.
adb shell 'for d in /sys/class/kgsl/kgsl-3d0 /sys/class/devfreq/*gpu* /sys/class/devfreq/*kgsl*; do [ -d "$d" ] || continue; echo "[$d]"; find "$d" -maxdepth 2 -type f 2>/dev/null | sort | while read f; do echo "### $f"; cat "$f" 2>/dev/null; done; done' \
  2>/dev/null | tr -d '\r' > "$out/gpu-runtime.txt" || true

adb shell 'find /sys/bus/platform/devices /sys/class/drm /sys/class/kgsl /sys/class/devfreq -maxdepth 3 -type l -o -type d 2>/dev/null' \
  2>/dev/null | tr -d '\r' > "$out/hardware-sysfs-paths.txt" || true

# Keep firmware inventory as paths only. Never pull firmware, persist, WLAN MAC,
# calibration, modem, or key material into this archive.
adb shell 'for p in /vendor/firmware /vendor/firmware_mnt /vendor_dlkm/lib/modules /vendor/lib/modules /odm/lib/modules /lib/firmware; do [ -e "$p" ] && find "$p" -maxdepth 5 -type f 2>/dev/null; done' \
  2>/dev/null | grep -Ei '(wlan|wcn|wcn3990|ath10k|qmi|snoc|qca|cnss|adreno|a6|a615|a630|gpu|gmu|kgsl|qcacld|novatek|touch|panel)' \
  | sort -u | head -n 3000 > "$out/firmware-and-module-paths.txt" || true

# Relevant kernel messages only; redact device-specific identifiers before saving.
adb shell 'dmesg 2>/dev/null | grep -Ei "(adreno|kgsl|gpu|gmu|wlan|cnss|qca|wcn|wcn3990|ath10k|snoc|qmi|wifi|panel|dsi|touch|novatek|goodix|focal|ufs|gic|smmu|iommu|rpmh)" | tail -n 2500' 2>/dev/null \
  | tr -d '\r' \
  | sed -E 's/([0-9]{14,17})/[REDACTED-IMEI]/g; s/([[:xdigit:]]{2}:){5}[[:xdigit:]]{2}/[REDACTED-MAC]/Ig; s/(serial(number)?[=: ]+)[^ ,;]+/\1[REDACTED]/Ig' \
  > "$out/relevant-dmesg-redacted.txt" || true

# Capture live DTB to a temporary file, decompile, remove identity-bearing fields,
# then delete the raw binary so it cannot leak into the archive.
tmp_dtb="${TMPDIR:-/tmp}/surya-live-${stamp}.dtb"
raw_dts="${TMPDIR:-/tmp}/surya-live-${stamp}.raw.dts"
if adb exec-out su -c 'cat /sys/firmware/fdt' > "$tmp_dtb" 2>/dev/null && [ -s "$tmp_dtb" ]; then
  echo "Captured live device tree (temporary)."
elif adb exec-out cat /sys/firmware/fdt > "$tmp_dtb" 2>/dev/null && [ -s "$tmp_dtb" ]; then
  echo "Captured live device tree (temporary, unprivileged)."
else
  rm -f "$tmp_dtb"
  echo "Could not read /sys/firmware/fdt; use a rooted recovery and rerun." > "$out/DTB-NOT-CAPTURED.txt"
fi

if [ -s "$tmp_dtb" ]; then
  if command -v dtc >/dev/null 2>&1 && dtc -I dtb -O dts -o "$raw_dts" "$tmp_dtb" 2>"$out/dtc-errors.txt"; then
    # Drop /chosen entirely and redact any sensitive property declarations.
    python3 - "$raw_dts" "$out/live.sanitized.dts" <<'PY'
import re, sys
src, dst = sys.argv[1:]
lines = open(src, encoding='utf-8', errors='replace').read().splitlines()
out=[]; depth=0; skip_chosen=0
for line in lines:
    stripped=line.strip()
    if skip_chosen:
        depth += line.count('{') - line.count('}')
        if depth <= 0: skip_chosen=0
        continue
    if re.match(r'^(chosen|chosen@[^ ]*)\s*\{', stripped):
        depth=line.count('{') - line.count('}')
        skip_chosen = 1 if depth > 0 else 0
        continue
    if re.search(r'\b(serial|imei|imsi|mac-address|local-mac-address|wifi_mac|bluetooth|bootargs|androidboot|unique-id)\b', stripped, re.I):
        continue
    # Redact MAC addresses wherever they appear in property values.
    line=re.sub(r'(?i)([0-9a-f]{2}:){5}[0-9a-f]{2}', '[REDACTED-MAC]', line)
    out.append(line)
open(dst,'w',encoding='utf-8').write('\n'.join(out)+'\n')
PY
    python3 tools/surya-dt-audit.py "$out/live.sanitized.dts" --json "$out/surya-hardware-nodes.json" > "$out/dt-audit.txt" || true
  else
    echo "dtc unavailable or could not decode the live DTB; install device-tree-compiler and rerun." > "$out/DTC-REQUIRED.txt"
  fi
  rm -f "$tmp_dtb" "$raw_dts"
fi

cat > "$out/README.txt" <<'EOF'
POCO X3 NFC / surya hardware inventory
This archive is intended for hardware porting analysis. It should not contain
IMEI, serial number, WLAN MAC, persist, modem calibration, firmware blobs,
private keys, Wi-Fi passwords, or Android userdata.
The raw binary DTB is deliberately not included. live.sanitized.dts omits
/chosen and identity-bearing properties.
EOF

tar -czf "${out}.tar.gz" "$out"
echo
echo "Saved: ${out}.tar.gz"
echo "Read-only collection complete. No partitions or device settings were written."
