#!/usr/bin/env python3
"""Host-side unit tests for Surya ADT generation and repository tools."""
import os
import sys
import tempfile

TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, TOOLS_DIR)

import adt  # noqa: E402
import mkadt  # noqa: E402


def find_child(node, name):
    target = name.encode() + b"\0"
    for child in node.children:
        props = {k: v for k, _, v in child.props}
        if props.get("name") == target:
            return child
    return None


def props_map(node):
    return {k: v for k, _, v in node.props}


def test_surya_adt():
    root = mkadt.build(seed=b"\x01" * 64, qemu=False, highmem=True, surya=True)
    blob = adt.serialize(root)
    parsed, _ = adt.parse(blob)

    p = props_map(parsed)
    assert b"xiaomi,surya\0" in p["compatible"], "missing xiaomi,surya compatible"
    assert b"qcom,sm7150-ac\0" in p["compatible"], "missing qcom,sm7150-ac compatible"

    arm_io = find_child(parsed, "arm-io")
    assert arm_io is not None, "missing /arm-io"

    for name in ("disp0", "gpu", "wifi", "bluetooth", "modem", "touch", "gic", "wdt"):
        c = find_child(arm_io, name)
        assert c is not None, f"missing /arm-io/{name}"

    import struct
    disp0 = props_map(find_child(arm_io, "disp0"))
    assert struct.unpack("<I", disp0["lcdb-ldo-mv"])[0] == 5700
    assert struct.unpack("<I", disp0["backlight-max"])[0] == 4095

    gpu = props_map(find_child(arm_io, "gpu"))
    assert b"qcom,adreno-618.0\0" in gpu["compatible"]
    assert gpu["sqe-firmware"] == b"a630_sqe.fw\0"
    assert gpu["gmu-firmware"] == b"a618_gmu.bin\0"
    assert gpu["zap-firmware"] == b"a615_zap.mdt\0"
    assert struct.unpack("<I", gpu["max-clock-hz"])[0] == 825000000
    assert struct.unpack("<I", gpu["gmu-clock-hz"])[0] == 200000000
    assert struct.unpack("<Q", gpu["gpu-cx-gdsc"])[0] == 0x0509106c
    assert struct.unpack("<Q", gpu["gpu-gx-gdsc"])[0] == 0x0509100c
    assert struct.unpack("<I", gpu["highest-bank-bit"])[0] == 14
    assert struct.unpack("<I", gpu["ubwc-mode"])[0] == 2

    wifi = props_map(find_child(arm_io, "wifi"))
    assert wifi["bus-type"] == b"snoc\0"
    assert wifi["board-variant"] == b"xiaomi_surya\0"
    assert wifi["bdf-name"] == b"bdf_j20g.bin\0"
    assert struct.unpack("<Q", wifi["smmu-iova-base"])[0] == 0xa0000000
    assert struct.unpack("<Q", wifi["smmu-iova-ipa"])[0] == 0xb0000000
    assert struct.unpack("<Q", wifi["wlan-msa-base"])[0] == 0x97500000
    assert len(wifi["ce-irqs-spi"]) == 12 * 4

    bt = props_map(find_child(arm_io, "bluetooth"))
    assert b"qcom,wcn3990-bt\0" in bt["compatible"]
    assert bt["transport"] == b"uart-hci\0"
    assert struct.unpack("<Q", bt["uart-base"])[0] == 0x0088c000
    assert struct.unpack("<I", bt["wakeup-gpio"])[0] == 41
    assert struct.unpack("<I", bt["wakeup-byte"])[0] == 0xfd

    modem = props_map(find_child(arm_io, "modem"))
    assert b"qcom,sm7150-mpss-pas\0" in modem["compatible"]
    assert struct.unpack("<I", modem["pas-id"])[0] == 4
    assert struct.unpack("<Q", modem["ipa-base"])[0] == 0x01e00000
    assert struct.unpack("<Q", modem["gsi-base"])[0] == 0x01e04000
    assert struct.unpack("<Q", modem["modem-region-base"])[0] == 0x8b000000

    touch = props_map(find_child(arm_io, "touch"))
    assert b"novatek,NVT-ts-spi\0" in touch["compatible"]
    assert touch["panel-variant"] == b"huaxing\0"
    assert struct.unpack("<Q", touch["spi-base"])[0] == 0x00880000
    assert struct.unpack("<I", touch["reset-gpio"])[0] == 8
    assert struct.unpack("<I", touch["irq-gpio"])[0] == 9
    assert struct.unpack("<I", touch["swrst-n8-addr"])[0] == 0x3f0fe
    assert struct.unpack("<I", touch["spi-rd-fast-addr"])[0] == 0x3f310

    # Ensure sweet default remains unchanged
    sweet_root = mkadt.build(seed=b"\x02" * 64, qemu=False, highmem=True, surya=False)
    sweet_blob = adt.serialize(sweet_root)
    sweet_parsed, _ = adt.parse(sweet_blob)
    sp = props_map(sweet_parsed)
    assert b"xiaomi,sweet\0" in sp["compatible"]
    assert b"xiaomi,surya\0" not in sp["compatible"]

    with tempfile.NamedTemporaryFile(delete=False) as tf:
        tf.write(blob)
        out_path = tf.name
    try:
        assert os.path.getsize(out_path) == len(blob)
    finally:
        os.unlink(out_path)

    print(f"PASS: surya ADT ({len(blob)} bytes) and sweet regression ({len(sweet_blob)} bytes)")


if __name__ == "__main__":
    test_surya_adt()
