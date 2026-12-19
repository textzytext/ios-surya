# Surya port audit and implementation plan

## Scope and evidence

This source tree is an `ios-sweet` fork, not a completed surya port. Its own
`README.md`, `NOTES.md`, `tools/mkadt.py`, `shim/console.h`, `shim/mmu.h`,
`shim/shim.c`, and XNU patch names identify the Redmi Note 10 Pro (`sweet`)
board. The hardware constants must not be reused on a POCO X3 NFC without
checking the POCO's live device tree and memory map.

The POCO X3 NFC is Qualcomm SM7150-AC / Snapdragon 732G, Adreno 618, UFS 2.1,
1080x2400 LCD, as documented by POCO and LineageOS:
- https://www.po.co/global/poco-x3-nfc/specs
- https://github.com/LineageOS/android_device_xiaomi_surya
- https://github.com/LineageOS/android_kernel_xiaomi_surya

## What can be reused

### XNU and iOS userland
The XNU 8796/iOS 16.7.16 foundation, HFS+ root construction, launchd fixes,
Hactivation work, HID event bridge design, USB CDC-ECM networking and
diagnostic tools are useful starting points. They are not proof that the
sweet board drivers work on surya.

### GPU: Adreno 618
The most useful reference is `joranv1/ios-sailfish`:
https://github.com/joranv1/ios-sailfish

That project runs Mesa/Freedreno inside `backboardd` through a custom
` sweetgl.dylib` EAGL compatibility layer and a custom XNU GPU interface.
It uses Adreno 530 on Snapdragon 821, not Adreno 618. The rendering strategy
is reusable; its GPU register programming, firmware assumptions, clocks,
power domains, IOMMU mappings, GMU setup, and firmware blobs are not
drop-in compatible.

Linux's Adreno catalogue identifies the SM7150 family as Adreno 6xx and
uses the A630 command processor/GMU firmware family plus A615 zap firmware
for this SoC family. This is a lead for firmware discovery, not permission
to copy firmware from another device:
https://kernel.googlesource.com/pub/scm/linux/kernel/git/torvalds/linux/+/master/drivers/gpu/drm/msm/adreno/a6xx_catalog.c

Expected bring-up sequence:
1. Obtain the exact POCO live DTB, `gpu@...` node, clocks, regulators,
   interconnect paths, GMU, SMMU/IOMMU and reserved-memory carveouts.
2. Identify the exact GPU revision/chip ID and firmware filenames from the
   stock POCO vendor image. Do not assume every Adreno 618 uses identical
   firmware.
3. Port the SM7150/A618 power, clocks, GMU, zap, SMMU and command submission
   sequence into a minimal XNU driver.
4. Expose safe buffer-object and command-submit operations to a user client.
5. Port/build the matching Mesa Freedreno userspace stack for iOS arm64 and
   add an EAGL shim for CoreAnimation. Keep a CPU-rendering fallback.
6. Test with a tiny GPU self-test and framebuffer blit before enabling it in
   SpringBoard.

This is OpenGL ES acceleration, not Metal. A Metal implementation would be a
separate, much larger project.

### Wi-Fi
The POCO's Lineage device tree references Qualcomm's `qca_cld` WLAN firmware
layout (`/vendor/firmware/wlan/qca_cld/`) and imports Qualcomm's WLAN
opensource integration. That establishes a Qualcomm WLAN software stack,
but does not by itself identify the exact radio revision, bus, board file or
firmware set for this physical handset.

The Pixel 1 `ios-sailfish` driver is for QCA6174 over PCIe and must not be
copied as-is. First inspect the POCO live DT and vendor firmware to identify
the actual WLAN device, transport, CNSS/PCIe or other bus, firmware and
calibration files. Then adapt the Linux/Android driver protocol in a new XNU
driver. The iOS-facing endpoint needs to implement an Apple80211-compatible
interface so `wifid`, `configd` and Settings can use it. A Linux driver cannot
be loaded directly into XNU; its hardware protocol and register sequences
must be reimplemented.

