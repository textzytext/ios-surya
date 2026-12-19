#!/usr/bin/env python3
"""Compile and execute real host-side unit tests for all 5 Surya XNU C drivers
extracted directly from xnu/patches/0082..0086.

Also verifies that every unified-diff hunk header matches its exact line count
and has pure LF line endings.
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATCH_DIR = os.path.join(REPO_ROOT, "xnu", "patches")

DRIVER_PATCHES = [
    ("0082-surya-board-detect.patch", "bsd/dev/surya_board.c"),
    ("0083-surya-nt36xxx-touch.patch", "bsd/dev/surya_touch.c"),
    ("0084-surya-adreno618-driver.patch", "bsd/dev/surya_adreno.c"),
    ("0085-surya-wcn3990-wifi-bt.patch", "bsd/dev/surya_wcn3990.c"),
    ("0086-surya-modem-qmi-scaffold.patch", "bsd/dev/surya_modem.c"),
]


def fix_or_check_hunk_counts(patch_path):
    raw = open(patch_path, "rb").read()
    assert b"\r" not in raw, f"CRLF detected in {patch_path}"
    lines = raw.decode("utf-8").splitlines()
    i = 0
    while i < len(lines):
        m = re.match(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", lines[i])
        if m:
            exp_old = int(m.group(2)) if m.group(2) is not None else 1
            exp_new = int(m.group(4)) if m.group(4) is not None else 1
            i += 1
            got_old = 0
            got_new = 0
            while i < len(lines) and not lines[i].startswith(("@@ ", "--- ", "+++ ")):
                if lines[i].startswith(" "):
                    got_old += 1
                    got_new += 1
                elif lines[i].startswith("-"):
                    got_old += 1
                elif lines[i].startswith("+"):
                    got_new += 1
                i += 1
            if got_old != exp_old or got_new != exp_new:
                raise AssertionError(
                    f"{os.path.basename(patch_path)}: hunk {m.group(0)} count mismatch: "
                    f"expected -{exp_old}/+{exp_new}, got -{got_old}/+{got_new}"
                )
            continue
        i += 1


def extract_c(patch_name, c_relpath):
    lines = open(os.path.join(PATCH_DIR, patch_name), "r", encoding="utf-8").read().splitlines()
    out = []
    take = False
    for line in lines:
        if line.startswith("+++ b/" + c_relpath):
            take = True
            continue
        if line.startswith("--- ") or line.startswith("+++ "):
            take = False
            continue
        if take and line.startswith("+"):
            out.append(line[1:])
    if not out:
        raise AssertionError(f"Failed to extract {c_relpath} from {patch_name}")
    return "\n".join(out) + "\n"


def main():
    for fn in sorted(os.listdir(PATCH_DIR)):
        if fn.startswith("008") and fn.endswith(".patch"):
            fix_or_check_hunk_counts(os.path.join(PATCH_DIR, fn))
    print("PASS: all 008x patch hunk headers match exact line counts (pure LF)")

    cc = shutil.which("gcc") or shutil.which("aarch64-linux-gnu-gcc")
    if not cc:
        print("SKIP: no gcc available on PATH to execute C driver tests")
        return 0
    if os.name == "nt":
        print("SKIP: run inside WSL/Linux to compile and run C unit harness")
        return 0

    tmp = tempfile.mkdtemp(prefix="surya_drv_test_")
    try:
        inc = os.path.join(tmp, "inc")
        for sub in ("sys", "kern", "libkern", "pexpert"):
            os.makedirs(os.path.join(inc, sub), exist_ok=True)

        open(os.path.join(inc, "sys/param.h"), "w").write("""
#pragma once
#include <stdint.h>
#include <stddef.h>
#include <stdbool.h>
typedef uintptr_t vm_offset_t;
typedef size_t vm_size_t;
typedef int kern_return_t;
typedef void *thread_t;
typedef int wait_result_t;
typedef void (*thread_continue_t)(void *, wait_result_t);
#define KERN_SUCCESS 0
#define THREAD_NULL ((thread_t)0)
#define THREAD_UNINT 2
#define THREAD_CONTINUE_NULL ((thread_continue_t)0)
#define NSEC_PER_MSEC 1000000ULL
#define kSuccess 0
""")
        open(os.path.join(inc, "sys/systm.h"), "w").write("""
