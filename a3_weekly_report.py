from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from io import BytesIO

import numpy as np
import pandas as pd
from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Inches, Pt, RGBColor


BOOTSTRAP_RESAMPLES = 2000
MIN_PASSES_FOR_BOOTSTRAP_CI = 5

METRIC_LABELS = {
    "u_umpb_v": "Tegangan UMPB [V]",
    "i_umpb_ma": "Arus UMPB [mA]",
    "p_sol_0_w": "Daya panel surya 1 [W]",
    "p_sol_1_w": "Daya panel surya 2 [W]",
    "p_sol_2_w": "Daya panel surya 3 [W]",
    "p_sol_total_w": "Daya total panel surya [W]",
    "i_sol_0_ma": "Arus panel surya 1 [mA]",
    "i_sol_1_ma": "Arus panel surya 2 [mA]",
    "i_sol_2_ma": "Arus panel surya 3 [mA]",
    "batt_1_v": "Tegangan baterai 1 [V]",
    "batt_2_v": "Tegangan baterai 2 [V]",
    "batt_3_v": "Tegangan baterai 3 [V]",
    "batt_1_ma": "Arus baterai 1 [mA]",
    "batt_2_ma": "Arus baterai 2 [mA]",
    "batt_3_ma": "Arus baterai 3 [mA]",
    "angular_momentum_raw": "Angular momentum raw",
    "wheel_hcp_speed_rpm": "Kecepatan wheel HCP [rpm]",
    "wheel_x_speed_rpm": "Kecepatan wheel X [rpm]",
    "wheel_y_speed_rpm": "Kecepatan wheel Y [rpm]",
    "wheel_z_speed_rpm": "Kecepatan wheel Z [rpm]",
    "q1": "Quaternion q1",
    "q2": "Quaternion q2",
    "q3": "Quaternion q3",
    "q4": "Quaternion q4",
    "roll_deg": "Roll [deg]",
    "pitch_deg": "Pitch [deg]",
    "yaw_deg": "Yaw [deg]",
    "vas_sts_ra": "VAS/STS RA",
    "vas_sts_de": "VAS/STS DE",
    "vas_sts_az": "VAS/STS AZ",
    "temp_mid_c": "Temperatur tengah [C]",
    "temp_hcp_c": "Temperatur HCP [C]",
    "temp_sband_tx_c": "Temperatur pemancar S-band TX [C]",
}

MONTH_NAMES = (
    "Januari", "Februari", "Maret", "April", "Mei", "Juni",
    "Juli", "Agustus", "September", "Oktober", "November", "Desember",
)

PAYLOAD_COLUMNS = {
    "POWER": (
        "u_umpb_v", "i_umpb_ma", "i_sol_0_ma", "i_sol_1_ma", "i_sol_2_ma",
        "p_sol_0_w", "p_sol_1_w", "p_sol_2_w", "p_sol_total_w",
        "batt_1_v", "batt_2_v", "batt_3_v",
        "batt_1_ma", "batt_2_ma", "batt_3_ma",
        *tuple(f"i_fuse_{index}_ma" for index in range(8)),
        "temp_mid_c", "temp_hcp_c", "temp_sband_tx_c",
    ),
    "ADCS": (
        "angular_momentum_raw", "wheel_hcp_speed_rpm",
        "wheel_x_speed_rpm", "wheel_y_speed_rpm", "wheel_z_speed_rpm",
        "wheel_hcp_temperature_c", "wheel_x_temperature_c",
        "wheel_y_temperature_c", "wheel_z_temperature_c",
    ),
    "VAS_STS": (
        "q1", "q2", "q3", "q4", "roll_deg", "pitch_deg", "yaw_deg",
        "vas_sts_ra", "vas_sts_de", "vas_sts_az",
        "euler_sts_ra", "euler_sts_de", "euler_sts_az",
    ),
    "GPS": (
        "x_m", "y_m", "z_m", "vx_mps", "vy_mps", "vz_mps",
        "num_tracked_sat", "pdop",
    ),
    "LTT": tuple(column for column in (
        "ltt_t_mid", "ltt_t_hcp", "ltt_i_umpb", "ltt_u_umpb",
        "ltt_xspeed", "ltt_yspeed", "ltt_zspeed",
        "ltt_diff_ra", "ltt_diff_de", "ltt_diff_az",
    )),
}

