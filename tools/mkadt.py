#!/usr/bin/env python3
"""Build the minimal Apple Device Tree that the SWEET xnu needs to boot.

Only what the early boot path actually reads (see NOTES.md); every MMIO
address comes from the sweet live FDT. Usage:  mkadt.py OUT.adt [--dump] [--qemu] [--highmem]
"""
import hashlib, os, struct, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import adt  # noqa: E402

# Kernel-managed RAM: above every Qualcomm XPU carve-out (see NOTES.md)
PHYS_BASE = 0xb0000000
MEM_SIZE = 0x4d000000
# Panic log buffer, carved from the TOP of the dram range and exposed to XNU as
# /pram + /chosen/embedded-panic-log-size. Without it, pe_init.c's
# check_for_panic_log() leaves gPanicBase == 0, debug_log_init() bails out twice
# and the kernel hangs right after "kdp_core zlib memory" — reproduced on QEMU
# and independently on ios-fajita.
PANIC_LOG_SIZE = 0x100000
# --highmem (phone only): the whole upper DDR bank. The live FDT memory node is
# <0x80000000 2G>, <0x1_00000000 0xfcc00000>; every fixed reserved-memory
# carve-out is in the low bank and the dynamic pools are limited below 4G.
HIGH_PHYS_BASE = 0x100000000
HIGH_MEM_SIZE = 0xfcc00000
# /arm-io children are relative to this; it must not be 0 (serial_init bails)
SOC_BASE = 0x01000000

GICD, GICD_SIZE = 0x17a00000, 0x10000
GICR, GICR_SIZE = 0x17a60000, 0x100000
FB, FB_SIZE = 0x9c000000, 0x1700000
SWEET_ECID = 0x5357454554000001  # 'SWEET' + 1, synthetic
FB_W, FB_H, FB_STRIDE = 1080, 2400, 1080 * 4
# Internal UFS host (ufshc@1d84000 "ufs_mem"); QEMU virt has none
UFS, UFS_SIZE = 0x01d84000, 0x3000
TIMEBASE = 19200000
VTIMER_INTID = 19
# QEMU virt (-M virt,gic-version=3 -cpu cortex-a76): GICD/GICR and the generic timer's CNTFRQ
QEMU_GICD, QEMU_GICR, QEMU_TIMEBASE = 0x08000000, 0x080a0000, 62500000
QEMU_VTIMER_INTID = 27

BOOT_MANIFEST_HASH = hashlib.sha384(b'sweet boot manifest').digest()

# The iOS userland is the iPhone X (iPhone10,3 / D22AP) IPSW. MobileGestalt
# derives product type, device class, home-button-less UI, artwork etc. from
# the root identity and /product of the real D22AP device tree. That tree is
# an Apple artifact (kept out of git): extract it from the IPSW with
#   tools/remotezip.py URL DeviceTree.d22ap.im4p DIR
#   ipsw img4 im4p extract DIR/Firmware/all_flash/DeviceTree.d22ap.im4p -o d22ap.adt
D22AP_ADT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '../research/ipsw-x/d22ap.adt')


def d22ap_product(path=D22AP_ADT):
    """/product properties of the real D22AP tree, without the syscfg
    placeholders iBoot would fill in (flag bit set) and the node bookkeeping."""
    if not os.path.exists(path):
        print(f'warning: {path} missing, no /product node', file=sys.stderr)
        return None
    root, _ = adt.parse(open(path, 'rb').read())
    for c in root.children:
        if dict((k, v) for k, f, v in c.props).get('name') == b'product\0':
            return [(k, v) for k, f, v in c.props if not f and k not in ('name', 'AAPL,phandle')]
    raise SystemExit(f'{path}: no /product node')

u32 = lambda *v: struct.pack('<%dI' % len(v), *v)
u64 = lambda *v: struct.pack('<%dQ' % len(v), *v)
cstr = lambda s: s.encode() + b'\0'


def node(name, props=(), children=()):
    n = adt.Node()
    n.props = [('name', 0, cstr(name))] + [(k, 0, v) for k, v in props]
    n.children = list(children)
    return n


