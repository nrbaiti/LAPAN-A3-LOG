from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from telemetry_parser import exclude_future_telemetry


PASS_FILE_RE = re.compile(
    r"^(?P<datetime>\d{8}_\d{6})(?P<source>log|ltt|event)_"
    r"(?P<station>[A-Za-z0-9_-]+?)(?:\s*-\s*Copy)?\.txt$",
    re.IGNORECASE,
)
EXCLUDED_DIRECTORY_NAMES = {"data flash", "scheduler_lapan-a3"}
BLOCK_HEADER_RE = re.compile(
    r"^(?P<timestamp>\d{4}/\d{2}/\d{2}\s+\d{2}:\d{2}:\d{2})"
    r"\s*:?\s+(?P<title>.+?)\s*$"
)
NUMBER_RE = re.compile(r"[-+]?\d+(?:\.\d+)?")
RA_DE_AZ_RE = re.compile(
    r"\(\s*(?P<ra>-?\d+(?:\.\d+)?)\s*,\s*"
    r"(?P<de>-?\d+(?:\.\d+)?)\s*,\s*(?P<az>-?\d+(?:\.\d+)?)\s*\)"
)
LTT_STANDARD_COLUMNS = {
    "T_X+": "temp_x_plus_c",
    "T_X-": "temp_x_minus_c",
    "T_Y+": "temp_y_plus_c",
    "T_Y-": "temp_y_minus_c",
    "T_Z+": "temp_z_plus_c",
    "T_Z-": "temp_z_minus_c",
    "T_Mid": "temp_mid_c",
    "CSS_XP": "css_x_plus_ma",
    "CSS_XM": "css_x_minus_ma",
    "CSS_YP": "css_y_plus_ma",
    "CSS_YM": "css_y_minus_ma",
    "CSS_ZP": "css_z_plus_ma",
    "CSS_ZM": "css_z_minus_ma",
}
LTT_COORDINATE_COLUMNS = {
    "RA_XM": "ltt_xm_ra",
    "DE_XM": "ltt_xm_de",
    "AZ_XM": "ltt_xm_az",
    "RA_YM": "ltt_ym_ra",
    "DE_YM": "ltt_ym_de",
    "AZ_YM": "ltt_ym_az",
    "RA_ZM": "ltt_zm_ra",
    "DE_ZM": "ltt_zm_de",
    "AZ_ZM": "ltt_zm_az",
    "RANAngMom": "ltt_n_angmom_ra",
    "DENAngMom": "ltt_n_angmom_de",
    "AZNAngMom": "ltt_n_angmom_az",
}


@dataclass(frozen=True)
class BuildSummary:
    source_files: int
    skipped_duplicate_files: int
    skipped_future_rows: int
    sample_rows: int
    telemetry_counts: dict[str, int]
    output_path: Path


def extract_float(pattern: str, text: str) -> float | None:
    match = re.search(pattern, text, flags=re.MULTILINE | re.IGNORECASE)
    if match is None:
        return None
    number_match = NUMBER_RE.search(match.group(1))
    return float(number_match.group(0)) if number_match else None


def extract_str(pattern: str, text: str) -> str | None:
    match = re.search(pattern, text, flags=re.MULTILINE | re.IGNORECASE)
    return match.group(1).strip() if match else None


def parse_pass_meta(filename: str) -> dict[str, str | None]:
    match = PASS_FILE_RE.match(filename)
    if match is None:
        return {
            "pass_id": None,
            "pass_start_time": None,
            "ground_station": None,
            "source_kind": None,
        }

    raw_datetime = match.group("datetime")
    pass_start = (
        f"{raw_datetime[:4]}-{raw_datetime[4:6]}-{raw_datetime[6:8]} "
        f"{raw_datetime[9:11]}:{raw_datetime[11:13]}:{raw_datetime[13:15]}"
    )
    station = match.group("station")
    source_kind = match.group("source").lower()
    return {
        "pass_id": f"{raw_datetime}_{station}",
        "pass_start_time": pass_start,
        "ground_station": station,
        "source_kind": source_kind,
    }


