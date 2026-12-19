# Surya (`xiaomi,surya` / SM7150-AC) Source Modifications

Every modification preserves the existing `sweet` bring-up behavior while adding a separate, board-gated `surya` target.

## Live Handset Data Collected (Read-Only from OrangeFox Recovery)
- Device: POCO X3 NFC (`surya`, `fox_surya`), 6 GB RAM (`MemTotal: 5752980 kB`).
- Memory banks: `<0x0 0x80000000 0x0 0x80000000>` + `<0x1 0x0 0x0 0xfcc00000>` (same as `sweet`).
- Panel: `dsi_nt36672c_huaxing_fhd_video_display` (**Huaxing** NT36672C).
- Framebuffer: `/reserved-memory/cont_splash_region@9c000000` (`0x9c000000`, size `0x1700000`).
- GICv3: `GICD=0x17a00000` (`0x10000`), `GICR=0x17a60000` (`0x100000`).
- UFS 2.1: `0x01d84000` (`ufs_mem`), `0x01d90000` (`ufs_ice`), IRQ SPI `0x109`.
- USB3: `ssusb@a600000` / `dwc3@a600000` (`0x0a600000`, OTG, SuperSpeed).
- RPMh / SPMI: `apps_rsc@18220000` (`drv-id=2`), `spmi@c440000` (PM6150 + PM6150L vol_up GPIO2).
- Touch (Novatek SPI SE0): `/soc/spi@0x880000/touchscreen` (`novatek,NVT-ts-spi`), 8 MHz, `reset-gpio=8`, `irq-gpio=9`, `swrst-n8-addr=0x3f0fe`, `spi-rd-fast-addr=0x3f310`, IRQ SPI `0x259`, rails `pm6150_l18`/`lcdb_ldo`/`lcdb_ncp`.
- GPU (Adreno 618): `kgsl-3d0@5000000` (`chipid=0x06010800`, `hbb=14`, `ubwc=2`), `smmu=0x05040000`, `cx_dbgc=0x05061000`, `gmu=0x0506a000`, `pdc_cfg=0x0b290000`, `pdc_seq=0x0b490000`, `gpucc=0x05090000`, `gpu_cx_gdsc=0x0509106c`, `gpu_gx_gdsc=0x0509100c`, `cx_misc=0x0509e000`, `qfprom=0x00780000`, `gpu_region=0x97715000`, IRQs SPI `0x12c`/`0x130`/`0x131`, quirks `hfi-use-reg`/`secvid-set-once`.
- Wi-Fi (WCN3990 SNOC): `qcom,icnss@18800000` (`membase=0x18800000`, `smmu_iova_base=0xa0000000`, `smmu_iova_ipa=0xb0000000`, `wlan_msa=0x97500000`, 12 CE IRQs SPI `0x19e..0x1a9`, SMMU stream `0x240` s1-bypass).
- Bluetooth (WCN3990 UART): `qcom,qup_uart@0x88c000` (`qcom,msm-geni-serial-hs`, SE3, IRQ SPI `0x25c`, TLMM wakeup GPIO `41`, `wakeup-byte=0xfd`) + `bt_wcn3990`.
- Modem / IPA: `qcom,mss@4080000` (`pas-id=4`, `smem-id=0x1a5`, wdog IRQ SPI `0x10a`, `modem_region=0x8b000000` size `0x08400000`), `smem=0x86000000` (`0x200000`), `ipa@1e00000` (`0x34000`), `gsi=0x01e04000` (`0x2c000`), `ipa-hw-ver=0x10`, IRQs SPI `0x137`/`0x1b0`.