def build(seed=None, qemu=False, highmem=False, surya=False):
    """qemu=True: same tree, but with QEMU virt's GIC addresses and CNTFRQ (tools/qemu-sweet.py).
    surya=True: separate POCO X3 NFC (xiaomi,surya / qcom,sm7150-ac) board identity and hardware nodes."""
    phys_base, mem_size = (HIGH_PHYS_BASE, HIGH_MEM_SIZE) if highmem else (PHYS_BASE, MEM_SIZE)
    # Carve the panic log off the top so the kernel never allocates over it.
    panic_base = phys_base + mem_size - PANIC_LOG_SIZE
    mem_size -= PANIC_LOG_SIZE
    gicd, gicr, timebase = (QEMU_GICD, QEMU_GICR, QEMU_TIMEBASE) if qemu else (GICD, GICR, TIMEBASE)
    seed = seed if seed is not None else os.urandom(64)
    phandle = iter(range(1, 1000))
    ph = lambda: ('AAPL,phandle', u32(next(phandle)))
    board_name = 'surya' if surya else 'sweet'
    fw_ver = 'surya-shim' if surya else 'sweet-shim'
    ecid = 0x5355525941000001 if surya else SWEET_ECID
    manifest_hash = hashlib.sha384(b'surya boot manifest').digest() if surya else BOOT_MANIFEST_HASH

    chosen = node('chosen', [
        ph(),
        ('dram-base', u64(phys_base)),
        ('dram-size', u64(mem_size)),
        ('random-seed', seed),
        ('debug-enabled', u32(1)),
        ('embedded-panic-log-size', u32(PANIC_LOG_SIZE)),
        ('firmware-version', cstr(fw_ver)),
        ('system-firmware-version', cstr(fw_ver)),
        # iBoot's SHA-384 of the boot manifest; /sbin/mount -P 1 exits unless
        # it exists (bind mounts /private/preboot/<hex>/usr/standalone/firmware,
        # tolerating a missing directory). Fixed stand-in value.
        ('boot-manifest-hash', manifest_hash),
        # libimg4 (cryptexd) aborts "failed to get crypto algorithm" without
        # it; real A11+ device trees say sha2-384.
        ('crypto-hash-method', cstr('sha2-384')),
        # MobileGestalt's screen class: display-scale (u32, default 0) comes
        # from /chosen, the pixel size from IOMobileFramebuffer. Scale 0 makes
        # SpringBoard's FBSDisplayMode "infxinf@0x" invalid. 1080x2400 @3x =
        # 360x800 points (like iPhone X class devices).
        ('display-scale', u32(3)),
        # XNU derives IOPlatformUUID (gethostuuid) from these on arm; without
        # them CFPreferences cannot use kCFPreferencesCurrentHost (no ByHost
        # files), so e.g. DataMigration never records LastSystemVersion and
        # migrates on every boot. Synthetic ECID (not the phone's); chip-id
        # of the A11 that the iPhone X userland expects.
        ('unique-chip-id', struct.pack('<Q', ecid)),
        ('chip-id', u32(0x8015)),
        # Security status as on a dev-fused, undemoted board (tuple 0,0,1,1):
        # MobileGestalt reads these from /chosen, and mobileactivationd's
        # DeviceType then takes its native "Hactivation" branch (state
        # Activated without an activation record; no SEP, no baseband here).
        ('certificate-production-status', u32(0)),
        ('effective-production-status-ap', u32(0)),
        ('certificate-security-mode', u32(1)),
        ('effective-security-mode-sep', u32(1)),
    ], [node('memory-map', [ph()]),
        # Local boot policy (kern_csr.c): SIP relaxed like `csrutil disable`
        # (lp-sip0: untrusted kexts, unrestricted FS, task_for_pid, kernel
        # debugger, dtrace, nvram), lp-sip1: unauthenticated (unsealed) root.
        # The iOS shared cache is in no trust cache, so dyld can only map it
        # with CSR_ALLOW_UNRESTRICTED_FS (vm_unix.c shared region checks).
        node('asmb', [ph(), ('lp-sip0', u64(0x6f)), ('lp-sip1', u32(1))])])

    # SWEET/SURYA SMP: all eight cores in physical-core order (0-5 Cortex-A55,
    # 6-7 Cortex-A76), one homogeneous cluster. The kernel defaults to one
    # and uses cpus=N to select an initial prefix (N <= 8).
    # QEMU retains its original single-CPU tree: its MPIDRs differ from sweet.
    cpu_nodes = []
    for core in range(1 if qemu else 8):
        cpu_nodes.append(node(f'cpu{core}', [
            ph(),
            ('device_type', cstr('cpu')),
            ('compatible', cstr('qcom,kryo470') + cstr('ARM,v8')),
            ('reg', u32(core << 8)),  # actual MPIDR Aff1:Aff0, NOT logical ID
            ('cpu-id', u32(core)),   # descriptive: XNU assigns IDs by DT order
            ('cluster-id', u32(0)),  # descriptive; see ml_parse_cpu_topology
            ('cluster-type', u32(0)),  # homogeneous CLUSTER_TYPE_SMP, not AMP
            ('die-cluster-id', u32(0)),
            ('cluster-core-id', u32(core)),
            ('l2-cache-id', u32(core)),  # distinct per-core L2 nodes in live FDT
            ('l3-cache-id', u32(0)),     # shared L3
            ('state', cstr('running' if core == 0 else 'stopped')),
            ('timebase-frequency', u32(timebase)),
            ('clock-frequency', u32(2304000000 if core >= 6 else 1804800000)),
            ('bus-frequency', u32(100000000)),
            ('memory-frequency', u32(1866000000)),
            ('peripheral-frequency', u32(timebase)),
            ('fixed-frequency', u32(timebase)),
        ]))
    cpus = node('cpus', [ph(), ('#address-cells', u32(1)),
                         ('#size-cells', u32(0))], cpu_nodes)

    gic = node('gic', [
        ph(),
        ('compatible', cstr('arm,gic-v3')),
        ('interrupt-controller', b''),
        ('virtual-timer-intid', u32(QEMU_VTIMER_INTID if qemu else VTIMER_INTID)),
        ('reg', u64(gicd - SOC_BASE, GICD_SIZE, gicr - SOC_BASE, GICR_SIZE)),
    ])
    io_children = [gic,
        # No hardware: watchdogd checks IODeviceTree:/arm-io/wdt for no-pmu and
        # otherwise crashes trying to set the PMU boot stage (customer builds
        # ignore the -wdt_no_pmu boot-arg).
        node('wdt', [ph(), ('no-pmu', u32(1))]),
        # Main display: IOMobileFramebuffer.framework counts /arm-io children
        # with this device_type and reads the canvas size from the node
        # (the presented iPhone X size, see SweetFramebuffer.cpp);
        # the kernel's AppleCLCD matches the compatible string.
        node('disp0', [
            ph(),
            ('device_type', cstr('display-subsystem')),
            ('compatible', cstr('surya,display' if surya else 'sweet,display') + cstr('sweet,display')),
            ('panel-variants', cstr('dsi_nt36672c_huaxing_fhd_video_display')) if surya else ('panel-type', cstr('amoled')),
            ('canvas-width', u32(1125)),
            ('canvas-height', u32(2436)),
        ] + ([('lcdb-ldo-mv', u32(5700)), ('lcdb-ncp-mv', u32(5700)),
              ('lcdb-bst-mv', u32(5850)), ('backlight-max', u32(4095))] if surya else []))]
    if surya and not qemu:
        io_children += [
            node('gpu', [
                ph(),
                ('device_type', cstr('gpu')),
                ('compatible', cstr('qcom,adreno-618.0') + cstr('qcom,kgsl-3d0') + cstr('qcom,adreno')),
                ('chip-id', u32(0x06010800)),
                ('gmem-size', u32(0x80000)),  # 512 KiB GMEM
                ('highest-bank-bit', u32(14)),
                ('ubwc-mode', u32(2)),
                ('max-clock-hz', u32(825000000)),  # live dmesg: 180/700/825 MHz
                ('gmu-clock-hz', u32(200000000)),  # live dmesg: 19.2/200 MHz
                ('sqe-firmware', cstr('a630_sqe.fw')),
                ('gmu-firmware', cstr('a618_gmu.bin')),  # live /vendor/firmware/a618_gmu.bin
                ('zap-firmware', cstr('a615_zap.mdt')),  # split PIL: .mdt + .b00-.b02 + .elf
                ('smmu-base', u64(0x05040000)),
                ('gpucc-base', u64(0x05090000)),
                ('gpu-cx-gdsc', u64(0x0509106c)),
                ('gpu-gx-gdsc', u64(0x0509100c)),
                ('cx-dbgc-base', u64(0x05061000)),
                ('cx-misc-base', u64(0x0509e000)),
                ('pdc-cfg-base', u64(0x0b290000)),
                ('pdc-seq-base', u64(0x0b490000)),
                ('qfprom-base', u64(0x00780000)),
                ('gpu-region-base', u64(0x97715000)),
                ('gpu-region-size', u64(0x2000)),
                ('interrupts-spi', u32(0x12c, 0x130, 0x131)),  # 3d0, hfi, gmu
                ('reg', u64(0x05000000 - SOC_BASE, 0x40000, 0x0506a000 - SOC_BASE, 0x31000)),
            ]),
            node('wifi', [
                ph(),
                ('device_type', cstr('wlan')),
                ('compatible', cstr('qcom,wcn3990-wifi') + cstr('qcom,icnss')),
                ('bus-type', cstr('snoc')),
                ('qmi-chip-id', u32(30214)),
                ('qmi-board-id', u32(0xff)),
                ('board-variant', cstr('xiaomi_surya')),
                ('bdf-name', cstr('bdf_j20g.bin')),
                ('smmu-iova-base', u64(0xa0000000)),
                ('smmu-iova-size', u64(0x10000000)),
                ('smmu-iova-ipa', u64(0xb0000000)),
                ('wlan-msa-base', u64(0x97500000)),
                ('wlan-msa-size', u64(0x180000)),
                ('ce-irqs-spi', u32(0x19e, 0x19f, 0x1a0, 0x1a1, 0x1a2, 0x1a3,
                                    0x1a4, 0x1a5, 0x1a6, 0x1a7, 0x1a8, 0x1a9)),
                ('reg', u64(0x18800000 - SOC_BASE, 0x800000)),
            ]),
            node('bluetooth', [
                ph(),
                ('device_type', cstr('bluetooth')),
                ('compatible', cstr('qcom,wcn3990-bt') + cstr('qca,wcn3990')),
                ('transport', cstr('uart-hci')),
                ('uart-base', u64(0x0088c000)),
                ('uart-size', u64(0x4000)),
                ('uart-irq-spi', u32(0x25c)),
                ('wakeup-gpio', u32(41)),
                ('wakeup-byte', u32(0xfd)),
                ('nv-firmware', cstr('crnv21.bin')),
                ('rampatch-firmware', cstr('crbtfw21.tlv')),
            ]),
            node('modem', [
                ph(),
                ('device_type', cstr('baseband')),
                ('compatible', cstr('qcom,sm7150-mpss-pas') + cstr('qcom,pil-tz-generic')),
                ('ipc-transport', cstr('glink-qrtr-qmi')),
                ('data-interface', cstr('ipa-rmnet')),
                ('pas-id', u32(4)),
                ('smem-id', u32(0x1a5)),
                ('wdog-irq-spi', u32(0x10a)),
                ('modem-region-base', u64(0x8b000000)),
                ('modem-region-size', u64(0x08400000)),
                ('smem-base', u64(0x86000000)),
                ('smem-size', u64(0x00200000)),
                ('ipa-base', u64(0x01e00000)),
                ('ipa-size', u64(0x34000)),
                ('gsi-base', u64(0x01e04000)),
                ('gsi-size', u64(0x2c000)),
                ('ipa-hw-ver', u32(0x10)),
                ('ipa-firmware', cstr('ipa_fws.mdt')),  # live /vendor/firmware/ipa_fws.mdt/.b00-.b04
                ('ipa-irqs-spi', u32(0x137, 0x1b0)),
                ('reg', u64(0x04080000 - SOC_BASE, 0x100)),
            ]),
            node('touch', [
                ph(),
                ('device_type', cstr('touch')),
                ('compatible', cstr('novatek,NVT-ts-spi') + cstr('novatek,nt36xxx-spi') + cstr('novatek,nt36672c')),
                ('bus-type', cstr('spi-geni')),
                ('panel-variant', cstr('huaxing')),
                ('spi-base', u64(0x00880000)),
                ('spi-size', u64(0x4000)),
                ('spi-max-freq', u32(8000000)),
                ('spi-irq-spi', u32(0x259)),
                ('reset-gpio', u32(8)),
                ('irq-gpio', u32(9)),
                ('swrst-n8-addr', u32(0x3f0fe)),
                ('spi-rd-fast-addr', u32(0x3f310)),
                ('fw-huaxing', cstr('novatek_ts_huaxing_fw.bin')),
                ('fw-tianma', cstr('novatek_ts_tianma_fw.bin')),
            ]),
        ]
    arm_io = node('arm-io', [
        ph(),
        ('device_type', cstr(f'{board_name}-io')),
        ('compatible', cstr(f'{board_name}-io') + cstr('sweet-io') + cstr('arm-io')),
        ('#address-cells', u32(2)),
        ('#size-cells', u32(2)),
        ('ranges', u64(0, SOC_BASE, 0x100000000 - SOC_BASE)),
    ], io_children)

    fbcon = node('sweet-fbcon', [
        ph(),
        ('reg', u64(FB, FB_SIZE)),
        ('width', u32(FB_W)),
        ('height', u32(FB_H)),
        ('stride', u32(FB_STRIDE)),
    ])

    # bsd/dev/sweet_ufs.c: the UFS host ABL leaves running (absolute physical reg).
    ufs = node('sweet-ufs', [
        ph(),
        ('compatible', cstr('qcom,ufshc')),
        ('reg', u64(UFS, UFS_SIZE)),
    ])

    # pmap_compute_max_asids requires the node even when no overrides are set.
    # An absent pmap-max-asids property selects XNU's own MAX_ASIDS default.
    # No effaceable storage: keybagd then reads /private/var/keybags/systembag.kb
    # as a plain plist instead of decrypting it with the effaceable key.
    defaults = node('defaults', [ph(), ('no-effaceable-storage', u32(1))])

    # MobileGestalt HomeButtonType = IODeviceTree:/buttons home-button-type
    # (D22AP: 2, no Home button; absent = 0 = Home-button device).
    buttons = node('buttons', [
        ph(),
        ('button-names', cstr('volup') + cstr('voldown') + cstr('hold')),
        ('home-button-type', u32(2)),
        ('opposed-power-vol-buttons', u32(1)),
    ])

    product_props = d22ap_product()
    product = [node('product', [ph()] + product_props)] if product_props else []

    # Panic log region. /pram reg = <phys size>; it sits just above the
    # dram-size we expose, so XNU maps it but never allocates into it.
    pram = node('pram', [ph(), ('reg', u64(panic_base) + u64(PANIC_LOG_SIZE))])

    # Identity of the iPhone X whose userland runs here: compatible[0] is
    # hw.model/hw.target (D22AP), model is hw.machine/hw.product
    # (iPhone10,3). 'xiaomi,sweet' stays for SweetPlatformExpert matching.
    compat = (cstr('D22AP') + cstr('iPhone10,3') + cstr('xiaomi,surya') +
              cstr('qcom,sm7150-ac') + cstr('qcom,sm7150') + cstr('AppleARM')) if surya else (
              cstr('D22AP') + cstr('iPhone10,3') + cstr('xiaomi,sweet') + cstr('qcom,sm7150') + cstr('AppleARM'))
    return node('device-tree', [
        ph(),
        ('compatible', compat),
        ('model', cstr('iPhone10,3')),
        ('target-type', cstr('D22')),
        ('target-sub-type', cstr('D22AP')),
        ('manufacturer', cstr('Apple Inc.')),
        ('#address-cells', u32(2)),
        ('#size-cells', u32(2)),
    ], [chosen, defaults, cpus, arm_io, fbcon, buttons, pram] + product + ([] if qemu else [ufs]))


if __name__ == '__main__':
    root = build(qemu='--qemu' in sys.argv, highmem='--highmem' in sys.argv, surya='--surya' in sys.argv)
    blob = adt.serialize(root)
    open(sys.argv[1], 'wb').write(blob)
    if '--dump' in sys.argv:
        adt.dump(adt.parse(blob)[0])
    print(f'{sys.argv[1]}: {len(blob)} bytes', file=sys.stderr)