USB CDC-ECM is a much smaller interim path. The existing sweet code already
creates a USB Ethernet link; the remaining work documented in `NOTES.md` is
making iOS `configd` recognise the interface and configure routes/DNS. OpenSSH
can use that link before native Wi-Fi exists.

### OpenSSH and Sileo
OpenSSH is a realistic early addition once there is a working IP interface.
Build an arm64 iOS-compatible OpenSSH package against the root's libraries,
install `sshd`, add a launchd daemon plist, generate host keys on-device, and
use key-only authentication. Do not ship a default password or expose SSH
to untrusted networks. The package must be tested against this project's
launchd and filesystem layout.

Sileo is not a standalone copy-in. It needs a compatible bootstrap (APT/dpkg,
shell utilities, package metadata and a supported injection/runtime setup),
plus the Sileo app built for the target iOS version. First establish a
working root filesystem and package bootstrap. Then install Sileo as the
bootstrap's package-manager UI. Keep this optional until code-signing,
package installation and recovery are reliable.

## Required next data

Run `tools/collect-surya-hw.sh` from a Linux/WSL host with ADB installed.
Use a rooted Android system or a temporary recovery with `adb root`/`su`.
The script is read-only and does not flash or erase anything. Upload the
resulting `surya-hw-*.tar.gz` here.

Do not send `persist`, modem calibration, serial numbers, IMEI, Wi-Fi
passwords, or private keys. The collector intentionally avoids those.

## Safety and current status

- No surya kernel image has been built or boot-tested by this audit.
- Do not flash the sweet boot image or sweet ADT constants to surya.
- Preserve bootloader, recovery, modem, persist and calibration partitions.
- Continue using temporary `fastboot boot` for early tests where possible.
- The original Android `userdata` is at risk in the upstream workflow; make
  a full backup before any rootfs installation.

## Follow-up source research (2026-12-19)

The public `ios-sailfish` README confirms a working reference architecture: its XNU-side Adreno 530 driver exposes buffer objects and command submission; Mesa/Freedreno runs in `backboardd` behind an EAGL shim; its separate QCA6174 driver exposes an Apple80211/IONetworking interface to iOS. This is the best architectural reference found so far, but all of its hardware implementation is specific to the Pixel 1 / Snapdragon 821 / Adreno 530 / QCA6174. See <https://github.com/joranv1/ios-sailfish>.

The current upstream Linux Adreno catalog contains an SM7150 entry with GPU chip ID `0x06010800`, A6xx Gen1, `a630_sqe.fw`, `a630_gmu.bin`, `a615_zap.mbn`, A615 hardware clock gating, A630 protection data and 512 KiB GMEM. A related Adreno 618 entry identifies revision 618. Use the exact entry selected by Surya's live DT compatible/chip ID; do not copy partial fields from neighboring Adreno variants. See <https://kernel.googlesource.com/pub/scm/linux/kernel/git/torvalds/linux/+/master/drivers/gpu/drm/msm/adreno/a6xx_catalog.c>.

The LineageOS `lineage-22.2` Surya device tree further confirms the Android-side WLAN integration clues: it creates `firmware/wlan/qca_cld/wlan_mac.bin` as a symlink to the per-device `/mnt/vendor/persist/wlan_mac.bin`, creates `WCNSS_qcom_cfg.ini` as a symlink to `/vendor/etc/wifi/WCNSS_qcom_cfg.ini`, and its proprietary file list includes `vendor/bin/cnss-daemon`. These paths establish a Qualcomm CLD/CNSS software integration, not the physical radio's precise bus or revision. Do not reuse Sailfish's QCA6174/PCIe driver unless the Surya live device tree and kernel prove that exact hardware. References: <https://github.com/LineageOS/android_device_xiaomi_surya/blob/lineage-22.2/Android.bp> and <https://github.com/LineageOS/android_device_xiaomi_surya/blob/lineage-22.2/proprietary-files.txt>.