## Modified / Added Files
1. `tools/mkadt.py`: `--surya` target with all live-DT verified hardware properties above; default (`sweet`) unchanged.
2. `tools/mkbootv2.py`: pure-Python Android boot.img v2 builder (zero `mkbootimg`/`cpio` dependency), verified round-trip with `tools/unpack_bootv2.py`.
3. `tools/test-surya-adt.py`: unit test asserting all live-DT Surya ADT properties and `sweet` regression preservation.
4. `tools/surya-integrate-userland.sh`: stages key-only OpenSSH templates and Procursus/Sileo APT source skeleton into a mounted iOS rootfs dir.
5. `shim/build.sh` & `shim/console.h`: optional `TARGET_BOARD=surya` (`-DSURYA_BOARD=1`) and `BOARD_TAG`.
6. XNU Patches `0082`–`0087`:
   - `0082-surya-board-detect.patch`: runtime ADT `xiaomi,surya` detection & boot-arg gates.
   - `0083-surya-nt36xxx-touch.patch`: Novatek NT36xxx SPI (live-DT SE0 `0x00880000`, GPIO 8/9, `swrst-n8=0x3f0fe`, `rd-fast=0x3f310`, Huaxing panel, 65-byte report decoder, `suryatouch_hw=1` gate; skips Goodix GT9896 on Surya).
   - `0084-surya-adreno618-driver.patch`: Adreno 618 live-DT defaults, GDSC power-on check before MMIO reads (`suryagpu_probe=1`), BO/submit API scaffold (`suryagpu_active=1`).
   - `0085-surya-wcn3990-wifi-bt.patch`: WCN3990 SNOC (`0x18800000`, `iova=0xa0000000`, `msa=0x97500000`, 12 CE IRQs `0x19e..0x1a9`, strict `bdf_j20g.bin` selector) + SE3 HS-UART BT (`0x0088c000`, GPIO 41, `wakeup-byte=0xfd`, H4 framing builder).
   - `0086-surya-modem-qmi-scaffold.patch`: MPSS PAS (`0x04080000`, `pas-id=4`, `modem_region=0x8b000000`, `smem=0x86000000`), IPA (`0x01e00000`) / GSI (`0x01e04000`, ver `0x10`), QRTR v1 packer, RmNet MAP header, QMI IDs.
   - `0087-surya-display-usb-notes.patch`: `surya,display` / NT36672C notes in `SweetFramebuffer.cpp` and `sweet_usb.c`.

## CI Pre-Flight Audit Fixes (2026-12-19)
Before pushing to GitHub Actions (`.github/workflows/xnu.yml`), a strict zero-fuzz patch-applier and `aarch64-linux-gnu-gcc -Wall -Wextra -Werror -Wmissing-prototypes -Wformat=2` audit caught and fixed 4 build/boot-breaking bugs:
1. `0082-surya-board-detect.patch`:
   - Added missing `bsd/dev/sweet_usb.c` context in `bsd/conf/files` and `sweet_usb_probe()` context in `bsd/dev/sweet_ufs.c` (added by `0072`).
   - Patched `iokit/KernelConfigTables.cpp` so `SweetPlatformExpert` matches `('xiaomi,sweet', 'xiaomi,surya')` (previously only `'xiaomi,sweet'`, which would have hung Surya boot before platform init).
2. `0083-surya-nt36xxx-touch.patch`:
   - Fixed `bsd/dev/sweet_touch.c` hunk offset from line 518 to line 643 (exact post-`0063` line).
   - Fixed `bsd/conf/files` line offset and added forward prototypes.
3. `0084-surya-adreno618-driver.patch`:
   - Fixed real compile error: `surya_gpu_load_dt()` -> `gpu_load_dt()`.
   - Added forward prototypes (`surya_gpu_bo_alloc`, `surya_gpu_bo_free`, `surya_gpu_submit`).
4. `0085-surya-wcn3990-wifi-bt.patch` / `0086-surya-modem-qmi-scaffold.patch`:
   - Fixed `bsd/conf/files` line offsets and added forward prototypes.
5. `0087-surya-display-usb-notes.patch`:
   - Replaced mismatched `sweet_usb.c`/`SweetFramebuffer.cpp` hunks with an exact zero-fuzz comment update to `iokit/Kernel/arm/SweetFramebuffer.cpp`.