PAYLOAD_SECTION = {
    "PCU": "POWER",
    "CSS_CMD": "POWER",
    "ACS": "ADCS",
    "VAS_STS": "VAS_STS",
    "GPS": "GPS",
    "LTT": "LTT",
}

NON_RATIO_COLUMNS = {
    "angular_momentum_raw",
    "batt_1_ma",
    "batt_2_ma",
    "batt_3_ma",
}


@dataclass(frozen=True)
class A3WeeklyReport:
    week_start: pd.Timestamp
    current: pd.DataFrame
    previous: pd.DataFrame
    metrics: pd.DataFrame
    latest_available_time: pd.Timestamp
    excluded_future_rows: int


def prepare_report_time(frame: pd.DataFrame) -> pd.DataFrame:
    working = frame.copy()
    working["report_time"] = pd.to_datetime(
        working["timestamp_log"], format="mixed", errors="coerce"
    )
    if "pcu_system_time" in working.columns:
        pcu_time = pd.to_datetime(
            working["pcu_system_time"].astype("string").str.slice(0, 19),
            format="%Y-%m-%d %H:%M:%S",
            errors="coerce",
        )
        is_pcu = working["telemetry_type"].astype(str).eq("PCU")
        working["report_time"] = pcu_time.where(
            is_pcu, working["report_time"]
        ).fillna(working["report_time"])
    return working


def week_label(start: pd.Timestamp) -> str:
    start = pd.Timestamp(start).normalize()
    end = start + pd.Timedelta(days=6)
    if start.month == end.month:
        return (
            f"{start.day:02d}-{end.day:02d} "
            f"{MONTH_NAMES[start.month - 1]} {start.year}"
        )
    return (
        f"{start.day:02d} {MONTH_NAMES[start.month - 1]} - "
        f"{end.day:02d} {MONTH_NAMES[end.month - 1]} {end.year}"
    )


def report_filename(start: pd.Timestamp) -> str:
    start = pd.Timestamp(start).normalize()
    end = start + pd.Timedelta(days=6)
    day_counts = {}
    for day in pd.date_range(start, end, freq="D"):
        key = (day.year, day.month)
        day_counts[key] = day_counts.get(key, 0) + 1
    report_year, report_month = max(day_counts, key=day_counts.get)
    report_month_start = pd.Timestamp(report_year, report_month, 1)
    first_week_start = report_month_start - pd.Timedelta(
        days=report_month_start.weekday()
    )
    week_number = (start - first_week_start).days // 7 + 1
    return (
        f"LAPAN_A3_Telemetry_Report_{report_year}{report_month:02d}_"
        f"Week_{week_number}.docx"
    )


def pass_medians(frame: pd.DataFrame, column: str) -> pd.Series:
    if column not in frame.columns or frame.empty:
        return pd.Series(dtype=float)
    values = frame.assign(
        _value=pd.to_numeric(frame[column], errors="coerce")
    )
    return values.groupby("pass_id")["_value"].median().dropna()


def bootstrap_ci(
    current: pd.Series,
    previous: pd.Series,
    seed: int,
) -> tuple[float | None, float | None]:
    if len(current) < MIN_PASSES_FOR_BOOTSTRAP_CI or len(previous) < MIN_PASSES_FOR_BOOTSTRAP_CI:
        return None, None
    random = np.random.default_rng(seed)
    current_samples = random.choice(
        current.to_numpy(), size=(BOOTSTRAP_RESAMPLES, len(current)), replace=True
    )
    previous_samples = random.choice(
        previous.to_numpy(), size=(BOOTSTRAP_RESAMPLES, len(previous)), replace=True
    )
    differences = np.median(current_samples, axis=1) - np.median(
        previous_samples, axis=1
    )
    lower, upper = np.quantile(differences, [0.025, 0.975])
    return float(lower), float(upper)


def _format_number(value: object) -> str:
    if value is None or pd.isna(value):
        return "-"
    return f"{float(value):,.4g}"


