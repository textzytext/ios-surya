#!/usr/bin/env python3
"""Pure-Python Android boot image v2 builder (matches shim/build.sh layout).

Zero external mkbootimg / cpio dependency.
Usage:
  mkbootv2.py --kernel Image --dtb live.dtb --out boot.img [--ramdisk payload.bin] [--cmdline "console=null"]
"""
import argparse
import gzip
import hashlib
import os
import struct
import sys


def align_up(n, pagesize):
    return (n + pagesize - 1) // pagesize * pagesize


def pad(data, pagesize):
    rem = len(data) % pagesize
    return data if rem == 0 else data + b"\x00" * (pagesize - rem)


def empty_newc_cpio_gz():
    # Minimal valid newc cpio archive containing only "." and "TRAILER!!!"
    def entry(name, mode=0):
        name_b = name.encode("ascii") + b"\x00"
        hdr = (
            "070701"
            f"{0:08x}{mode:08x}{0:08x}{0:08x}{1:08x}{0:08x}{0:08x}"
            f"{0:08x}{0:08x}{0:08x}{0:08x}{len(name_b):08x}{0:08x}"
        ).encode("ascii")
        rec = hdr + name_b
        pad_len = (-len(rec)) % 4
        return rec + b"\x00" * pad_len

    raw = entry(".", 0o040755) + entry("TRAILER!!!", 0)
    return gzip.compress(raw, mtime=0)


def encode_os_version(os_ver="17.0.0", patch_level="2035-06"):
    major, minor, patch = [int(x) for x in os_ver.split(".")]
    year, month = [int(x) for x in patch_level.split("-")]
    a = (major << 14) | (minor << 7) | patch
    b = ((year - 2000) << 4) | month
    return (a << 11) | b


def build_boot_v2(kernel, ramdisk, dtb, cmdline="console=null",
                  base=0, kernel_off=0x8000, ramdisk_off=0x1000000,
                  tags_off=0x100, dtb_off=0x1f00000, pagesize=4096,
                  os_version="17.0.0", os_patch_level="2035-06",
                  os_val_override=None):
    kernel_addr = base + kernel_off
    ramdisk_addr = base + ramdisk_off
    tags_addr = base + tags_off
    dtb_addr = base + dtb_off
    os_val = os_val_override if os_val_override is not None else encode_os_version(os_version, os_patch_level)

    h = hashlib.sha1()
    for blob in (kernel, ramdisk, b"", dtb):
        h.update(blob)
        h.update(struct.pack("<I", len(blob)))
    img_id = h.digest() + b"\x00" * 12

    cmd_b = cmdline.encode("ascii")
    if len(cmd_b) > 511:
        raise ValueError("cmdline too long for boot_img_hdr_v2")
    cmdline_pad = cmd_b + b"\x00" * (512 - len(cmd_b))
    extra_cmdline = b"\x00" * 1024
    name = b"\x00" * 16

    header_size = 1660  # sizeof(boot_img_hdr_v2)
    hdr = struct.pack(
        "<8s10I16s512s32s1024sIQIIQ",
        b"ANDROID!",
        len(kernel), kernel_addr,
        len(ramdisk), ramdisk_addr,
        0, 0,  # second_size, second_addr
        tags_addr,
        pagesize,
        2,  # header_version
        os_val,
        name,
        cmdline_pad,
        img_id,
        extra_cmdline,
        0, 0,  # recovery_dtbo_size, recovery_dtbo_offset
        header_size,
        len(dtb), dtb_addr,
    )
    assert len(hdr) == 1660, f"unexpected v2 header len {len(hdr)}"

    return (
        pad(hdr, pagesize)
        + pad(kernel, pagesize)
        + pad(ramdisk, pagesize)
        + pad(dtb, pagesize)
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--kernel", required=True)
    ap.add_argument("--dtb", required=True)
    ap.add_argument("--ramdisk", default=None)
    ap.add_argument("--cmdline", default="console=null")
    ap.add_argument("--gzip", action="store_true", help="Gzip-compress kernel (matches stock surya boot.img)")
    ap.add_argument("--os-version-raw", default=None, help="Raw hex os_version field (e.g. 0x220001aa)")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    kernel = open(args.kernel, "rb").read()
    if args.gzip:
        kernel = gzip.compress(kernel, compresslevel=9, mtime=0)
    dtb = open(args.dtb, "rb").read()
    ramdisk = open(args.ramdisk, "rb").read() if args.ramdisk else empty_newc_cpio_gz()
    os_raw = int(args.os_version_raw, 0) if args.os_version_raw else None

    img = build_boot_v2(kernel, ramdisk, dtb, cmdline=args.cmdline, os_val_override=os_raw)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    open(args.out, "wb").write(img)
    print(f"Wrote {args.out}: {len(img)} bytes (kernel={len(kernel)}{' gz' if args.gzip else ''} ramdisk={len(ramdisk)} dtb={len(dtb)})")


if __name__ == "__main__":
    main()