#pragma once
#include <sys/param.h>
#include <stdio.h>
#include <string.h>
size_t strlcpy(char *dst, const char *src, size_t sz);
char *strnstr(const char *hay, const char *needle, size_t len);
""")
        open(os.path.join(inc, "sys/errno.h"), "w").write("""
#pragma once
#define EINVAL 22
#define ENODEV 19
#define ENOMEM 12
#define ENOENT 2
#define ENOTSUP 45
""")
        open(os.path.join(inc, "kern/clock.h"), "w").write(
            "#pragma once\n#include <sys/param.h>\nvoid clock_interval_to_deadline(uint32_t, uint32_t, uint64_t *);\n"
        )
        open(os.path.join(inc, "kern/thread.h"), "w").write(
            "#pragma once\n#include <sys/param.h>\nkern_return_t kernel_thread_start(thread_continue_t, void *, thread_t *);\nvoid thread_deallocate(thread_t);\n"
        )
        open(os.path.join(inc, "kern/sched_prim.h"), "w").write(
            "#pragma once\n#include <sys/param.h>\nwait_result_t assert_wait_deadline(void *, int, uint64_t);\nwait_result_t thread_block(thread_continue_t);\n"
        )
        open(os.path.join(inc, "libkern/libkern.h"), "w").write("#pragma once\n#include <sys/systm.h>\n")
        open(os.path.join(inc, "pexpert/device_tree.h"), "w").write("""
#pragma once
#include <sys/param.h>
typedef void *DTEntry;
int SecureDTLookupEntry(const DTEntry, const char *, DTEntry *);
int SecureDTGetProperty(const DTEntry, const char *, void const **, unsigned int *);
""")
        open(os.path.join(inc, "pexpert/pexpert.h"), "w").write(
            "#pragma once\n#include <sys/param.h>\nint PE_parse_boot_argn(const char *, void *, int);\n"
        )

        c_files = []
        for pfn, cpath in DRIVER_PATCHES:
            out_c = os.path.join(tmp, os.path.basename(cpath))
            src = extract_c(pfn, cpath)
            open(out_c, "w").write(src)
            c_files.append(out_c)

        # First verify pure unmodified ARM64 C syntax + barriers + -Werror if cross-gcc exists
        arm_cc = shutil.which("aarch64-linux-gnu-gcc")
        if arm_cc:
            for cf in c_files:
                ares = subprocess.run(
                    [arm_cc, "-fsyntax-only", "-Wall", "-Wextra", "-Werror",
                     "-Wmissing-prototypes", "-Wformat=2",
                     "-DARM64_BOARD_CONFIG_SWEET=1", "-I", inc, cf],
                    capture_output=True, text=True,
                )
                if ares.returncode != 0:
                    print(f"ARM64 SYNTAX FAILED ({os.path.basename(cf)}):\n" + ares.stderr, file=sys.stderr)
                    return 1
            print(f"PASS: ARM64 -Werror -Wmissing-prototypes -Wformat=2 on {len(c_files)} drivers")

        # For x86_64 host execution, neutralize ARM64 barrier asm in temp copies only
        host_c_files = []
        for cf in c_files:
            txt = open(cf, "r", encoding="utf-8").read()
            txt = re.sub(r'__asm__\s+volatile\("(?:dmb|dsb)[^"]*"\s*:::\s*"memory"\);', '((void)0);', txt)
            hcf = cf + ".host.c"
            open(hcf, "w", encoding="utf-8").write(txt)
            host_c_files.append(hcf)

        harness = os.path.join(tmp, "test_main.c")
        open(harness, "w").write("""
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <stdbool.h>
#include <sys/param.h>
#include <sys/systm.h>
#include <sys/errno.h>
#include <kern/clock.h>
#include <kern/thread.h>
#include <kern/sched_prim.h>
#include <pexpert/device_tree.h>
#include <pexpert/pexpert.h>

vm_offset_t ml_io_map(vm_offset_t pa, vm_size_t sz);
void sweet_hid_touch(int f, int d, int x, int y);