def prepare_weekly_report(
    data: pd.DataFrame,
    week_start: date | pd.Timestamp,
) -> A3WeeklyReport:
    working = prepare_report_time(data)
    start = pd.Timestamp(week_start).normalize()
    end = start + pd.Timedelta(days=7)
    previous_start = start - pd.Timedelta(days=7)
    valid = working.dropna(subset=["report_time"]).copy()
    current = valid[
        valid["report_time"].ge(start) & valid["report_time"].lt(end)
    ].copy()
    previous = valid[
        valid["report_time"].ge(previous_start)
        & valid["report_time"].lt(start)
    ].copy()
    if current.empty:
        raise ValueError(f"Tidak ada data untuk minggu {week_label(start)}.")

    rows = []
    observed_types = sorted(
        set(current["telemetry_type"].astype(str))
        | set(previous["telemetry_type"].astype(str))
    )
    for telemetry_type in observed_types:
        current_payload = current[
            current["telemetry_type"].astype(str).eq(telemetry_type)
        ]
        previous_payload = previous[
            previous["telemetry_type"].astype(str).eq(telemetry_type)
        ]
        columns = list(PAYLOAD_COLUMNS.get(telemetry_type, []))
        if telemetry_type not in PAYLOAD_COLUMNS:
            columns = [
                column
                for column in current_payload.columns
                if column not in {
                    "pass_id", "pass_start_time", "ground_station", "source_kind",
                    "source_file", "timestamp_log", "report_time", "pcu_system_time",
                    "telemetry_type", "spacecraft_mode",
                }
                and pd.to_numeric(current_payload[column], errors="coerce").notna().any()
            ]
        for column in dict.fromkeys(columns):
            current_values = (
                pd.to_numeric(current_payload[column], errors="coerce").dropna()
                if column in current_payload.columns
                else pd.Series(dtype=float)
            )
            previous_values = (
                pd.to_numeric(previous_payload[column], errors="coerce").dropna()
                if column in previous_payload.columns
                else pd.Series(dtype=float)
            )
            if current_values.empty and previous_values.empty:
                continue
            current_passes = pass_medians(current_payload, column)
            previous_passes = pass_medians(previous_payload, column)
            current_median = (
                current_passes.median() if not current_passes.empty else None
            )
            previous_median = (
                previous_passes.median() if not previous_passes.empty else None
            )
            change = (
                current_median - previous_median
                if current_median is not None and previous_median is not None
                else None
            )
            ci_low, ci_high = bootstrap_ci(
                current_passes,
                previous_passes,
                abs(hash((telemetry_type, column, str(start)))) % (2**32),
            )
            percent = (
                change / previous_median * 100
                if change is not None
                and previous_median > 0
                and current_median >= 0
                and column not in NON_RATIO_COLUMNS
                and not any(token in column for token in (
                    "_ra", "_de", "_az", "roll", "pitch", "yaw", "q", "temp_", "speed"
                ))
                else None
            )
            rows.append({
                "Payload": PAYLOAD_SECTION.get(telemetry_type, telemetry_type),
                "Kolom": column,
                "Parameter": METRIC_LABELS.get(column, column.replace("_", " ")),
                "N sampel": len(current_values),
                "Pass": len(current_passes),
                "Pass sebelumnya": len(previous_passes),
                "Median": current_median,
                "Median sebelumnya": previous_median,
                "Perubahan median": change,
                "Perubahan [%]": percent,
                "P10": current_values.quantile(0.10) if not current_values.empty else None,
                "P90": current_values.quantile(0.90) if not current_values.empty else None,
                "Minimum": current_values.min() if not current_values.empty else None,
                "Maksimum": current_values.max() if not current_values.empty else None,
                "CI95 bawah": ci_low,
                "CI95 atas": ci_high,
            })
    metrics = pd.DataFrame(rows)
    if not metrics.empty:
        metrics = metrics.sort_values(["Payload", "Kolom"]).reset_index(drop=True)
    future_rows = int(
        pd.Timestamp.now().normalize()
        < valid["report_time"].max().normalize()
    )
    return A3WeeklyReport(
        week_start=start,
        current=current,
        previous=previous,
        metrics=metrics,
        latest_available_time=valid["report_time"].max(),
        excluded_future_rows=future_rows,
    )