def iter_blocks(text: str):
    current_timestamp = None
    current_title = None
    body_lines: list[str] = []
    for line in text.splitlines():
        match = BLOCK_HEADER_RE.match(line)
        if match:
            if current_timestamp is not None:
                yield current_timestamp, current_title, "\n".join(body_lines)
            current_timestamp = match.group("timestamp")
            current_title = match.group("title")
            body_lines = []
        elif current_timestamp is not None:
            body_lines.append(line)
    if current_timestamp is not None:
        yield current_timestamp, current_title, "\n".join(body_lines)


def parse_pcu_fields(body: str) -> dict[str, object]:
    data: dict[str, object] = {
        "telemetry_type": "PCU",
        "spacecraft_mode": extract_str(r"^Spacecraft Mode\s*:\s*(.+)$", body),
        "pcu_system_time": extract_str(r"^System Time\s*:\s*(.+)$", body),
    }
    for axis in "XYZ":
        key_axis = axis.lower()
        for direction, symbol in (("plus", r"\+"), ("minus", "-")):
            data[f"css_{key_axis}_{direction}_ma"] = extract_float(
                rf"\bCSS {axis}{symbol}\s*:\s*([^\r\n]+)", body
            )
            data[f"temp_{key_axis}_{direction}_c"] = extract_float(
                rf"\bTemp_{axis}{symbol}\s*:\s*([^\r\n]+)", body
            )

    fixed_fields = {
        "u_sol_0_v": r"\bU_Sol\.\s*0\s*:\s*([^\r\n]+)",
        "i_sol_0_ma": r"\bI_Sol\.\s*0\s*:\s*([^\r\n]+)",
        "u_sol_1_v": r"\bU_Sol\.\s*1\s*:\s*([^\r\n]+)",
        "i_sol_1_ma": r"\bI_Sol\.\s*1\s*:\s*([^\r\n]+)",
        "u_sol_2_v": r"\bU_Sol\.\s*2\s*:\s*([^\r\n]+)",
        "i_sol_2_ma": r"\bI_Sol\.\s*2\s*:\s*([^\r\n]+)",
        "u_umpb_v": r"\bU_UMPB\s*:\s*([^\r\n]+)",
        "i_umpb_ma": r"\bI_UMPB\s*:\s*([^\r\n]+)",
        "u_umbb_v": r"\bU_UMBB\s*:\s*([^\r\n]+)",
        "u_vdd_v": r"\bU_VDD\s*:\s*([^\r\n]+)",
        "u_minus_5v": r"\bU_-5V\s*:\s*([^\r\n]+)",
        "temp_mid_c": r"\bTemp_Mid\s*:\s*([^\r\n]+)",
        "temp_sband_c": r"\bTemp_SBand\s*:\s*([^\r\n]+)",
        "temp_sband_tx_c": r"\bTemp_SBand_Tx\s*:\s*([^\r\n]+)",
        "temp_voice_tx_c": r"\bTemp_Voice Tx\s*:\s*([^\r\n]+)",
        "temp_ttc_a_c": r"\bTemp_TTC A\s*:\s*([^\r\n]+)",
        "temp_ttc_b_c": r"\bTemp_TTC B\s*:\s*([^\r\n]+)",
        "temp_hcp_c": r"\bTemp_HCP\s*:\s*([^\r\n]+)",
        "temp_ncp_c": r"\bTemp_NCP\s*:\s*([^\r\n]+)",
        "temp_sts_lpn_c": r"\bTemp_STS LPN\s*:\s*([^\r\n]+)",
        "temp_lisa_nir_c": r"\bTemp_LISA NIR\s*:\s*([^\r\n]+)",
        "temp_lisa_red_c": r"\bTemp_LISA Red\s*:\s*([^\r\n]+)",
        "temp_lisa_blue_c": r"\bTemp_LISA Blue\s*:\s*([^\r\n]+)",
        "temp_lisa_lens_c": r"\bTemp_LISA Lens\s*:\s*([^\r\n]+)",
        "temp_lisa_body_c": r"\bTemp_LISA Body\s*:\s*([^\r\n]+)",
        "temp_bolometer_c": r"\bTemp_Bolometer\s*:\s*([^\r\n]+)",
        "temp_xband_conv_c": r"\bTemp_XBnd_Conv\s*:\s*([^\r\n]+)",
        "temp_spc_cam_lens_c": r"\bTemp_Spc Cam Lens\s*:\s*([^\r\n]+)",
        "temp_spc_cam_body_c": r"\bTemp_Spc Cam Body\s*:\s*([^\r\n]+)",
        "temp_kappa_body_c": r"\bTemp_Kappa Body\s*:\s*([^\r\n]+)",
        "coil_dac_x": r"\bCoil DAC X\s*:\s*([^\s\t]+)",
        "coil_dac_y": r"\bCoil DAC Y\s*:\s*([^\s\t]+)",
        "coil_dac_z": r"\bCoil DAC Z\s*:\s*([^\s\t]+)",
        "batt_dac_1": r"\bBatt DAC 1\s*:\s*([^\s\t]+)",
        "batt_dac_2": r"\bBatt DAC 2\s*:\s*([^\s\t]+)",
        "batt_dac_3": r"\bBatt DAC 3\s*:\s*([^\s\t]+)",
        "pcdh_int_temp_0_c": r"\bPCDHIntTemp_0\s*:\s*([^\s\t]+)",
        "pcdh_int_temp_1_c": r"\bPCDHIntTemp_1\s*:\s*([^\s\t]+)",
        "pcdh_int_temp_2_c": r"\bPCDHIntTemp_2\s*:\s*([^\s\t]+)",
        "temp_aprs_c": r"\bTemp_APRS\s*:\s*([^\r\n]+)",
    }
    for column, pattern in fixed_fields.items():
        data[column] = extract_float(pattern, body)

    solar_power: list[float] = []
    for index in (0, 1, 2):
        voltage = data[f"u_sol_{index}_v"]
        current = data[f"i_sol_{index}_ma"]
        if isinstance(voltage, (int, float)) and isinstance(current, (int, float)):
            power = voltage * current / 1000
            data[f"p_sol_{index}_w"] = power
            solar_power.append(float(power))
        else:
            data[f"p_sol_{index}_w"] = None
    data["p_sol_total_w"] = sum(solar_power) if solar_power else None

    for battery in (1, 2, 3):
        match = re.search(
            rf"\bBattery\s+{battery}\s*:\s*"
            r"([-+]?\d+(?:\.\d+)?)\s*mA\s*/\s*"
            r"([-+]?\d+(?:\.\d+)?)\s*V",
            body,
            flags=re.IGNORECASE,
        )
        data[f"batt_{battery}_ma"] = float(match.group(1)) if match else None
        data[f"batt_{battery}_v"] = float(match.group(2)) if match else None

    for fuse in range(8):
        data[f"i_fuse_{fuse}_ma"] = extract_float(
            rf"\bI_Fuse\s*{fuse}\s*\([^)]*\)\s*:\s*([^\r\n]+)", body
        )
    for index in range(3):
        data[f"coil_dac_{'xyz'[index]}"] = extract_float(
            rf"\bCoil DAC {'XYZ'[index]}\s*:\s*([^\s\t]+)", body
        )
    for index in range(3):
        data[f"batt_dac_{index + 1}"] = extract_float(
            rf"\bBatt DAC {index + 1}\s*:\s*([^\s\t]+)", body
        )
    return data


