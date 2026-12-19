# POCO X3 NFC (`surya`) port plan

**Status: hardware audit / port design only. No Surya XNU image has been built or boot-tested.**

The supplied source tree is the `ios-sweet` XNU/iOS 16.7.16 bring-up for the Redmi Note 10 Pro. It is not a Surya port. Keep the proven `sweet` implementation intact and develop Surya as a separate board target. Do not reuse the `sweet` ADT, memory map, framebuffer addresses, panel timings, touch controller, regulator votes, IRQs, UFS register map, or USB/GPU/WLAN constants.

## Confirmed public platform facts

| Component | Surya baseline | What remains to identify on the actual handset |
| --- | --- | --- |
| SoC / CPU | Qualcomm SM7150-AC / Snapdragon 732G; Kryo 470, 8 cores | Actual MPIDR topology, booted core, PSCI conduit, timer/GIC routing, RAM banks and secure carve-outs |
| GPU | Adreno 618; Linux MSM catalog has an SM7150 entry with A6xx Gen1, chip ID `0x06010800`, A630 SQE/GMU firmware names and A615-family clock-gating/protection data | Live GPU `compatible`, chip ID/revision, MMIO, GMU and SMMU nodes, power domains, clocks, interconnect votes, reserved memory and vendor firmware versions |
| Display | 1080×2400 IPS LCD; public Surya mainline work documents NT36672C panel variants for Huaxing and Tianma | Exact panel compatible/variant on this handset, DSI lanes/mode, refresh modes, reset/enable GPIOs, regulators, backlight and framebuffer handoff |
| Touch | Public Surya mainline work documents Novatek NT36xxx touchscreen support over SPI; vendor tree has Huaxing and Tianma firmware variants | Exact touch/panel pairing, firmware selection, SPI instance, IRQ/reset GPIOs, supplies and protocol. Do not reuse sweet's Goodix GT9896 driver. |
| WLAN | Strong public evidence points to Qualcomm WCN3990 using ath10k over SNOC. The SM7150 ath10k firmware map has a Surya-specific `bdf_j20g.bin` entry for `bus=snoc,qmi-board-id=ff,qmi-chip-id=30214,variant=xiaomi_surya`. Android also ships a `qca_cld` layout and `cnss-daemon`. | Confirm the physical handset reports the matching QMI board/chip IDs and WCN3990 compatible. Preserve per-device WLAN MAC/calibration from persist; never copy it into source control. |
| Storage | UFS 2.1 platform | Live UFS controller compatible, MMIO/IRQ/PHY/clock/reset mapping; do not carry over sweet's UFS constants blindly |

These baselines combine LineageOS's Surya device tree/catalogue, the Surya-specific mainline Linux port, the SM7150 ath10k firmware mapping and the upstream Linux MSM Adreno catalog. Public sources strongly narrow the targets, but the supplied handset's live DT and runtime IDs still decide which panel, firmware selector and GPU catalog entry may safely be used.

## GPU acceleration: Surya Adreno 618

