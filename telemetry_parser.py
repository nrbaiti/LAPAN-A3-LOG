from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from io import BytesIO
from typing import Any

import openpyxl
import pandas as pd
from openpyxl.utils.cell import range_boundaries


CSV_REQUIRED_COLUMNS = ("timestamp_log", "telemetry_type", "pass_id")
PUBLIC_EVENT_COLUMNS = (
    "timestamp",
    "event_type",
    "packet_family",
    "packet_id",
    "line_number",
    "message_length",
)

TIMESTAMP_RE = re.compile(
    r"(?P<timestamp>\d{4}[/-]\d{2}[/-]\d{2}\s+\d{2}:\d{2}:\d{2})"
)
PACKET_RE = re.compile(r"^\s*(?P<family>Tele|Byte)(?P<packet_id>\d+)!", re.IGNORECASE)


@dataclass(frozen=True)
class CsvSummary:
    row_count: int
    column_count: int
    missing_required_columns: tuple[str, ...]
    timestamp_column: str | None
    invalid_timestamps: int
    first_timestamp: pd.Timestamp | None
    last_timestamp: pd.Timestamp | None
    duplicate_rows: int
    missing_cells: int


@dataclass(frozen=True)
class TextEvents:
    events: pd.DataFrame
    line_count: int
    timestamped_line_count: int


def read_csv_upload(contents: bytes) -> pd.DataFrame:
    if not contents:
        raise ValueError("File CSV kosong.")
    return pd.read_csv(BytesIO(contents))


def exclude_future_telemetry(
    frame: pd.DataFrame,
    as_of: pd.Timestamp | None = None,
) -> tuple[pd.DataFrame, int]:
    current_day = (
        pd.Timestamp.now().normalize()
        if as_of is None
        else pd.Timestamp(as_of).normalize()
    )
    future_rows = pd.Series(False, index=frame.index)

    for column in ("timestamp_log", "pass_start_time"):
        if column in frame.columns:
            timestamps = pd.to_datetime(
                frame[column], format="mixed", errors="coerce"
            )
            future_rows |= timestamps.dt.normalize().gt(current_day)

    if "pcu_system_time" in frame.columns and "telemetry_type" in frame.columns:
        pcu_times = pd.to_datetime(
            frame["pcu_system_time"].astype("string").str.slice(0, 19),
            format="%Y-%m-%d %H:%M:%S",
            errors="coerce",
        )
        is_pcu = frame["telemetry_type"].astype(str).eq("PCU")
        future_rows |= is_pcu & pcu_times.dt.normalize().gt(current_day)

    return frame.loc[~future_rows].copy(), int(future_rows.sum())


def summarize_csv(frame: pd.DataFrame) -> CsvSummary:
    missing_required = tuple(
        column for column in CSV_REQUIRED_COLUMNS if column not in frame.columns
    )
    timestamp_column = next(
        (
            candidate
            for candidate in ("timestamp_log", "timestamp", "datetime", "time")
            if candidate in frame.columns
        ),
        None,
    )

    parsed_timestamps: pd.Series | None = None
    invalid_timestamps = 0
    first_timestamp = None
    last_timestamp = None
    if timestamp_column is not None:
        parsed_timestamps = pd.to_datetime(
            frame[timestamp_column], format="mixed", errors="coerce"
        )
        invalid_timestamps = int(parsed_timestamps.isna().sum())
        valid_timestamps = parsed_timestamps.dropna()
        if not valid_timestamps.empty:
            first_timestamp = valid_timestamps.min()
            last_timestamp = valid_timestamps.max()

    return CsvSummary(
        row_count=len(frame),
        column_count=len(frame.columns),
        missing_required_columns=missing_required,
        timestamp_column=timestamp_column,
        invalid_timestamps=invalid_timestamps,
        first_timestamp=first_timestamp,
        last_timestamp=last_timestamp,
        duplicate_rows=int(frame.duplicated().sum()),
        missing_cells=int(frame.isna().sum().sum()),
    )


def _classify_message(message: str) -> tuple[str, str | None, str | None]:
    packet_match = PACKET_RE.match(message)
    if packet_match:
        family = packet_match.group("family").capitalize()
        event_type = "telemetry_request" if family == "Tele" else "telemetry_packet"
        return event_type, family, packet_match.group("packet_id")

    lowered = message.lower()
    if lowered.startswith("location "):
        return "location_marker", None, None
    if "no respond" in lowered or "no response" in lowered:
        return "response_status", None, None
    if "no beep" in lowered:
        return "device_status", None, None
    if "connected to" in lowered or lowered.startswith("connected "):
        return "connection_status", None, None
    if "command" in lowered or "upload" in lowered:
        return "operation_event", None, None
    if "update" in lowered:
        return "configuration_event", None, None
    return "message", None, None


def parse_text_events(contents: bytes) -> TextEvents:
    text = contents.decode("utf-8-sig", errors="replace")
    events: list[dict[str, Any]] = []
    lines = text.splitlines()

    for line_number, line in enumerate(lines, start=1):
        timestamp_match = TIMESTAMP_RE.search(line)
        if timestamp_match is None:
            continue

        message = line[timestamp_match.end() :].lstrip(" :\t")
        if not message:
            continue

        event_type, packet_family, packet_id = _classify_message(message)
        timestamp_text = timestamp_match.group("timestamp").replace("/", "-")
        timestamp = pd.to_datetime(timestamp_text, errors="coerce")
        if pd.isna(timestamp):
            continue

        events.append(
            {
                "timestamp": timestamp,
                "event_type": event_type,
                "packet_family": packet_family,
                "packet_id": packet_id,
                "line_number": line_number,
                "message_length": len(message),
                "raw_line": line,
            }
        )

    event_frame = pd.DataFrame(
        events,
        columns=(*PUBLIC_EVENT_COLUMNS, "raw_line"),
    )
    return TextEvents(
        events=event_frame,
        line_count=len(lines),
        timestamped_line_count=len(event_frame),
    )


def inspect_xlsx(contents: bytes) -> list[dict[str, object]]:
    if not contents:
        raise ValueError("File Excel kosong.")

    workbook = openpyxl.load_workbook(
        BytesIO(contents),
        read_only=True,
        data_only=True,
    )
    try:
        sheets: list[dict[str, object]] = []
        for worksheet in workbook.worksheets:
            dimensions = worksheet.calculate_dimension(force=True)
            min_column, min_row, max_column, max_row = range_boundaries(dimensions)
            header_row = next(
                worksheet.iter_rows(min_row=1, max_row=1, values_only=True),
                (),
            )
            headers = [
                str(value).strip() if value is not None else ""
                for value in header_row
            ]
            while headers and not headers[-1]:
                headers.pop()
            sheets.append(
                {
                    "sheet": worksheet.title,
                    "rows": (
                        max_row
                        if headers or dimensions != "A1:A1"
                        else 0
                    ),
                    "columns": (
                        max_column
                        if headers or dimensions != "A1:A1"
                        else 0
                    ),
                    "headers": headers,
                }
            )
        return sheets
    finally:
        workbook.close()


def summarize_binary(contents: bytes) -> dict[str, int | str]:
    return {
        "size_bytes": len(contents),
        "sha256": hashlib.sha256(contents).hexdigest(),
    }