LineageOS currently identifies `android_kernel_xiaomi_surya` as the device kernel source (Linux 4.14 in its device entry). This should be inspected for the exact Surya KGSL and CNSS driver bindings/protocols before writing XNU code: <https://github.com/LineageOS/android_kernel_xiaomi_surya>.

The Surya vendor file list also includes two Novatek touchscreen firmware pairs (`novatek_ts_huaxing_*` and `novatek_ts_tianma_*`). That is a warning not to reuse the sweet board's Goodix GT9896 touch driver without identifying the exact panel/touch variant on the handset. The device may have multiple display/touch component variants.

### New tools and artifacts

- `tools/collect-surya-hw.sh` now uses a whitelist of non-identifying Android properties, records GPU sysfs and platform-driver metadata, inventories firmware/module **paths only**, redacts MAC/IMEI/serial-like strings from relevant dmesg lines, and does not archive the raw DTB. It explicitly omits `/chosen` and identity-bearing properties from the sanitized DTS.
- `tools/surya-dt-audit.py` extracts the hardware-relevant nodes and safe properties from a sanitized DTS: GPU/GMU, WLAN/CNSS, display/DSI, touch, UFS, SMMU/IOMMU, clocks, regulators/RPMh, interrupts and reserved memory.
- `surya/PORTING_PLAN.md` separates confirmed platform facts from device-specific unknowns and defines the GPU, WLAN, OpenSSH and Sileo implementation gates.

The local test fixture confirms the DTS parser extracts example GPU, CNSS and Novatek nodes. The repository validator passed: 81 patches contiguous, 16 Python tools syntax-clean and 8 shell scripts syntax-clean. This is host-side validation only; it is not a Surya build or boot result.


## Additional Surya-specific driver evidence (2026-12-19)

A second, more device-specific reference changes the WLAN plan from a generic CLD/CNSS guess to a concrete WCN3990 target:

- The SM7150 mainline firmware repository `firmware-qcom-sm7150-ath10k` contains a `board-2.json` mapping for `bus=snoc,qmi-board-id=ff,qmi-chip-id=30214,variant=xiaomi_surya` to `bdf_j20g.bin`. The adjacent Karna mapping uses `bdf_j20i.bin`, so the Surya/Karna board files must not be interchanged.
- The SM7150 Pixel 4a mainline port documents WCN3990 using ath10k firmware and board data. Upstream ath10k has a dedicated WCN3990 SNOC transport (`ath10k_snoc`) and a QMI cold-boot / WLAN enable path. This points to SNOC, not the Pixel 1 Sailfish QCA6174 PCIe path.
- Android Lineage's `qca_cld` firmware symlinks and `cnss-daemon` remain relevant to the downstream Android implementation, but they do not mean an Android `qca_cld3` kernel module can be reused by XNU. The XNU port should take the hardware behavior from ath10k SNOC and expose Apple80211/IONetworking at the iOS boundary.

The public Surya mainline Linux tree also documents the two LCD panel variants (NT36672C, Huaxing and Tianma) and Novatek NT36xxx SPI touch support. The source/vendor tree includes separate Novatek firmware names for Huaxing and Tianma. Use the live panel compatible and touch firmware ID to select the correct one; do not assume all Surya handsets have the same panel assembly.

Useful references:
- https://github.com/pulpoff/linux-surya (Surya panel/touch and mainline hardware notes)
- https://github.com/sm7150-mainline/firmware-qcom-sm7150-ath10k/blob/main/board-2.json (Surya/Karna WCN3990 board-data match)
- https://github.com/miromraz/mobian-pixel4a-port (SM7150 WCN3990/ath10k mainline example)
- https://github.com/torvalds/linux/blob/master/drivers/net/wireless/ath/ath10k/snoc.c (WCN3990 SNOC HIF)
- https://lists.infradead.org/pipermail/ath10k/2018-February/010798.html (initial WCN3990 SNOC port rationale)

This is stronger source evidence, but the live handset DT/QMI board identifiers still need to confirm the exact match. No WCN3990 XNU driver has been written or tested yet.