size_t strlcpy(char *dst, const char *src, size_t sz) {
    size_t n = strlen(src);
    if (sz) {
        size_t cp = n < sz - 1 ? n : sz - 1;
        memcpy(dst, src, cp);
        dst[cp] = '\\0';
    }
    return n;
}
char *strnstr(const char *hay, const char *needle, size_t len) {
    size_t nlen = strlen(needle);
    if (!nlen) return (char *)hay;
    for (size_t i = 0; i + nlen <= len && hay[i]; i++) {
        if (memcmp(hay + i, needle, nlen) == 0) return (char *)(hay + i);
    }
    return NULL;
}

static const char *mock_root_compat = "D22AP\\0xiaomi,surya\\0qcom,sm7150-ac\\0";
static unsigned int mock_root_compat_len = 33;
static const char *mock_wifi_variant = "xiaomi_surya";
static uint32_t mock_qmi_chip = 30214u;
static uint32_t mock_qmi_board = 0xffu;

int SecureDTLookupEntry(const DTEntry base, const char *path, DTEntry *out) {
    (void)base;
    if (strcmp(path, "/") == 0) { *out = (void *)1; return 0; }
    if (strcmp(path, "/arm-io/touch") == 0) { *out = (void *)2; return 0; }
    if (strcmp(path, "/arm-io/gpu") == 0) { *out = (void *)3; return 0; }
    if (strcmp(path, "/arm-io/wifi") == 0) { *out = (void *)4; return 0; }
    if (strcmp(path, "/arm-io/bluetooth") == 0) { *out = (void *)5; return 0; }
    if (strcmp(path, "/arm-io/modem") == 0) { *out = (void *)6; return 0; }
    return -1;
}
int SecureDTGetProperty(const DTEntry node, const char *name, void const **val, unsigned int *len) {
    uintptr_t id = (uintptr_t)node;
    if (id == 1 && strcmp(name, "compatible") == 0) {
        *val = mock_root_compat; *len = mock_root_compat_len; return 0;
    }
    if (id == 4 && strcmp(name, "board-variant") == 0) {
        *val = mock_wifi_variant; *len = (unsigned int)strlen(mock_wifi_variant); return 0;
    }
    if (id == 4 && strcmp(name, "qmi-chip-id") == 0) {
        *val = &mock_qmi_chip; *len = 4; return 0;
    }
    if (id == 4 && strcmp(name, "qmi-board-id") == 0) {
        *val = &mock_qmi_board; *len = 4; return 0;
    }
    return -1;
}
int PE_parse_boot_argn(const char *arg, void *buf, int len) { (void)arg; (void)buf; (void)len; return 0; }
vm_offset_t ml_io_map(vm_offset_t pa, vm_size_t sz) { (void)pa; (void)sz; return 0; }
void clock_interval_to_deadline(uint32_t i, uint32_t s, uint64_t *d) { (void)i; (void)s; *d = 0; }
kern_return_t kernel_thread_start(thread_continue_t c, void *a, thread_t *t) { (void)c; (void)a; *t = NULL; return 0; }
void thread_deallocate(thread_t t) { (void)t; }
wait_result_t assert_wait_deadline(void *e, int f, uint64_t d) { (void)e; (void)f; (void)d; return 0; }
wait_result_t thread_block(thread_continue_t c) { (void)c; return 0; }

struct touch_evt { int f, d, x, y; };
static struct touch_evt evts[32];
static int nevt;
void sweet_hid_touch(int f, int d, int x, int y) {
    assert(nevt < 32);
    evts[nevt++] = (struct touch_evt){f, d, x, y};
}

extern bool surya_is_board(void);
extern void surya_board_init(void);
extern int surya_nt36xxx_parse_report(const uint8_t *buf, size_t len);
extern int surya_nt36xxx_spi_set_page_frame(uint32_t addr, uint8_t out[4]);
struct surya_gpu_submit_req { uint64_t cmd_iova; uint32_t cmd_dwords; uint32_t out_fence; };
extern int surya_gpu_bo_alloc(uint64_t size, uint32_t flags, uint32_t *out_handle);
extern int surya_gpu_submit(struct surya_gpu_submit_req *req);
extern int wcn3990_h4_frame_build(uint8_t pkt_type, const uint8_t *payload, size_t len, uint8_t *out, size_t out_cap);
struct qrtr_hdr_v1 { uint32_t version, type, src_node_id, src_port_id, confirm_rx, size, dst_node_id, dst_port_id; } __attribute__((packed));
struct rmnet_map_header { uint8_t pad_len:6, reserved_bit:1, cd_bit:1; uint8_t mux_id; uint16_t pkt_len; } __attribute__((packed));
extern int surya_qrtr_pack_hdr(struct qrtr_hdr_v1 *, uint32_t, uint32_t, uint32_t, uint32_t, uint32_t, uint32_t);
extern int surya_rmnet_pack_hdr(struct rmnet_map_header *, uint8_t, uint16_t, bool, uint8_t);