def parse_acs_fields(body: str) -> dict[str, object]:
    data: dict[str, object] = {
        "telemetry_type": "ACS",
        "angular_momentum_raw": extract_float(
            r"^Angular Momentum\s*:\s*([^\r\n]+)", body
        ),
    }
    for axis in ("X", "Y", "Z", "LPN", "HCP"):
        match = re.search(
            rf"^=+\s*Wheel\s+{re.escape(axis)}\s*=+\s*(.*?)"
            r"(?=^=+\s*Wheel\s+|\Z)",
            body,
            flags=re.MULTILINE | re.DOTALL | re.IGNORECASE,
        )
        wheel_body = match.group(1) if match else ""
        key = axis.lower()
        data[f"wheel_{key}_mode"] = extract_str(
            r"^\s*#?\d+\s+(.+mode on)\s*$", wheel_body
        )
        data[f"wheel_{key}_status_register"] = extract_str(
            r"^Status Register\s*:\s*([^\r\n]+)", wheel_body
        )
        data[f"wheel_{key}_angular_velocity_deg_s"] = extract_float(
            r"^Actual Angular Vel\s*:\s*([^\r\n]+)", wheel_body
        )
        data[f"wheel_{key}_angle_deg"] = extract_float(
            r"^Actual Angle\s*:\s*([^\r\n]+)", wheel_body
        )
        data[f"wheel_{key}_speed_rpm"] = extract_float(
            r"^Actual Wheel Speed\s*:\s*([^\r\n]+)", wheel_body
        )
        data[f"wheel_{key}_temperature_c"] = extract_float(
            r"^Temperature\s*:\s*([^\r\n]+)", wheel_body
        )
    return data