## Live Recovery Inspection & Deep Audit Fixes (2026-12-19, round 2)
Read-only OrangeFox checks + QEMU + real executable C driver tests uncovered and fixed:
1. **Actual firmware filenames on live `/vendor/firmware/`** (updated in `tools/mkadt.py`, `tools/test-surya-adt.py`, `0084`, `0086`):
   - GPU GMU firmware is **`a618_gmu.bin`** (NOT `a630_gmu.bin`!).
   - GPU ZAP firmware is split PIL **`a615_zap.mdt`** (`.b00`–`.b02`, `.elf`, NOT `.mbn`).
   - IPA firmware is split PIL **`ipa_fws.mdt`** (`.b00`–`.b04`, `.elf`).
   - Confirmed present: `a630_sqe.fw`, `novatek_ts_huaxing_fw.bin`, `novatek_ts_huaxing_mp.bin`, `tas256x_reg.bin`, `aw8624_haptic.bin`, `wlan/qca_cld/WCNSS_qcom_cfg.ini` (no blobs copied).
2. **Live OPPs, rails, buses, and partition map**:
   - Adreno 618 OPPs (live `dmesg`): `gfx3d = 180 / 700 / 825 MHz` (732G boost), `gmu = 19.2 / 200 MHz`; SMMU `non-coherent table walk`.
   - Display LCDB (live `dmesg`): `lcdb_en=1 ldo=5700mV ncp=5700mV bst=5850mV`; `panel0-backlight` `max_brightness=4095`.
   - Live SPI/I2C bus inventory: `880000.spi` (`spi2.0`: `NVT-ts-spi`), `a94000.spi` (`spi0.1`: `spi-msm-codec-slave`), `888000.i2c` (`nq-nci`), `884000.i2c` (`aw8624_haptic`), `a8c000.i2c` (`wl2866d`, `fsa4480-i2c`, `tas256x`, `bq2597x-standalone`).
   - Partition map (NOT `sweet`'s `sda34`!): `userdata=/dev/block/sda16`, `boot=sde46`, `dtbo=sde47`, `recovery=sda8`, `vbmeta=sde45`, `modem=sde4`, `modemst1=sdf2`, `modemst2=sdf3`, `fsg=sdf4`, `fsc=sdf5`, `persist=sda2`, `misc=sda3`, `logdump=sde37`. (`tools/sweet-log-pull.sh` and `sweet_ufs.c` resolve `userdata` dynamically by name.)
   - Recovery `ramoops` params confirmed: `mem_address=0x9d800000`, `mem_size=0x400000`, `record_size=0x80000`, `console_size=0x100000` (`0x9d880000`), `pmsg_size=0x200000`, `ecc=0`.
   - Stock `boot` (`sde46`) and OrangeFox `recovery` (`sda8`) kernels are **both `gzip`-compressed (`Image.gz`)**; stock uncompressed header has `text_offset=0x80000`, `flags=0xa`, `os_version=0x220001aa`.
3. **CRITICAL patch hunk-count fixes (`0082`–`0086`)**:
   - All 5 new-file `@@ -0,0 +1,N @@` hunk headers were off by 2–5 lines (would have aborted `git apply` on macOS CI!). Normalized to exact counts: `0082` (`116`), `0083` (`288`), `0084` (`265`), `0085` (`242`), `0086` (`187`).
   - Added `surya_rmnet_pack_hdr()` (big-endian wire length) in `0086-surya-modem-qmi-scaffold.patch`.
4. **New tooling & tests**:
   - `tools/mkbootv2.py`: added `--gzip` and `--os-version-raw` flags.
   - `shim/build.sh`: added optional `SURYA_GZIP=1` output (`out/shim-boot-gz.img`).
   - `tools/test-surya-drivers.py`: verifies exact unified-diff hunk counts + LF across `008x` patches, runs `aarch64-linux-gnu-gcc -fsyntax-only -Wall -Wextra -Werror -Wmissing-prototypes -Wformat=2` on all 5 drivers, then compiles & executes real unit assertions (board detect, NT36xxx multi-touch/lift-off/bounds/page frame, Adreno disabled-safety, BT H4 framing, QRTR + RmNet MAP headers).

## Verification Status (Honest Reporting)
- **PASS (WSL)**: `tools/validate-repo.py` — **87/87 contiguous patches (`0001`-`0087`)**, **20/20 Python tools**, **9/9 shell scripts** (`bash -n` clean).
- **PASS (WSL)**: `tools/test-surya-adt.py` (`surya ADT 14668 bytes`, `sweet regression 10156 bytes`), `tools/test-surya-dt-audit.py`.
- **PASS (WSL)**: `tools/test-surya-drivers.py` — exact `008x` hunk counts (pure LF), ARM64 `-Werror -Wmissing-prototypes -Wformat=2` on all 5 drivers, AND **ALL runtime C unit assertions PASSED**.
- **PASS (WSL `qemu-system-aarch64`)**: `shim/out/Image` executed cleanly at EL1h (`mpidr=0x80000000`), painted `0xffff0000` RED to `0x9c000000`, and wrote valid `DBGC` (`0x43474244`) pstore log `[2]`–`[7]` at `0x9d880000`.
- **PASS (WSL)**: `shim/out/host_test` succeeded when run from `shim/` (`out/host.ppm`, 7.5 MiB) — previous segfault was only running from repo root where relative `out/host.ppm` failed to open.
- **PASS (Windows/Python)**: `tools/mkbootv2.py --gzip --os-version-raw 0x220001aa` built local `surya-diag-boot-gz.img` (`577536` B: `Image.gz=6906`, `ramdisk=68`, `stock.dtb=560960`); `unpack_bootv2.py` + `gzip.decompress` round-trip matched byte-for-byte (`180224` B kernel, `560960` B DTB). (Kept local outside source ZIP.)
- **PASS (Python exact-hunk applier)**: `sweet_ufs.c` (`0028`->`0082`), `sweet_touch.c` (`0060`->`0083`), `SweetFramebuffer.cpp` (`0046`->`0087`), `bsd/conf/files` (`0082`->`0086`) all applied with **zero fuzz** and pure **LF** line endings.
- **PASS (ARM64 GCC `-Wall -Wextra -Werror -Wmissing-prototypes -Wformat=2`)**: all 5 new C drivers (`surya_board.c`, `surya_touch.c`, `surya_adreno.c`, `surya_wcn3990.c`, `surya_modem.c`) passed cleanly against stub XNU headers.
- **PASS (WSL)**: `tools/test-surya-adt.py` (`surya ADT 14376 bytes`, `sweet regression 10156 bytes`).
- **PASS (WSL)**: `tools/test-surya-dt-audit.py`.
- **PASS (WSL)**: Bare-metal ARM64 shim compiled with `aarch64-linux-gnu-gcc -DSURYA_BOARD=1`, **`ABS64 = 0`**, `_end = 0x2c000` (`180224` bytes), `shim/out/Image` padded to `180224` bytes.
- **PASS (Windows/Python)**: `tools/mkbootv2.py` built local `surya-diag-boot.img` (`794624` bytes) using pulled `live.dtb`; `tools/unpack_bootv2.py` round-trip confirmed `kernel match: True (180224)` and `dtb match: True (604436)`. (Kept local outside source ZIP to avoid distributing raw device DTB.)
- **FAIL / KNOWN**: `shim/out/host_test` segfaulted when invoked from WSL (not investigated yet; `host_test` is a host-only console preview helper).
- **NOT RUN**:
  - Live `fastboot boot` of `surya-diag-boot.img` (phone is still in OrangeFox recovery; nothing was flashed).
  - XNU kernel compilation (requires macOS / GitHub Actions `.github/workflows/xnu.yml`).
  - Active GPU / Wi-Fi / BT / cellular / OpenSSH / Procursus / Sileo runtime testing.