int main(void) {
    assert(surya_is_board() == true);
    surya_board_init();

    /* Touch report: short buffer rejected */
    uint8_t short_buf[10] = {0};
    assert(surya_nt36xxx_parse_report(short_buf, sizeof(short_buf)) == EINVAL);

    /* Touch report: 1 finger down at (540, 1200) -> slot 0 */
    uint8_t rep[65] = {0};
    int x = 540, y = 1200;
    rep[1] = (1u << 3) | 0x01u;
    rep[2] = (uint8_t)(x >> 4);
    rep[3] = (uint8_t)(y >> 4);
    rep[4] = (uint8_t)(((x & 0xf) << 4) | (y & 0xf));
    nevt = 0;
    assert(surya_nt36xxx_parse_report(rep, sizeof(rep)) == 0);
    assert(nevt == 1 && evts[0].f == 0 && evts[0].d == 1 && evts[0].x == 540 && evts[0].y == 1200);

    /* Lift off */
    memset(rep, 0, sizeof(rep));
    nevt = 0;
    assert(surya_nt36xxx_parse_report(rep, sizeof(rep)) == 0);
    assert(nevt == 1 && evts[0].f == 0 && evts[0].d == 0);

    /* NT36xxx page frame */
    uint8_t pf[4] = {0};
    assert(surya_nt36xxx_spi_set_page_frame(0x3f0fe, pf) == 0);
    assert(pf[0] == 0xff && pf[1] == 0x07 && pf[2] == 0xe1 && pf[3] == 0x00);

    /* Adreno safety: disabled by default */
    uint32_t h = 0;
    assert(surya_gpu_bo_alloc(4096, 0, &h) == ENODEV);
    struct surya_gpu_submit_req req = {0, 16, 0};
    assert(surya_gpu_submit(&req) == ENOTSUP);

    /* BT H4 frame builder */
    uint8_t payload[3] = {0x03, 0x0c, 0x00};
    uint8_t frame[8] = {0};
    assert(wcn3990_h4_frame_build(0x01, payload, 3, frame, sizeof(frame)) == 0);
    assert(frame[0] == 0x01 && frame[1] == 0x03 && frame[2] == 0x0c && frame[3] == 0x00);
    assert(wcn3990_h4_frame_build(0x99, payload, 3, frame, sizeof(frame)) == EINVAL);
    assert(wcn3990_h4_frame_build(0x01, payload, 3, frame, 2) == EINVAL);

    /* QRTR + RmNet MAP wire headers */
    struct qrtr_hdr_v1 qh;
    assert(surya_qrtr_pack_hdr(&qh, 1, 0, 100, 1, 2, 16) == 0);
    assert(qh.version == 1 && qh.type == 1 && qh.src_port_id == 100 && qh.dst_node_id == 1 && qh.size == 16);
    struct rmnet_map_header rh;
    assert(surya_rmnet_pack_hdr(&rh, 3, 0x0123, true, 2) == 0);
    assert(rh.mux_id == 3 && rh.cd_bit == 1 && rh.pad_len == 2 && rh.pkt_len == 0x2301);

    printf("ALL SURYA DRIVER UNIT TESTS PASSED!\\n");
    return 0;
}
""")
        bin_path = os.path.join(tmp, "test_surya")
        cmd = [
            cc, "-Wall", "-Wextra", "-Werror", "-Wmissing-prototypes", "-Wformat=2",
            "-DARM64_BOARD_CONFIG_SWEET=1", "-I", inc, harness, *host_c_files, "-o", bin_path
        ]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0:
            print("COMPILE FAILED:\n" + res.stderr, file=sys.stderr)
            return 1
        run = subprocess.run([bin_path], capture_output=True, text=True)
        print(run.stdout, end="")
        if run.returncode != 0:
            print("TEST FAILED:\n" + run.stderr, file=sys.stderr)
            return 1
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