def parse_vas_sts_fields(body: str) -> dict[str, object]:
    data: dict[str, object] = {
        "telemetry_type": "VAS_STS",
        "q1": extract_float(r"^q1\s*:\s*([^\r\n]+)", body),
        "q2": extract_float(r"^q2\s*:\s*([^\r\n]+)", body),
        "q3": extract_float(r"^q3\s*:\s*([^\r\n]+)", body),
        "q4": extract_float(r"^q4\s*:\s*([^\r\n]+)", body),
        "sts_seq_num": extract_float(r"^Sequence Number\s*:\s*([^\r\n]+)", body),
        "sts_sys_time_s": extract_float(r"^System time\s*:\s*([^\r\n]+)", body),
        "vas_sts_ra": extract_float(r"^RA\s*:\s*([^\r\n]+)", body),
        "vas_sts_de": extract_float(r"^DE\s*:\s*([^\r\n]+)", body),
        "vas_sts_az": extract_float(r"^AZ\s*:\s*([^\r\n]+)", body),
    }

    rpy_match = re.search(
        r"^Roll,\s*Pitch,\s*Yaw\s*\(X,Y,Z\)\s*:\s*"
        r"\(\s*([-+]?\d+(?:\.\d+)?)\s*,\s*"
        r"([-+]?\d+(?:\.\d+)?)\s*,\s*([-+]?\d+(?:\.\d+)?)\s*\)",
        body,
        flags=re.MULTILINE | re.IGNORECASE,
    )
    data["roll_deg"] = float(rpy_match.group(1)) if rpy_match else None
    data["pitch_deg"] = float(rpy_match.group(2)) if rpy_match else None
    data["yaw_deg"] = float(rpy_match.group(3)) if rpy_match else None

    for label, prefix in {
        "Euler STS": "euler_sts",
        "Sat Y-": "sat_y_minus",
        "Sat Z-": "sat_z_minus",
        "North_AM": "north_am",
        "NorthDif Y-": "north_dif_y_minus",
        "Zenith": "zenith",
        "ZenDiff": "zen_diff",
    }.items():
        match = re.search(
            rf"^{re.escape(label)}\s*\(RA,DE,AZ\)\s*:\s*"
            rf"{RA_DE_AZ_RE.pattern}",
            body,
            flags=re.MULTILINE | re.IGNORECASE,
        )
        for field in ("ra", "de", "az"):
            data[f"{prefix}_{field}"] = (
                float(match.group(field)) if match else None
            )
    return data


