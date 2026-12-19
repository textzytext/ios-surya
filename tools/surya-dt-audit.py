#!/usr/bin/env python3
"""Extract hardware-relevant nodes from a decompiled Surya device tree.

Usage:
  python3 tools/surya-dt-audit.py live.sanitized.dts [--json OUT.json]

This is a read-only inspection aid. It deliberately ignores serial numbers,
MAC addresses, bootargs, chosen-node identity, and calibration data.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

INTERESTING = re.compile(
    r"gpu|kgsl|adreno|gmu|wlan|wifi|cnss|wcn|ath10k|snoc|qmi|qcom,icnss|panel|dsi|display|"
    r"touch|novatek|goodix|focal|ufs|smmu|iommu|rpmh|rpm|clock|"
    r"reserved-memory|memory@|interrupt-controller|gpio|tlmm",
    re.IGNORECASE,
)
SAFE_PROPS = {
    "compatible", "reg", "reg-names", "interrupts", "interrupt-names",
    "clocks", "clock-names", "assigned-clocks", "assigned-clock-rates",
    "power-domains", "power-domain-names", "resets", "reset-names",
    "iommus", "memory-region", "status", "qcom,msm-bus,vectors-KBps",
    "qcom,bus-width", "qcom,phy-type", "qcom,board-id", "qcom,msm-id",
    "qcom,soc-version", "qcom,platform-id", "qcom,instance-id",
    "qcom,qmi-board-id", "qcom,qmi-chip-id", "qcom,chip-id",
    "qcom,board-name", "qcom,variant", "qcom,bus-type",
    "qcom,firmware-name", "firmware-name", "vdd-supply", "vddcx-supply",
    "vdd_mx-supply", "vdd-gfx-supply", "label", "device_type",
    "#address-cells", "#size-cells", "ranges", "dma-ranges",
}
SENSITIVE_NAME = re.compile(r"serial|imei|imsi|mac-address|local-mac|wifi_mac|bootargs|androidboot|unique-id|bluetooth", re.I)


def parse_dts(path: Path) -> list[dict]:
    text = path.read_text(errors="replace")
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    stack: list[str] = []
    nodes: list[dict] = []
    current = None

    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("//") or line.startswith("/dts-v1") or line.startswith("/plugin"):
            continue
        # A node declaration, including an optional label.
        m = re.match(r"(?:(?:[A-Za-z0-9_]+)\s*:\s*)?([A-Za-z0-9,._@+\-]+)\s*\{\s*$", line)
        if m:
            name = m.group(1)
            stack.append(name)
            current = {"path": "/" + "/".join(stack), "name": name, "properties": {}}
            nodes.append(current)
            continue
        if line.startswith("};") or line == "}":
            if stack:
                stack.pop()
            current = None
            continue
        if current is not None:
            p = re.match(r"([A-Za-z0-9,._#?+\-]+)\s*=\s*(.*);\s*$", line)
            if p:
                key, value = p.group(1), p.group(2).strip()
                if key in SAFE_PROPS and not SENSITIVE_NAME.search(key):
                    current["properties"][key] = value

    return [n for n in nodes if INTERESTING.search(n["path"] + " " + " ".join(n["properties"].get("compatible", "").split()))]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("dts", type=Path)
    ap.add_argument("--json", type=Path, help="also write the filtered node list as JSON")
    args = ap.parse_args()
    if not args.dts.is_file():
        ap.error(f"DTS not found: {args.dts}")
    nodes = parse_dts(args.dts)
    print(f"Surya device-tree audit: {args.dts}")
    print(f"Relevant nodes found: {len(nodes)}")
    for node in nodes:
        print(f"\n{node['path']}")
        for key, value in node["properties"].items():
            print(f"  {key} = {value}")
    if args.json:
        args.json.write_text(json.dumps({"source": args.dts.name, "nodes": nodes}, indent=2) + "\n")
    if not nodes:
        print("WARNING: no matching hardware nodes were parsed; check dtc output formatting.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
