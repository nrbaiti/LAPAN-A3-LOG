from __future__ import annotations

from io import BytesIO
import unittest

import openpyxl
import pandas as pd

from telemetry_parser import (
    PUBLIC_EVENT_COLUMNS,
    exclude_future_telemetry,
    inspect_xlsx,
    parse_text_events,
    read_csv_upload,
    summarize_csv,
    summarize_binary,
)
from telemetry_dashboard import (
    build_weekly_report_summary,
    build_weekly_summary,
    numeric_columns,
    prepare_dashboard_data,
)
from a3_weekly_report import (
    build_weekly_report_docx,
    prepare_weekly_report,
)


class TelemetryParserTests(unittest.TestCase):
    def test_exclude_future_telemetry_drops_future_log_pass_and_pcu_times(self) -> None:
        source = pd.DataFrame(
            {
                "timestamp_log": [
                    "2026-12-17 08:00:00",
                    "2028-01-01 08:00:00",
                    "2026-12-17 08:00:00",
                    "2026-12-17 08:00:00",
                ],
                "pass_start_time": [
                    "2026-12-17 07:55:00",
                    "2026-01-01 07:55:00",
                    "2028-01-01 07:55:00",
                    "2026-12-17 07:55:00",
                ],
                "pcu_system_time": [
                    None,
                    None,
                    None,
                    "2028-01-01 08:00:00 (device clock)",
                ],
                "telemetry_type": ["ACS", "ACS", "ACS", "PCU"],
            }
        )

        filtered, skipped = exclude_future_telemetry(
            source, as_of=pd.Timestamp("2026-12-17")
        )

        self.assertEqual(skipped, 3)
        self.assertEqual(len(filtered), 1)
        self.assertEqual(filtered.iloc[0]["telemetry_type"], "ACS")

    def test_parse_text_events_redacts_message_by_default(self) -> None:
        contents = (
            b"2026/01/05 08:13:44 : Location 119.650;-3.977\n"
            b"2026/01/05 08:14:06 : Tele222131!B5 AC E2\n"
            b"2026/01/05 08:15:05 : Byte222!DEADBEEF\n"
            b"2026/01/05 08:15:09 : No Respond\n"
            b"line without timestamp\n"
        )

        parsed = parse_text_events(contents)

        self.assertEqual(parsed.line_count, 5)
        self.assertEqual(parsed.timestamped_line_count, 4)
        self.assertEqual(
            parsed.events["event_type"].tolist(),
            [
                "location_marker",
                "telemetry_request",
                "telemetry_packet",
                "response_status",
            ],
        )
        self.assertEqual(parsed.events.loc[1, "packet_family"], "Tele")
        self.assertEqual(parsed.events.loc[2, "packet_id"], "222")
        self.assertTrue(parsed.events.loc[0, "raw_line"].endswith("119.650;-3.977"))
        self.assertEqual(
            list(parsed.events.loc[:, PUBLIC_EVENT_COLUMNS].columns),
            list(PUBLIC_EVENT_COLUMNS),
        )

    def test_csv_summary_validates_a2_all_passes_schema(self) -> None:
        contents = (
            b"pass_id,timestamp_log,telemetry_type,value\n"
            b"p1,2026-01-05 08:00:00,PCU,1.5\n"
            b"p1,not-a-time,PCU,\n"
        )

        frame = read_csv_upload(contents)
        summary = summarize_csv(frame)

        self.assertEqual(summary.row_count, 2)
        self.assertEqual(summary.missing_required_columns, ())
        self.assertEqual(summary.timestamp_column, "timestamp_log")
        self.assertEqual(summary.invalid_timestamps, 1)
        self.assertEqual(summary.missing_cells, 1)
        self.assertEqual(
            summary.first_timestamp,
            pd.Timestamp("2026-01-05 08:00:00"),
        )

    def test_xlsx_inspection_returns_headers_without_cell_values(self) -> None:
        workbook = openpyxl.Workbook()
        worksheet = workbook.active
        worksheet.title = "Telemetry"
        worksheet.append(["Timestamp", "Value"])
        worksheet.append(["2026-01-05 08:00:00", 42])
        contents = BytesIO()
        workbook.save(contents)

        sheets = inspect_xlsx(contents.getvalue())

        self.assertEqual(
            sheets,
            [
                {
                    "sheet": "Telemetry",
                    "rows": 2,
                    "columns": 2,
                    "headers": ["Timestamp", "Value"],
                }
            ],
        )
        self.assertNotIn("2026-01-05 08:00:00", repr(sheets))

    def test_xlsx_inspection_calculates_dimensions_when_metadata_is_missing(self) -> None:
        workbook = openpyxl.Workbook()
        worksheet = workbook.active
        worksheet.title = "Telemetry"
        worksheet.append(["Timestamp", "Value"])
        worksheet.append(["2026-01-05 08:00:00", 42])
        contents = BytesIO()
        workbook.save(contents)

        sheets = inspect_xlsx(contents.getvalue())

        self.assertEqual(sheets[0]["rows"], 2)
        self.assertEqual(sheets[0]["columns"], 2)

    def test_binary_summary_reports_digest_and_size_only(self) -> None:
        summary = summarize_binary(b"\x00\x01\xff")

        self.assertEqual(summary["size_bytes"], 3)
        self.assertEqual(len(str(summary["sha256"])), 64)