def parse_ltt_rows(text: str) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    header: list[str] | None = None
    for line in text.splitlines():
        if not line.startswith("|"):
            continue
        cleaned = line.strip()
        if cleaned.startswith("|"):
            cleaned = cleaned[1:]
        if cleaned.endswith("|"):
            cleaned = cleaned[:-1]
        cells = [cell.strip() for cell in cleaned.split("|")]
        if cells and cells[0] == "Time" and len(cells) > 1:
            header = cells
            continue
        if header is None or len(cells) > len(header):
            continue
        cells.extend([""] * (len(header) - len(cells)))
        timestamp = re.fullmatch(
            r"\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2}", cells[0]
        )
        if timestamp is None:
            continue

        row: dict[str, object] = {
            "telemetry_type": "LTT",
            "timestamp_log": cells[0],
        }
        for column, value in zip(header[1:], cells[1:]):
            number_match = NUMBER_RE.search(value)
            number = float(number_match.group(0)) if number_match else None
            normalized = column.replace("+", "_plus").replace("-", "_minus")
            normalized = re.sub(r"[^A-Za-z0-9]+", "_", normalized).strip("_").lower()
            row[f"ltt_{normalized}"] = number
            if column in LTT_STANDARD_COLUMNS:
                row[LTT_STANDARD_COLUMNS[column]] = number
            if column in LTT_COORDINATE_COLUMNS:
                row[LTT_COORDINATE_COLUMNS[column]] = number
        rows.append(row)
    return rows


def parse_css_cmd_fields(body: str) -> dict[str, object]:
    data: dict[str, object] = {
        "telemetry_type": "CSS_CMD",
        "sun_x_plus_deg": extract_float(r"\bX\+\s*=\s*([^\r\n]+)", body),
    }
    for axis in "XYZ":
        key_axis = axis.lower()
        for direction, symbol in (("plus", r"\+"), ("minus", "-")):
            data[f"css_{key_axis}_{direction}_ma"] = extract_float(
                rf"\bCSS {axis}{symbol}\s*:\s*([^\r\n]+)", body
            )
    return data


def parse_gps_fields(body: str) -> dict[str, object] | None:
    if "Signed x" not in body:
        return None
    return {
        "telemetry_type": "GPS",
        "gps_week": extract_float(r"^GPS week\s*:\s*([^\r\n]+)", body),
        "gps_sow_s": extract_float(r"^GPS sec of week\s*:\s*([^\r\n]+)", body),
        "gps_utc_s": extract_float(r"^GPS UTC\s*:\s*([^\r\n]+)", body),
        "x_m": extract_float(r"^Signed x\s*:\s*([^\r\n]+)", body),
        "y_m": extract_float(r"^Signed y\s*:\s*([^\r\n]+)", body),
        "z_m": extract_float(r"^Signed z\s*:\s*([^\r\n]+)", body),
        "vx_mps": extract_float(r"^Signed Vx\s*:\s*([^\r\n]+)", body),
        "vy_mps": extract_float(r"^Signed Vy\s*:\s*([^\r\n]+)", body),
        "vz_mps": extract_float(r"^Signed Vz\s*:\s*([^\r\n]+)", body),
        "nav_status": extract_str(r"^Navigation status\s*:\s*(.+)$", body),
        "num_tracked_sat": extract_float(r"^No\.\s+of tracked sat\s*:\s*([^\r\n]+)", body),
        "pdop": extract_float(r"^PDOP\s*:\s*([^\r\n]+)", body),
    }


