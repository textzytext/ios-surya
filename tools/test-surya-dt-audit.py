#!/usr/bin/env python3
"""Small regression test for safe Surya DT extraction."""
from pathlib import Path
import tempfile
import importlib.util

_parser_path = Path(__file__).with_name("surya-dt-audit.py")
_spec = importlib.util.spec_from_file_location("surya_dt_audit", _parser_path)
assert _spec and _spec.loader
_parser = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_parser)
parse_dts = _parser.parse_dts

FIXTURE = r"""/dts-v1/;
/ {
    chosen { bootargs = "private"; };
    wifi@18800000 {
        compatible = "qcom,wcn3990";
        reg = <0x0 0x18800000 0x0 0x100000>;
        interrupts = <0 0x123 4>;
        qcom,qmi-board-id = <0xff>;
        qcom,qmi-chip-id = <30214>;
        qcom,variant = "xiaomi_surya";
        wlan-mac = "02:11:22:33:44:55";
    };
    gpu@5000000 {
        compatible = "qcom,adreno-618";
        reg = <0x0 0x05000000 0x0 0x40000>;
        qcom,chip-id = <0x06010800>;
    };
};
"""


def main() -> int:
    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "fixture.dts"
        path.write_text(FIXTURE)
        nodes = parse_dts(path)
    wlan = next(n for n in nodes if "wifi@18800000" in n["path"])
    gpu = next(n for n in nodes if "gpu@5000000" in n["path"])
    assert wlan["properties"]["qcom,qmi-board-id"] == "<0xff>"
    assert wlan["properties"]["qcom,qmi-chip-id"] == "<30214>"
    assert wlan["properties"]["qcom,variant"] == '"xiaomi_surya"'
    assert "wlan-mac" not in wlan["properties"]
    assert gpu["properties"]["qcom,chip-id"] == "<0x06010800>"
    print("Surya DT audit regression tests: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