def _external_context(start: pd.Timestamp) -> list[str]:
    end = start + pd.Timedelta(days=6)
    flux = {
        date(2026, 12, 1): 108,
        date(2026, 12, 2): 114,
        date(2026, 12, 3): 127,
        date(2026, 12, 4): 122,
        date(2026, 12, 5): 137,
        date(2026, 12, 6): 136,
        date(2026, 12, 7): 125,
        date(2026, 12, 8): 121,
        date(2026, 12, 9): 119,
        date(2026, 12, 10): 119,
        date(2026, 12, 11): 111,
        date(2026, 12, 12): 106,
        date(2026, 12, 13): 105,
        date(2026, 12, 14): 98,
        date(2026, 12, 15): 93,
        date(2026, 12, 16): 89,
        date(2026, 12, 17): 86,
        date(2026, 12, 18): 86,
        date(2026, 12, 19): 84,
        date(2026, 12, 20): 82,
        date(2026, 12, 21): 84,
        date(2026, 12, 22): 87,
    }
    dst_daily_mean = {
        date(2026, 12, 1): -1,
        date(2026, 12, 2): 5,
        date(2026, 12, 3): 3,
        date(2026, 12, 4): -2,
        date(2026, 12, 5): -19,
        date(2026, 12, 6): -19,
        date(2026, 12, 7): -8,
        date(2026, 12, 8): -4,
        date(2026, 12, 9): -2,
        date(2026, 12, 10): -3,
        date(2026, 12, 11): 2,
        date(2026, 12, 12): 0,
        date(2026, 12, 13): 9,
        date(2026, 12, 14): 5,
        date(2026, 12, 15): -10,
        date(2026, 12, 16): -1,
        date(2026, 12, 17): 2,
        date(2026, 12, 18): 7,
        date(2026, 12, 19): 11,
        date(2026, 12, 20): 14,
        date(2026, 12, 21): 14,
        date(2026, 12, 22): 15,
    }
    dates = [
        date_value
        for date_value in flux
        if pd.Timestamp(start).date() <= date_value <= pd.Timestamp(end).date()
    ]
    average_flux = (
        sum(flux[date_value] for date_value in dates) / len(dates)
        if dates
        else None
    )
    dst_dates = [
        date_value
        for date_value in dst_daily_mean
        if pd.Timestamp(start).date() <= date_value <= pd.Timestamp(end).date()
    ]
    average_dst = (
        sum(dst_daily_mean[date_value] for date_value in dst_dates) / len(dst_dates)
        if dst_dates
        else None
    )
    context = []
    if average_flux is not None:
        context.append(
            f"Rata-rata indeks matahari radio 10.7 cm pada periode: "
            f"{average_flux:.1f} sfu."
        )
    if average_dst is not None:
        context.append(
            f"Rata-rata harian Dst real-time pada periode: "
            f"{average_dst:+.1f} nT."
        )
    if start.normalize() == pd.Timestamp("2026-12-21"):
        context.append(
            "Kp 21 Desember berkisar 1.00-2.33 (10 nilai 3-jam terendah "
            "hingga tertinggi pada urutan data), sedangkan 22 Desember "
            "berkisar 0.33-1.00."
        )
    context.append(
        "Informasi ini merupakan kondisi geospace/solar; tidak ada bukti "
        "langsung bahwa kondisi tersebut menyebabkan perubahan payload."
    )
    return context