def parse_log_text(
    text: str,
    pass_meta: dict[str, str | None],
    source_file: str,
) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    error_markers = ("No Respond from device", "Bad RF Link connection", "NO RF ACK")
    for timestamp, title, body in iter_blocks(text):
        if any(marker.lower() in body.lower() for marker in error_markers):
            continue

        parsed: dict[str, object] | None = None
        normalized_title = title.lower()
        if "pcu tele command" in normalized_title and "css x+" in body.lower():
            parsed = parse_pcu_fields(body)
        elif "wheel x" in body.lower() and "actual wheel speed" in body.lower():
            parsed = parse_acs_fields(body)
        elif (
            ("vas sts" in normalized_title or "sts vas" in normalized_title)
            and "quaternion" in body.lower()
        ):
            parsed = parse_vas_sts_fields(body)
        elif "get css value command" in normalized_title and "css x+" in body.lower():
            parsed = parse_css_cmd_fields(body)
        elif "read buffer command" in normalized_title and "signed x" in body.lower():
            parsed = parse_gps_fields(body)

        if parsed is not None:
            rows.append(
                {
                    **pass_meta,
                    "source_file": source_file,
                    "timestamp_log": timestamp.replace("/", "-"),
                    **parsed,
                }
            )
    return rows


def parse_pass_file(path: Path, input_root: Path) -> list[dict[str, object]]:
    pass_meta = parse_pass_meta(path.name)
    source_kind = pass_meta["source_kind"]
    if source_kind not in {"log", "ltt", "event"}:
        return []

    text = path.read_text(encoding="utf-8", errors="replace")
    relative_file = str(path.relative_to(input_root))
    if source_kind == "ltt":
        return [
            {
                **pass_meta,
                "source_file": relative_file,
                **row,
            }
            for row in parse_ltt_rows(text)
        ]
    return parse_log_text(text, pass_meta, relative_file)


def build_all_passes(
    input_root: str | Path,
    output_path: str | Path,
) -> BuildSummary:
    root = Path(input_root)
    if not root.is_dir():
        raise FileNotFoundError(f"Folder sumber tidak ditemukan: {root}")

    output = Path(output_path)
    seen_hashes: set[str] = set()
    rows: list[dict[str, object]] = []
    parsed_file_count = 0
    skipped_duplicate_files = 0
    skipped_future_rows = 0
    for path in sorted(root.rglob("*.txt")):
        relative_parts = path.relative_to(root).parts
        if any(
            part.casefold() in EXCLUDED_DIRECTORY_NAMES
            for part in relative_parts[:-1]
        ):
            continue
        if not PASS_FILE_RE.match(path.name):
            continue
        content_hash = hashlib.sha256(path.read_bytes()).hexdigest()
        if content_hash in seen_hashes:
            skipped_duplicate_files += 1
            continue
        seen_hashes.add(content_hash)
        parsed = parse_pass_file(path, root)
        if parsed:
            parsed_file_count += 1
            rows.extend(parsed)

    frame = pd.DataFrame(rows)
    if not frame.empty:
        frame["timestamp_log"] = pd.to_datetime(
            frame["timestamp_log"], format="mixed", errors="coerce"
        )
        frame["pass_start_time"] = pd.to_datetime(
            frame["pass_start_time"], format="mixed", errors="coerce"
        )
        frame, skipped_future_rows = exclude_future_telemetry(frame)
        frame = frame.sort_values(
            ["ground_station", "pass_start_time", "pass_id", "timestamp_log"],
            na_position="last",
        ).reset_index(drop=True)

    output.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = output.with_name(f"{output.name}.tmp")
    try:
        frame.to_csv(temporary_path, index=False)
        temporary_path.replace(output)
    finally:
        if temporary_path.exists():
            temporary_path.unlink()

    telemetry_counts = (
        frame["telemetry_type"].value_counts().astype(int).to_dict()
        if "telemetry_type" in frame
        else {}
    )
    return BuildSummary(
        source_files=parsed_file_count,
        skipped_duplicate_files=skipped_duplicate_files,
        skipped_future_rows=skipped_future_rows,
        sample_rows=len(frame),
        telemetry_counts=telemetry_counts,
        output_path=output,
    )
