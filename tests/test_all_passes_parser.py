from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import pandas as pd

from all_passes_parser import (
    build_all_passes,
    parse_acs_fields,
    parse_ltt_rows,
    parse_pass_meta,
    parse_pcu_fields,
    parse_vas_sts_fields,
)


class AllPassesParserTests(unittest.TestCase):
    def test_pcu_block_extracts_labeled_values_and_panel_power(self) -> None:
        body = """\
Spacecraft Mode  : n/a - Mode 12
System Time      : 2026-01-05 08:17:12 ( $CF24F754 )
CSS X+ : 074.83 mA
CSS X- : 013.29 mA
Temp_X+ : 20.56°C
U_Sol. 0 : 23.42 V
I_Sol. 0 : 321.23 mA
Battery 1 : 007.26 mA / 16.37 V
I_Fuse 0 ( SpcCam ) : 0000.00 mA
"""

        parsed = parse_pcu_fields(body)

        self.assertEqual(parsed["telemetry_type"], "PCU")
        self.assertEqual(parsed["css_x_plus_ma"], 74.83)
        self.assertEqual(parsed["temp_x_plus_c"], 20.56)
        panel_power = parsed["p_sol_0_w"]
        self.assertIsInstance(panel_power, float)
        if not isinstance(panel_power, (int, float)):
            self.fail("Panel power was not parsed as a number.")
        self.assertAlmostEqual(panel_power, 23.42 * 321.23 / 1000)
        self.assertEqual(parsed["batt_1_ma"], 7.26)
        self.assertEqual(parsed["i_fuse_0_ma"], 0.0)

    def test_acs_parser_keeps_hcp_wheel_separate(self) -> None:
        body = """\
=========================== Wheel X ===========================
Actual Angular Vel : 0.001907 deg/sec
Actual Wheel Speed : 0000.0 rpm
=========================== Wheel HCP ===========================
Actual Angular Vel : -0.061035 deg/sec
Actual Wheel Speed : 5580.7 rpm
Temperature        : 41.79° C
Angular Momentum   : 5100
"""

        parsed = parse_acs_fields(body)

        self.assertEqual(parsed["wheel_x_angular_velocity_deg_s"], 0.001907)
        self.assertEqual(parsed["wheel_hcp_speed_rpm"], 5580.7)
        self.assertEqual(parsed["wheel_hcp_temperature_c"], 41.79)
        self.assertEqual(parsed["angular_momentum_raw"], 5100.0)

    def test_vas_sts_parser_extracts_quaternion_and_reported_ra_de_az(self) -> None:
        body = """\
Quaternion
q1 : -0.659016100000
q2 : -0.109123000000
q3 : 0.290668800000
q4 : 0.685055800000
RA : 33.883
DE : -13.509
AZ : 276.352
Sequence Number : 17144
System time : 8151.35
"""

        parsed = parse_vas_sts_fields(body)

        self.assertEqual(parsed["q1"], -0.6590161)
        self.assertEqual(parsed["q4"], 0.6850558)
        self.assertEqual(parsed["vas_sts_ra"], 33.883)
        self.assertEqual(parsed["vas_sts_de"], -13.509)
        self.assertEqual(parsed["vas_sts_az"], 276.352)
        self.assertEqual(parsed["sts_seq_num"], 17144.0)

    def test_ltt_parser_accepts_a3_header_without_css_xp(self) -> None:
        text = """\
| Time               |  T_Y-  |  T_Mid |  RA_YM |  DE_YM |  AZ_YM | Future field |
|--------------------|--------|--------|--------|--------|--------|--------------|
|2026-02-18 08:57:10 |   52.32|   31.31|  314.55|   -4.31|   67.80|
"""

        rows = parse_ltt_rows(text)

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["telemetry_type"], "LTT")
        self.assertEqual(rows[0]["temp_y_minus_c"], 52.32)
        self.assertEqual(rows[0]["ltt_t_y_minus"], 52.32)
        self.assertEqual(rows[0]["ltt_ym_ra"], 314.55)
        self.assertEqual(rows[0]["ltt_ym_de"], -4.31)
        self.assertIsNone(rows[0]["ltt_future_field"])

    def test_file_meta_and_builder_skip_identical_copies(self) -> None:
        file_name = "20260105_081344log_Parepare - Copy.txt"
        metadata = parse_pass_meta(file_name)
        self.assertEqual(metadata["pass_id"], "20260105_081344_Parepare")
        self.assertEqual(metadata["ground_station"], "Parepare")

        content = """\
2026/01/05 08:15:38 PCU Tele Command
Spacecraft Mode : n/a - Mode 12
System Time : 2026-01-05 08:17:12 ( $CF24F754 )
CSS X+ : 074.83 mA
U_Sol. 0 : 23.42 V
I_Sol. 0 : 321.23 mA
"""
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory) / "A3"
            root.mkdir()
            (root / "20260105_081344log_Parepare.txt").write_text(
                content, encoding="utf-8"
            )
            (root / "20260105_081344log_Parepare - Copy.txt").write_text(
                content, encoding="utf-8"
            )
            for directory in ("Data Flash", "Scheduler_LAPAN-A3"):
                mission_plan_directory = root / directory
                mission_plan_directory.mkdir()
                (mission_plan_directory / "20260105_081344log_Parepare.txt").write_text(
                    content, encoding="utf-8"
                )
            output_path = Path(temporary_directory) / "out" / "all_passes.csv"

            summary = build_all_passes(root, output_path)

            self.assertEqual(summary.source_files, 1)
            self.assertEqual(summary.skipped_duplicate_files, 1)
            self.assertEqual(summary.skipped_future_rows, 0)
            self.assertEqual(summary.sample_rows, 1)
            self.assertEqual(summary.telemetry_counts, {"PCU": 1})
            saved = pd.read_csv(output_path)
            self.assertEqual(saved.loc[0, "pass_id"], "20260105_081344_Parepare")


if __name__ == "__main__":
    unittest.main()