The best implementation reference is [`joranv1/ios-sailfish`](https://github.com/joranv1/ios-sailfish). That project reports an XNU-side GPU driver plus a userspace Mesa/Freedreno stack behind an EAGL compatibility layer. It accelerates an Adreno 530 on Snapdragon 821. Its structure is reusable; its register values, firmware, GMU sequence, clocks, power rails, SMMU setup, and GPU revision assumptions are not.

The current upstream Linux `drivers/gpu/drm/msm/adreno/a6xx_catalog.c` contains an `qcom,sm7150` A6xx Gen1 entry with:

- GPU chip ID `0x06010800` and revision 618 in the corresponding Adreno 618 entry;
- `a630_sqe.fw` and `a630_gmu.bin` firmware names for the SM7150 entry;
- `a615_zap.mbn` on the SM7150 machine entry;
- the A615 hardware clock-gating table, A630 protection data, 512 KiB GMEM and 4 GiB virtual-address quirk in that entry.

Do not hard-code these values until the live device tree / KGSL sysfs and boot log confirm the chip ID and matching vendor firmware. The catalog has more than one relevant entry, so select the entry matching the actual `compatible` and revision rather than merging fields from nearby devices.

### Driver layers to implement

1. **Board discovery:** read the live DTB and vendor KGSL sysfs. Identify GPU compatible, register ranges, IRQs, GMU, SMMU/IOMMU streams, clock and regulator names, interconnect paths, reserved-memory regions and exact firmware files.
2. **XNU platform services:** implement only the Surya-specific RPMh/clock/regulator and SMMU plumbing needed by the GPU. The sweet RPM code is a reference for architecture, not a drop-in board driver.
3. **Kernel GPU driver:** power sequencing; GMU boot and message transport; firmware load; ring/queue setup; buffer-object allocation; IOMMU mapping; cache maintenance; command submission; fences/interrupts; reset and timeout recovery. Start with a diagnostic self-test, not SpringBoard.
4. **Display path:** retain CPU framebuffer presentation until the GPU can render and blit a known test pattern reliably. Then add a double-buffered present path and scaling.
5. **Userspace:** port the matching Mesa Freedreno Gallium/IR3 stack for the iOS arm64 userspace and implement the `sweetgl`-style EAGL shim. Validate OpenGL ES first. This route is not Metal acceleration; apps requiring Metal remain unsupported.
6. **Acceptance tests:** firmware load succeeds; GPU ID matches; command processor starts; small clear/blit test is correct; buffer mapping survives stress; no IOMMU faults; suspend/resume and GPU reset work; then CoreAnimation test app; finally SpringBoard.

**No driver source or firmware is fabricated in this audit.** Reusing Linux register sequences without the Surya live DTB and exact vendor firmware would be unsafe and likely hang or corrupt memory.

## Wi-Fi: WCN3990 over SNOC, not Sailfish's QCA6174/PCIe

The best target supported by public Surya evidence is Qualcomm WCN3990 using the ath10k SNOC transport. The SM7150 firmware repository's `board-2.json` maps `bus=snoc,qmi-board-id=ff,qmi-chip-id=30214,variant=xiaomi_surya` to `bdf_j20g.bin`; Karna has a separate `bdf_j20i.bin` mapping. This is a concrete Surya-specific board-data selector, not an interchangeable generic WCN3990 calibration file. The Pixel 4a SM7150 mainline port documents WCN3990 with ath10k firmware and board data, while upstream Linux has a dedicated `ath10k_snoc` HIF and QMI cold-boot / WLAN enable path.

LineageOS's downstream Android tree separately installs `firmware/wlan/qca_cld/wlan_mac.bin` from `/mnt/vendor/persist/wlan_mac.bin`, installs `WCNSS_qcom_cfg.ini` from `/vendor/etc/wifi/WCNSS_qcom_cfg.ini`, and includes `cnss-daemon`. That is the Android CLD/CNSS integration; it is **not** the driver to load into XNU. The Sailfish QCA6174/PCIe driver is also the wrong hardware transport. Keep the phone's `wlan_mac.bin`, board calibration and persist contents private and device-local.

The `bdf_j20g.bin` match is strong public evidence but still needs a live check: confirm the physical radio compatible and the QMI board/chip IDs before selecting it. Do not confuse the Surya global variant (`j20g`) with Karna (`j20i`).

### Driver layers to implement

1. **Confirm the handset identity:** Surya's public board-data match is `bus=snoc,qmi-board-id=ff,qmi-chip-id=30214,variant=xiaomi_surya` → `bdf_j20g.bin`. The same mapping distinguishes Karna (`bdf_j20i.bin`), so do not mix the two. Verify the live QMI board/chip IDs and radio compatible before using that selector.
2. **Use ath10k SNOC as the hardware reference:** the upstream driver has a dedicated WCN3990 SNOC HIF, copy-engine rings, interrupts, firmware boot and QMI cold-boot/WLAN enable sequencing. This is not PCIe; the Sailfish QCA6174/PCIe driver is the wrong transport.
3. **Firmware/board data:** locate the WCN3990 `firmware-5.bin`/board-2 data and per-device BDF from the phone's own vendor image or the documented Surya firmware package. Keep all proprietary blobs and the phone's `wlan_mac.bin`/calibration outside the repository. The public board mapping is a filename/selector reference, not a reason to publish the binary.
4. **XNU transport port:** implement the required SNOC resources (MMIO windows, CE registers/rings, IRQs, DMA/IOMMU mappings, regulators/clocks/reset) and QMI service handshake. Port the common ath10k HTC/WMI/HTT packet/control logic only after HIF and firmware boot work. Do not attempt to load an Android/Linux `.ko` into XNU.
5. **iOS networking:** implement scanning, association, key handling, TX/RX, interrupt moderation, suspend/resume and recovery; then expose an Apple80211-compatible IONetworking interface so `wifid`, `configd` and Settings can use it. Validate DHCP, DNS, reconnect and sustained traffic against one WPA2 test AP.

Use USB CDC-ECM (`ue0`) as the early SSH/network route while Wi-Fi is under development. The sweet source already has USB ECM device-mode code, but its notes show the iOS `configd` interface-recognition step was still a blocker. Confirm that Surya's USB controller / PHY / connector role matches before porting those registers.

## OpenSSH and Sileo

### OpenSSH (earlier milestone)

OpenSSH can be added after an IP interface is usable. Build a native arm64 package against the target iOS root's libraries, add a launchd plist, generate host keys on-device, disable password authentication by default, and allow public-key authentication only. Bind to the USB link during bring-up; do not expose a root SSH daemon on public Wi-Fi. Verify file ownership, launchd behavior and key permissions on the actual root image.

### Sileo (later milestone)

Sileo is a package manager UI, not a jailbreak or a complete bootstrap. It needs a compatible package environment (APT/dpkg, shell/core utilities, trust/signing and a package layout) and a supported tweak injection/runtime model. First establish reliable rootfs writes, package install/rollback and recovery. Then build a bootstrap for this exact iOS version and device port; only then test Sileo. Do not claim Sileo works just because its app bundle launches.

## Milestones and gates

| Gate | Deliverable | Pass condition |
| --- | --- | --- |
| S0 | Sanitized Surya hardware report | live DTB parsed; SoC, RAM, boot CPU, display/touch, UFS, GPU and WLAN nodes recorded |
| S1 | Surya boot shim / ADT design | memory map and interrupt/timer/PSCI details verified; no sweet board constants reused |
| S2 | Minimal XNU boot | kernel console + persistent logs; no rootfs or GUI requirement |
| S3 | Display + touch | correct panel output and input using detected Surya parts |
| S4 | Storage/rootfs | independent UFS path and safe test root; Android data protected until explicit go-ahead |
| S5 | OpenSSH over USB | key-only connection from host to iOS root |
| S6 | GPU GLES | Adreno 618 self-test, then EAGL/CoreAnimation |
| S7 | Native Wi-Fi | scan, WPA2 join, DHCP, DNS, reconnect, sustained transfer |
| S8 | Bootstrap + Sileo | package install/remove/rollback and Sileo launch verified |

## Data required next

Run `bash tools/collect-surya-hw.sh` from this repository on a Linux/WSL PC with ADB and `dtc` installed, with the POCO booted to Android or a rooted recovery. Upload the generated `surya-hw-*.tar.gz`. The collector is read-only and deliberately excludes the raw DTB, `/chosen`, serial/IMEI/MAC values, WLAN calibration, persist, modem partitions, firmware blobs and keys.

Do not flash a sweet image to Surya. Do not write to `boot`, `vendor_boot`, `dtbo`, `vbmeta`, `persist`, modem or recovery during this discovery stage.