class TelemetryDashboardTests(unittest.TestCase):
    def test_a3_weekly_docx_contains_payload_context_and_external_references(self) -> None:
        source = pd.DataFrame(
            {
                "timestamp_log": [
                    "2026-12-21 09:20:53",
                    "2026-12-22 09:20:53",
                ],
                "telemetry_type": ["PCU", "ACS"],
                "pass_id": ["p1", "p2"],
                "ground_station": ["Rancabungur", "Rancabungur"],
                "u_umpb_v": [15.97, None],
                "i_umpb_ma": [2606.36, None],
                "angular_momentum_raw": [None, 3555.0],
            }
        )
        report = prepare_weekly_report(source, pd.Timestamp("2026-12-21"))
        content = build_weekly_report_docx(report)

        from zipfile import ZipFile
        from xml.etree import ElementTree

        with ZipFile(BytesIO(content)) as archive:
            document_xml = ElementTree.fromstring(
                archive.read("word/document.xml")
            )
        text = " ".join(
            node.text or ""
            for node in document_xml.iter()
            if node.tag.endswith("}t")
        )

        self.assertIn("21/12/2026", text)
        self.assertIn("parsial", text)
        self.assertIn("Angular momentum raw", text)
        self.assertIn("Cakupan per jenis telemetry", text)
        self.assertIn("CI95 tidak dihitung", text)
        self.assertIn("9780471429128", text)
        self.assertIn("WDC for Geomagnetism Kyoto", text)
        self.assertIn("tidak ada bukti", text)

    def test_weekly_report_does_not_percent_compare_signed_battery_current(self) -> None:
        source = pd.DataFrame(
            {
                "timestamp_log": [
                    "2026-12-14 08:00:00",
                    "2026-12-15 08:00:00",
                    "2026-12-21 08:00:00",
                    "2026-12-22 08:00:00",
                ],
                "telemetry_type": ["PCU"] * 4,
                "pass_id": ["prev-1", "prev-2", "current-1", "current-2"],
                "batt_1_ma": [-2.0, -2.0, -4.0, -4.0],
                "u_umpb_v": [10.0, 10.0, 20.0, 20.0],
            }
        )

        report = prepare_weekly_report(source, pd.Timestamp("2026-12-21"))
        battery_current = report.metrics.loc[
            report.metrics["Kolom"] == "batt_1_ma"
        ].iloc[0]
        bus_voltage = report.metrics.loc[
            report.metrics["Kolom"] == "u_umpb_v"
        ].iloc[0]

        self.assertTrue(pd.isna(battery_current["Perubahan [%]"]))
        self.assertEqual(bus_voltage["Perubahan [%]"], 100.0)

    def test_prepare_data_excludes_future_timestamps(self) -> None:
        today = pd.Timestamp.now().normalize()
        source = pd.DataFrame(
            {
                "timestamp_log": [
                    today - pd.Timedelta(days=1),
                    today + pd.Timedelta(days=2),
                    today - pd.Timedelta(days=1),
                ],
                "pass_start_time": [
                    today - pd.Timedelta(days=1),
                    today - pd.Timedelta(days=1),
                    today - pd.Timedelta(days=1),
                ],
                "pcu_system_time": [
                    None,
                    None,
                    (today + pd.Timedelta(days=2)).strftime("%Y-%m-%d %H:%M:%S"),
                ],
                "telemetry_type": ["ACS", "ACS", "PCU"],
                "pass_id": ["p1", "p2", "p3"],
            }
        )

        prepared = prepare_dashboard_data(source)

        self.assertEqual(prepared["pass_id"].tolist(), ["p1"])

    def test_prepare_data_uses_pcu_system_time_only_for_pcu(self) -> None:
        source = pd.DataFrame(
            {
                "timestamp_log": [
                    "2026-01-05 08:00:00",
                    "2026-01-05 08:05:00",
                ],
                "pcu_system_time": [
                    "2026-01-05 08:01:00 (abc)",
                    "2026-01-05 08:06:00 (def)",
                ],
                "telemetry_type": ["PCU", "ACS"],
                "pass_id": ["p1", "p1"],
                "measurement": ["1.5", "2.5"],
            }
        )

        prepared = prepare_dashboard_data(source)

        self.assertEqual(
            prepared["report_time"].tolist(),
            [
                pd.Timestamp("2026-01-05 08:01:00"),
                pd.Timestamp("2026-01-05 08:05:00"),
            ],
        )
        self.assertEqual(numeric_columns(prepared), ["measurement"])

    def test_weekly_summary_is_separated_into_calendar_weeks(self) -> None:
        source = pd.DataFrame(
            {
                "report_time": pd.to_datetime(
                    [
                        "2026-01-05 08:00:00",
                        "2026-01-06 08:00:00",
                        "2026-01-12 08:00:00",
                    ]
                ),
                "pass_id": ["p1", "p1", "p2"],
                "measurement": [2.0, 4.0, 8.0],
            }
        )

        summary = build_weekly_summary(source, "measurement")

        self.assertEqual(len(summary), 2)
        self.assertEqual(
            summary["week_start"].tolist(),
            [pd.Timestamp("2026-01-05"), pd.Timestamp("2026-01-12")],
        )
        self.assertEqual(summary["median_value"].tolist(), [3.0, 8.0])
        self.assertEqual(summary["median_change"].tolist()[1], 5.0)

    def test_weekly_summary_does_not_compare_across_missing_calendar_weeks(self) -> None:
        source = pd.DataFrame(
            {
                "report_time": pd.to_datetime(
                    ["2026-01-05 08:00:00", "2026-01-19 08:00:00"]
                ),
                "pass_id": ["p1", "p2"],
                "measurement": [2.0, 8.0],
            }
        )

        summary = build_weekly_summary(source, "measurement")

        self.assertEqual(summary["sample_count"].tolist(), [1, 0, 1])
        self.assertEqual(summary["previous_week_samples"].tolist(), [0, 1, 0])
        self.assertTrue(pd.isna(summary.loc[2, "median_change"]))

    def test_weekly_report_compares_selected_week_with_adjacent_calendar_week(self) -> None:
        source = pd.DataFrame(
            {
                "report_time": pd.to_datetime(
                    [
                        "2026-01-04 23:59:00",
                        "2026-01-05 00:00:00",
                        "2026-01-11 23:59:00",
                        "2026-01-12 00:00:00",
                    ]
                ),
                "measurement": [100.0, 2.0, 4.0, 200.0],
            }
        )

        summary = build_weekly_report_summary(
            source,
            ("measurement",),
            pd.Timestamp("2026-01-05"),
        )

        self.assertEqual(summary.loc[0, "sample_count"], 2)
        self.assertEqual(summary.loc[0, "previous_sample_count"], 1)
        self.assertEqual(summary.loc[0, "previous_median"], 100.0)
        self.assertEqual(summary.loc[0, "median_value"], 3.0)
        self.assertEqual(summary.loc[0, "median_change"], -97.0)