def build_weekly_report_docx(report: A3WeeklyReport) -> bytes:
    document = Document()
    section = document.sections[0]
    section.orientation = WD_ORIENT.LANDSCAPE
    section.page_width = Inches(11)
    section.page_height = Inches(8.5)
    section.top_margin = Inches(0.55)
    section.bottom_margin = Inches(0.55)
    section.left_margin = Inches(0.65)
    section.right_margin = Inches(0.65)

    title = document.add_heading("LAPAN-A3 Telemetry Report", level=0)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    start = report.week_start
    end = start + pd.Timedelta(days=6)
    document.add_paragraph(
        f"Date: {start:%d/%m/%Y} - {end:%d/%m/%Y}",
        style="Subtitle",
    ).alignment = WD_ALIGN_PARAGRAPH.CENTER

    document.add_heading("Ringkasan periode", level=1)
    document.add_paragraph(
        f"Periode mencakup {len(report.current):,} baris valid dari "
        f"{report.current['pass_id'].nunique():,} pass. Minggu sebelumnya "
        f"memiliki {len(report.previous):,} baris "
        f"dari {report.previous['pass_id'].nunique():,} pass."
    )
    observed_end = report.current["report_time"].max()
    partial = observed_end.normalize() < end.normalize()
    document.add_paragraph(
        f"Rentang observasi aktual: {report.current['report_time'].min():%d/%m/%Y %H:%M} "
        f"sampai {observed_end:%d/%m/%Y %H:%M}"
        f"{' (periode parsial)' if partial else ''}. "
        "Analisis hanya memakai tanggal dan nilai telemetri yang benar-benar tercatat."
    )

    document.add_heading("Metodologi dan unit analisis", level=1)
    document.add_paragraph(
        "Setiap kanal numerik diringkas menjadi median per pass, lalu median "
        "antar-pass dibandingkan dengan minggu sebelumnya. Pendekatan ini mengurangi "
        "pengaruh pass yang memiliki lebih banyak baris. P10/P90, minimum, dan "
        "maksimum membantu melihat sebaran. Interval bootstrap 95% dihitung hanya "
        f"jika masing-masing minggu memiliki minimal {MIN_PASSES_FOR_BOOTSTRAP_CI} "
        "pass. Persentase hanya ditampilkan untuk kanal rasio yang wajar; "
        "quaternion, sudut, suhu, kecepatan, dan nilai ARI/DE/AZ tidak diberi "
        "persentase otomatis."
    )
    if (
        report.current["pass_id"].nunique() < MIN_PASSES_FOR_BOOTSTRAP_CI
        or report.previous["pass_id"].nunique() < MIN_PASSES_FOR_BOOTSTRAP_CI
    ):
        document.add_paragraph(
            f"Minggu ini memiliki {report.current['pass_id'].nunique()} pass dan "
            f"minggu sebelumnya {report.previous['pass_id'].nunique()} pass; "
            "keduanya belum memenuhi minimum lima pass per minggu. Karena itu CI95 "
            "tidak dihitung dan seluruh perubahan di bawah bersifat deskriptif."
        )

    document.add_heading("Cakupan per jenis telemetry", level=2)
    current_counts = report.current.groupby("telemetry_type").agg(
        Sampel=("pass_id", "size"),
        Pass=("pass_id", "nunique"),
    )
    previous_counts = report.previous.groupby("telemetry_type").agg(
        Sampel=("pass_id", "size"),
        Pass=("pass_id", "nunique"),
    )
    coverage = document.add_table(rows=1, cols=5)
    coverage.style = "Light Shading Accent 1"
    for cell, label in zip(
        coverage.rows[0].cells,
        (
            "Jenis telemetry",
            "Sampel minggu ini",
            "Pass minggu ini",
            "Sampel minggu lalu",
            "Pass minggu lalu",
        ),
    ):
        cell.text = label
    for telemetry_type in sorted(
        set(current_counts.index) | set(previous_counts.index)
    ):
        current_type = (
            current_counts.loc[telemetry_type]
            if telemetry_type in current_counts.index
            else None
        )
        previous_type = (
            previous_counts.loc[telemetry_type]
            if telemetry_type in previous_counts.index
            else None
        )
        values = (
            telemetry_type,
            str(int(current_type["Sampel"])) if current_type is not None else "0",
            str(int(current_type["Pass"])) if current_type is not None else "0",
            str(int(previous_type["Sampel"])) if previous_type is not None else "0",
            str(int(previous_type["Pass"])) if previous_type is not None else "0",
        )
        for cell, value in zip(coverage.add_row().cells, values):
            cell.text = value

    document.add_heading("Perubahan relatif terbesar per payload", level=2)
    document.add_paragraph(
        "Sorotan berikut hanya mengurutkan kanal yang memenuhi aturan persentase "
        "dan memiliki sampel pada kedua minggu. Persentase tidak dihitung untuk "
        "arus baterai bertanda, momentum raw, temperatur, kecepatan, quaternion, "
        "atau koordinat/sudut. Gunakan tabel payload untuk delta absolut dan "
        "rentang semua kanal, termasuk yang tidak diberi persentase."
    )
    relative_changes = report.metrics.loc[
        report.metrics["N sampel"].gt(0)
        & report.metrics["Perubahan [%]"].notna()
    ]
    if relative_changes.empty:
        document.add_paragraph(
            "Tidak ada perubahan persentase yang layak ditampilkan pada periode ini."
        )
    else:
        for payload, payload_metrics in relative_changes.groupby("Payload", sort=True):
            largest = payload_metrics.assign(
                _magnitude=payload_metrics["Perubahan [%]"].abs()
            ).nlargest(3, "_magnitude")
            document.add_heading(str(payload), level=3)
            for _, row in largest.iterrows():
                direction = (
                    "naik"
                    if row["Perubahan [%]"] > 0
                    else "turun"
                    if row["Perubahan [%]"] < 0
                    else "tetap"
                )
                ci_text = (
                    f"CI95% delta [{_format_number(row['CI95 bawah'])}, "
                    f"{_format_number(row['CI95 atas'])}]"
                    if pd.notna(row["CI95 bawah"])
                    and pd.notna(row["CI95 atas"])
                    else "CI95% tidak dihitung karena jumlah pass kurang dari lima"
                )
                document.add_paragraph(
                    f"{row['Parameter']} {direction} "
                    f"{abs(row['Perubahan [%]']):.2f}%: median antar-pass "
                    f"{_format_number(row['Median sebelumnya'])} menjadi "
                    f"{_format_number(row['Median'])} "
                    f"(delta {_format_number(row['Perubahan median'])}; "
                    f"{row['Pass']}/{row['Pass sebelumnya']} pass; "
                    f"{row['N sampel']} sampel minggu ini; {ci_text}).",
                    style="List Bullet",
                )

    document.add_heading("Kondisi luar angkasa dan matahari", level=1)
    for item in _external_context(start):
        document.add_paragraph(item, style="List Bullet")

    document.add_heading("Analisis payload utama", level=1)
    for payload in ("POWER", "ADCS", "VAS_STS", "GPS", "LTT"):
        payload_metrics = report.metrics[
            report.metrics["Payload"].astype(str).eq(payload)
        ]
        if payload_metrics.empty:
            continue
        document.add_heading(payload, level=2)
        if payload == "POWER":
            document.add_paragraph(
                "Daya panel, tegangan/arus bus dan baterai dibaca sebagai indikator "
                "neraca daya dan distribusi beban. Sinyal baterai dapat berisi arus "
                "charge/discharge atau pembacaan signed; tanda tidak disimpulkan tanpa "
                "ICD dan konvensi kolom. Eclipse, orientasi panel, mode operasi, dan "
                "pemetaan fuse tidak tersedia lengkap."
            )
        elif payload == "ADCS":
            document.add_paragraph(
                "Angular momentum raw dan wheel HCP mencerminkan distribusi momentum "
                "aktuator pada pembacaan tersedia. Nilai yang besar bukan otomatis "
                "peristiwa gangguan: satuan/raw scaling dan aksi desaturasi dapat "
                "memengaruhi pembacaan. Gerak wheel, coil, dan attitude perlu dianalisis "
                "bersama. Pada 2026-12-22 ada konteks operasi Increase AM; ini adalah "
                "catatan command/folder, bukan bukti nilai wheel hasil satu command."
            )
        elif payload == "VAS_STS":
            document.add_paragraph(
                "Quaternion, Euler, dan koordinat VAS/STS dibaca sebagai laporan "
                "attitude/determinasi. Nilai RA/DE/AZ memerlukan kerangka, definisi "
                "garis of sight, dan kalibrasi sebelum dipetakan ke arah Matahari atau "
                "Bumi. Angka tidak cukup untuk menyimpulkan eclipse atau pointing."
            )
        else:
            document.add_paragraph(
                "Kanal dipaparkan dengan unit/nama yang tersedia. Interpretasi fisik "
                "tetap terbatas oleh definisi decoder dan ICD."
            )

        table = document.add_table(rows=1, cols=10)
        table.style = "Light Shading Accent 1"
        headers = (
            "Parameter", "N", "Pass", "Median kini", "Median lalu",
            "Delta", "Perubahan [%]", "CI95%", "P10-P90", "Min-max",
        )
        for cell, header in zip(table.rows[0].cells, headers):
            cell.text = header
        for _, row in payload_metrics.iterrows():
            ci = (
                f"[{_format_number(row['CI95 bawah'])}, {_format_number(row['CI95 atas'])}]"
                if pd.notna(row["CI95 bawah"]) and pd.notna(row["CI95 atas"])
                else "-"
            )
            values = (
                row["Parameter"],
                str(row["N sampel"]),
                f"{row['Pass']}/{row['Pass sebelumnya']}",
                _format_number(row["Median"]),
                _format_number(row["Median sebelumnya"]),
                _format_number(row["Perubahan median"]),
                (
                    f"{row['Perubahan [%]']:+.2f}%"
                    if pd.notna(row["Perubahan [%]"])
                    else "-"
                ),
                ci,
                f"{_format_number(row['P10'])}-{_format_number(row['P90'])}",
                f"{_format_number(row['Minimum'])}-{_format_number(row['Maksimum'])}",
            )
            for cell, value in zip(table.add_row().cells, values):
                cell.text = str(value)
                for paragraph in cell.paragraphs:
                    for run in paragraph.runs:
                        run.font.size = Pt(7)

    document.add_heading("Hubungan lintas-payload yang perlu diuji", level=1)
    mechanisms = (
        "POWER-ADCS: pergerakan wheel/coil dan perubahan mode attitude dapat "
        "dipasangkan dengan arus bus dan daya panel. Hubungan memerlukan mode "
        "operasi, eclipse, attitude Matahari, dan timestamp sinkron.",
        "ADCS-VAS_STS: wheel HCP, angular momentum, quaternion, dan VAS/STS "
        "perlu dibaca sebagai satu urutan. Quaternion/roll-pitch-yaw dapat "
        "mengikuti aktuasi tetapi satuan dan konvensi frame harus dikonfirmasi.",
        "POWER-VAS_STS: orientasi panel terhadap Matahari dapat memengaruhi "
        "generasi daya, tetapi VAS/STS RA/DE/AZ saja tidak cukup untuk menghitung "
        "Sudut Matahari tanpa vektor Matahari dan kerangka sensor.",
        "ADCS-komunikasi: pointing attitude dapat memengaruhi link margin, "
        "tetapi CSV tidak memuat EIRP, gain antena, RSSI, C/N0, BER, atau frame loss.",
        "Daya-termal: perubahan beban dan temperatur dapat beriringan dengan jeda "
        "termal. Respons termal tidak dapat dipastikan tanpa kalibrasi sensor dan "
        "kontrol lingkungan.",
    )
    for mechanism in mechanisms:
        document.add_paragraph(mechanism, style="List Bullet")

    document.add_heading("Batasan, operasi aktual, dan rujukan", level=1)
    document.add_paragraph(
        "Nama folder operasi menunjukkan aktivitas seperti reupload schedule, "
        "increase angular momentum, trim AZ, set wheel HCP nadir, atau no beep. "
        "Catatan tersebut tidak membuktikan bahwa command berhasil atau bahwa "
        "telemetri sesudahnya adalah dampak langsung. Status command sukses/gagal "
        "tidak tersedia."
    )
    references = (
        "[1] Timothy Pratt, Charles W. Bostian, Jeremy E. Allnutt, "
        "Satellite Communications, edisi ke-2, John Wiley & Sons, 2003, "
        "ISBN 9780471429128.",
        "[2] NOAA Space Weather Prediction Center, Daily Solar Data, "
        "https://services.swpc.noaa.gov/text/daily-solar-indices.txt",
        "[3] NOAA SWPC, estimated planetary K index, "
        "https://services.swpc.noaa.gov/products/noaa-planetary-k-index.json",
        "[4] WDC for Geomagnetism Kyoto, real-time Dst December 2026, "
        "https://wdc.kugi.kyoto-u.ac.jp/dst_realtime/202612/index.html",
        "[5] Gunter's Space Page, LAPAN-A3 mission facts, "
        "https://space.skyrocket.de/doc_sdat/lapan-a3.htm",
    )
    for reference in references:
        document.add_paragraph(reference, style="List Number")
    document.add_paragraph(
        "Rujukan [2]-[4] memberi konteks geospace dan Matahari, bukan korelasi "
        "kausal dengan payload A3. Rujukan [1] dipakai sebagai kerangka telekomunikasi "
        "dan link satelit secara umum; tidak ada klaim bab/halaman buku yang tidak "
        "diverifikasi."
    )

    output = BytesIO()
    document.save(output)
    return output.getvalue()
