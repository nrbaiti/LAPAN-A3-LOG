from __future__ import annotations

from datetime import date

import pandas as pd
import streamlit as st

from a3_weekly_report import (
    build_weekly_report_docx,
    prepare_weekly_report,
    report_filename,
)

from telemetry_parser import CsvSummary, exclude_future_telemetry


ALL_PASSES = "Semua pass"
ALL_STATIONS = "Semua ground station"
ALL_TYPES = "Semua jenis telemetry"

DISPLAY_NAMES = {
    "timestamp_log": "Waktu log",
    "report_time": "Waktu pengukuran",
    "pass_id": "Pass",
    "ground_station": "Ground station",
    "telemetry_type": "Jenis telemetry",
    "source_file": "File sumber",
    "p_sol_total_w": "Total daya panel surya [W]",
    "p_sol_0_w": "Daya panel surya 1 [W]",
    "p_sol_1_w": "Daya panel surya 2 [W]",
    "p_sol_2_w": "Daya panel surya 3 [W]",
    "css_x_plus_ma": "CSS X+ [mA]",
    "css_x_minus_ma": "CSS X- [mA]",
    "css_y_plus_ma": "CSS Y+ [mA]",
    "css_y_minus_ma": "CSS Y- [mA]",
    "css_z_plus_ma": "CSS Z+ [mA]",
    "css_z_minus_ma": "CSS Z- [mA]",
    "temp_x_plus_c": "Temperatur X+ [°C]",
    "temp_x_minus_c": "Temperatur X- [°C]",
    "temp_y_plus_c": "Temperatur Y+ [°C]",
    "temp_y_minus_c": "Temperatur Y- [°C]",
    "temp_z_plus_c": "Temperatur Z+ [°C]",
    "temp_z_minus_c": "Temperatur Z- [°C]",
    "temp_mid_c": "Temperatur tengah [°C]",
    "u_umpb_v": "Tegangan UMPB [V]",
    "i_umpb_ma": "Arus UMPB [mA]",
    "p_sol_total_w": "Daya total panel surya [W]",
    "p_sol_0_w": "Daya panel surya 0 [W]",
    "p_sol_1_w": "Daya panel surya 1 [W]",
    "p_sol_2_w": "Daya panel surya 2 [W]",
    "i_sol_0_ma": "Arus panel surya 0 [mA]",
    "i_sol_1_ma": "Arus panel surya 1 [mA]",
    "i_sol_2_ma": "Arus panel surya 2 [mA]",
    "batt_1_v": "Tegangan baterai 1 [V]",
    "batt_2_v": "Tegangan baterai 2 [V]",
    "batt_3_v": "Tegangan baterai 3 [V]",
    "batt_1_ma": "Arus baterai 1 [mA]",
    "batt_2_ma": "Arus baterai 2 [mA]",
    "batt_3_ma": "Arus baterai 3 [mA]",
    "angular_momentum_raw": "Angular momentum (raw)",
    "vas_sts_ra": "VAS/STS RA",
    "vas_sts_de": "VAS/STS DE",
    "vas_sts_az": "VAS/STS AZ",
    "ltt_diff_ra": "LTT delta RA (raw)",
    "ltt_diff_de": "LTT delta DE (raw)",
    "roll_deg": "Roll [°]",
    "pitch_deg": "Pitch [°]",
    "yaw_deg": "Yaw [°]",
    "x_m": "GPS X [m]",
    "y_m": "GPS Y [m]",
    "z_m": "GPS Z [m]",
    "vx_mps": "GPS Vx [m/s]",
    "vy_mps": "GPS Vy [m/s]",
    "vz_mps": "GPS Vz [m/s]",
    "pdop": "GPS PDOP",
    "num_tracked_sat": "GPS satelit terlacak",
}
DISPLAY_NAMES.update(
    {
        f"i_fuse_{index}_ma": f"Arus fuse {index} [mA]"
        for index in range(8)
    }
)

WEEKLY_REPORT_SERIES = (
    ("POWER", "UMPB voltage", ("u_umpb_v",)),
    ("POWER", "UMPB current", ("i_umpb_ma",)),
    (
        "POWER",
        "Solar panel current",
        ("i_sol_0_ma", "i_sol_1_ma", "i_sol_2_ma"),
    ),
    (
        "POWER",
        "Solar panel power",
        ("p_sol_0_w", "p_sol_1_w", "p_sol_2_w", "p_sol_total_w"),
    ),
    ("POWER", "Battery voltage", ("batt_1_v", "batt_2_v", "batt_3_v")),
    ("POWER", "Battery current", ("batt_1_ma", "batt_2_ma", "batt_3_ma")),
    (
        "POWER",
        "Fuse current",
        tuple(f"i_fuse_{index}_ma" for index in range(8)),
    ),
    ("ADCS", "Angular momentum", ("angular_momentum_raw",)),
    (
        "ADCS",
        "Reaction wheel speed",
        (
            "wheel_x_speed_rpm",
            "wheel_y_speed_rpm",
            "wheel_z_speed_rpm",
            "wheel_hcp_speed_rpm",
        ),
    ),
    ("ADCS", "VAS/STS coordinates", ("vas_sts_ra", "vas_sts_de", "vas_sts_az")),
    ("ADCS", "LTT labeled angular deltas", ("ltt_diff_ra", "ltt_diff_de")),
)


def display_name(column: str) -> str:
    return DISPLAY_NAMES.get(column, column.replace("_", " "))


def prepare_dashboard_data(data: pd.DataFrame) -> pd.DataFrame:
    working, _ = exclude_future_telemetry(data)
    working["timestamp_log"] = pd.to_datetime(
        working["timestamp_log"], format="mixed", errors="coerce"
    )
    if "pcu_system_time" in working.columns:
        pcu_time_text = working["pcu_system_time"].astype("string").str.slice(0, 19)
        pcu_times = pd.to_datetime(
            pcu_time_text,
            format="%Y-%m-%d %H:%M:%S",
            errors="coerce",
        )
        is_pcu = working["telemetry_type"].astype(str).eq("PCU")
        working["report_time"] = pcu_times.where(
            is_pcu, working["timestamp_log"]
        ).fillna(working["timestamp_log"])
    else:
        working["report_time"] = working["timestamp_log"]

    if "ground_station" not in working.columns:
        working["ground_station"] = "Tidak diketahui"
    working["ground_station"] = (
        working["ground_station"].fillna("Tidak diketahui").astype(str).str.strip()
    )
    working.loc[working["ground_station"] == "", "ground_station"] = "Tidak diketahui"
    working["telemetry_type"] = (
        working["telemetry_type"].fillna("Tidak diketahui").astype(str)
    )
    working["pass_id"] = working["pass_id"].fillna("Tidak diketahui").astype(str)
    return working


def numeric_columns(frame: pd.DataFrame) -> list[str]:
    excluded = {
        "gps_week",
        "gps_sow_s",
        "gps_utc_s",
        "sts_seq_num",
        "timestamp_log",
        "report_time",
        "pass_id",
        "pass_start_time",
        "ground_station",
        "source_kind",
        "source_file",
        "telemetry_type",
        "spacecraft_mode",
        "nav_status",
    }
    numeric = []
    for column in frame.columns:
        if column in excluded:
            continue
        if pd.to_numeric(frame[column], errors="coerce").notna().any():
            numeric.append(column)
    return numeric


def _station_filter(frame: pd.DataFrame, key: str) -> pd.DataFrame:
    options = [
        ALL_STATIONS,
        *sorted(frame["ground_station"].dropna().astype(str).unique()),
    ]
    station = st.sidebar.selectbox("Ground station", options, key=key)
    if station != ALL_STATIONS:
        return frame[frame["ground_station"] == station].copy()
    return frame.copy()


def _date_filter(
    frame: pd.DataFrame,
    timestamp_column: str,
    key: str,
) -> pd.DataFrame:
    valid_times = frame[timestamp_column].dropna()
    if valid_times.empty:
        st.sidebar.info("Tidak ada timestamp valid untuk filter tanggal.")
        return frame.iloc[0:0].copy()
    first_date = valid_times.min().date()
    last_date = valid_times.max().date()
    selected_range = st.sidebar.date_input(
        "Rentang tanggal",
        value=(first_date, last_date),
        min_value=first_date,
        max_value=last_date,
        key=key,
    )
    if isinstance(selected_range, tuple) and len(selected_range) == 2:
        start_date, end_date = selected_range
        return frame[
            frame[timestamp_column].dt.date.between(start_date, end_date)
        ].copy()
    return frame


def _summary_metrics(frame: pd.DataFrame) -> None:
    columns = st.columns(4)
    columns[0].metric("Baris tersaring", f"{len(frame):,}", border=True)
    columns[1].metric(
        "Pass tersedia",
        f"{frame['pass_id'].nunique():,}",
        border=True,
    )
    columns[2].metric(
        "Jenis telemetry",
        f"{frame['telemetry_type'].nunique():,}",
        border=True,
    )
    columns[3].metric(
        "Ground station",
        f"{frame['ground_station'].nunique():,}",
        border=True,
    )


def _numeric_range_table(frame: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    rows = []
    for column in columns:
        values = pd.to_numeric(frame[column], errors="coerce").dropna()
        if values.empty:
            continue
        rows.append(
            {
                "Parameter": display_name(column),
                "Sampel": len(values),
                "Minimum": values.min(),
                "Median": values.median(),
                "Maksimum": values.max(),
            }
        )
    return pd.DataFrame(rows)


def _render_trend(
    frame: pd.DataFrame,
    timestamp_column: str,
    key: str,
    *,
    allow_multiple: bool = False,
) -> None:
    available = numeric_columns(frame)
    if not available:
        st.info("Tidak ada kolom numerik terisi untuk dibuat grafik.")
        return

    if allow_multiple:
        selected = st.multiselect(
            "Parameter yang ditampilkan",
            available,
            default=available[: min(3, len(available))],
            format_func=display_name,
            key=key,
        )
        if not selected:
            st.info("Pilih setidaknya satu parameter.")
            return
        chart_frame = frame[[timestamp_column, *selected]].copy()
        for column in selected:
            chart_frame[column] = pd.to_numeric(chart_frame[column], errors="coerce")
        chart_frame = chart_frame.dropna(subset=[timestamp_column]).sort_values(
            timestamp_column
        )
        chart_frame = chart_frame.dropna(subset=selected, how="all")
        if chart_frame.empty:
            st.info("Tidak ada nilai valid untuk parameter yang dipilih.")
            return
        if len(chart_frame) > 10_000:
            chart_frame = chart_frame.iloc[:: (len(chart_frame) // 10_000 + 1)]
        chart_frame = chart_frame.rename(
            columns={column: display_name(column) for column in selected}
        )
        st.line_chart(
            chart_frame,
            x=timestamp_column,
            y=[display_name(column) for column in selected],
            alt="Tren parameter telemetri terhadap waktu",
        )
        return

    selected_column = st.selectbox(
        "Variabel",
        available,
        format_func=display_name,
        key=key,
    )
    chart_frame = frame[[timestamp_column, selected_column]].copy()
    chart_frame[selected_column] = pd.to_numeric(
        chart_frame[selected_column], errors="coerce"
    )
    chart_frame = chart_frame.dropna().sort_values(timestamp_column)
    if len(chart_frame) > 10_000:
        chart_frame = chart_frame.iloc[:: (len(chart_frame) // 10_000 + 1)]
    if chart_frame.empty:
        st.info("Tidak ada pasangan nilai dan timestamp yang valid.")
        return
    chart_frame = chart_frame.rename(columns={selected_column: "Nilai"})
    st.line_chart(
        chart_frame,
        x=timestamp_column,
        y="Nilai",
        alt=f"Tren {display_name(selected_column)} terhadap waktu",
    )


def render_pass_analysis(data: pd.DataFrame) -> None:
    st.subheader("Analisis per pass")
    st.caption(
        "Eksplorasi nilai CSV per stasiun, pass, jenis telemetri, dan rentang "
        "tanggal. Nama kolom dan satuan selain yang tervalidasi tetap ditampilkan "
        "sebagai label mentah."
    )

    station_data = _station_filter(data, "pass_station")
    pass_options = [
        ALL_PASSES,
        *station_data["pass_id"].dropna().astype(str).drop_duplicates().tolist(),
    ]
    selected_pass = st.sidebar.selectbox(
        "Pass",
        pass_options,
        index=1 if len(pass_options) > 1 else 0,
        key="pass_filter",
    )
    filtered = station_data.copy()
    if selected_pass != ALL_PASSES:
        filtered = filtered[filtered["pass_id"] == selected_pass]
    filtered = _date_filter(filtered, "report_time", "pass_dates")

    type_options = sorted(filtered["telemetry_type"].dropna().unique())
    selected_types = st.sidebar.multiselect(
        "Jenis telemetry",
        type_options,
        default=type_options,
        key="pass_telemetry_types",
    )
    filtered = filtered[filtered["telemetry_type"].isin(selected_types)].copy()

    _summary_metrics(filtered)
    if filtered.empty:
        st.info("Tidak ada sampel yang sesuai dengan filter.")
        return

    st.markdown("#### Tren terhadap waktu")
    if selected_pass == ALL_PASSES:
        st.info("Pilih satu pass di panel kiri untuk melihat tren waktunya.")
    else:
        _render_trend(filtered, "report_time", "pass_metric")

    st.markdown("#### Hubungan dua variabel")
    available = numeric_columns(filtered)
    if len(available) < 2:
        st.info("Belum cukup kolom numerik terisi untuk membandingkan dua variabel.")
    else:
        first, second = st.columns(2)
        x_column = first.selectbox(
            "Variabel X",
            available,
            format_func=display_name,
            key="scatter_x",
        )
        y_options = [column for column in available if column != x_column]
        y_column = second.selectbox(
            "Variabel Y",
            y_options,
            format_func=display_name,
            key="scatter_y",
        )
        pairs = filtered[[x_column, y_column]].apply(
            pd.to_numeric, errors="coerce"
        ).dropna()
        if pairs.empty:
            st.info("Tidak ada baris yang berisi kedua variabel ini.")
        else:
            pairs = pairs.rename(
                columns={
                    x_column: display_name(x_column),
                    y_column: display_name(y_column),
                }
            )
            st.scatter_chart(
                pairs,
                x=display_name(x_column),
                y=display_name(y_column),
                alt="Hubungan dua parameter pada sampel yang sama",
            )

    st.markdown("#### Rentang nilai pada filter")
    ranges = _numeric_range_table(filtered, available)
    if ranges.empty:
        st.info("Tidak ada nilai numerik untuk diringkas.")
    else:
        st.dataframe(
            ranges,
            hide_index=True,
            alt="Rentang nilai numerik pada data yang difilter",
        )
    with st.expander("Data sampel"):
        st.dataframe(
            filtered.drop(columns=["report_time"]),
            hide_index=True,
            alt="Baris telemetry yang sesuai dengan filter",
        )
        st.download_button(
            "Unduh data tersaring sebagai CSV",
            data=filtered.drop(columns=["report_time"]).to_csv(index=False).encode(
                "utf-8-sig"
            ),
            file_name="lapan_a3_telemetry_pass.csv",
            mime="text/csv",
            key="download_pass_data",
        )


def render_daily_report(data: pd.DataFrame) -> None:
    st.subheader("Laporan harian")
    st.caption(
        "Ringkasan cakupan dan nilai yang tercatat. Data ini bukan diagnosis "
        "kesehatan satelit; interpretasi bergantung pada decoder dan satuan "
        "yang disetujui."
    )
    station_data = _station_filter(data, "daily_station")
    valid = station_data.dropna(subset=["report_time"])
    available_dates = sorted(valid["report_time"].dt.date.dropna().unique())
    if not available_dates:
        st.info("Tidak ada timestamp valid untuk menyusun laporan harian.")
        return

    report_date = st.sidebar.selectbox(
        "Tanggal laporan",
        available_dates,
        index=len(available_dates) - 1,
        key="daily_date",
    )
    daily = valid[valid["report_time"].dt.date == report_date].sort_values(
        "report_time"
    )
    metrics = st.columns(4)
    metrics[0].metric("Tanggal", report_date.isoformat(), border=True)
    metrics[1].metric("Pass terpantau", f"{daily['pass_id'].nunique():,}", border=True)
    metrics[2].metric("Sampel", f"{len(daily):,}", border=True)
    metrics[3].metric(
        "Jenis telemetry", f"{daily['telemetry_type'].nunique():,}", border=True
    )
    st.caption(
        f"Rentang waktu data: {daily['report_time'].min():%H:%M:%S}–"
        f"{daily['report_time'].max():%H:%M:%S}."
    )

    coverage = (
        daily.groupby("telemetry_type", dropna=False)
        .agg(
            Sampel=("telemetry_type", "size"),
            Pass=("pass_id", "nunique"),
            Mulai=("report_time", "min"),
            Terakhir=("report_time", "max"),
        )
        .reset_index()
        .rename(columns={"telemetry_type": "Jenis telemetry"})
    )
    st.markdown("#### Cakupan data")
    st.dataframe(
        coverage,
        hide_index=True,
        alt="Jumlah sampel, pass, dan waktu pencatatan per jenis telemetry",
    )
    coverage_chart = coverage.set_index("Jenis telemetry")[["Sampel"]]
    st.bar_chart(
        coverage_chart,
        alt="Jumlah sampel harian berdasarkan jenis telemetry",
    )

    types = sorted(daily["telemetry_type"].dropna().unique())
    if types:
        selected_type = st.segmented_control(
            "Jenis telemetry untuk tren",
            types,
            default=types[0],
            key="daily_trend_type",
        )
        if selected_type:
            subset = daily[daily["telemetry_type"] == selected_type]
            st.markdown("#### Tren parameter")
            _render_trend(
                subset,
                "report_time",
                "daily_metrics",
                allow_multiple=True,
            )
            ranges = _numeric_range_table(subset, numeric_columns(subset))
            if not ranges.empty:
                st.markdown("#### Ringkasan rentang harian")
                st.dataframe(
                    ranges,
                    hide_index=True,
                    alt="Rentang numerik harian untuk jenis telemetry terpilih",
                )

    with st.expander("Data sampel"):
        st.dataframe(
            daily.drop(columns=["report_time"]),
            hide_index=True,
            alt="Seluruh sampel telemetry untuk tanggal laporan",
        )
        st.download_button(
            "Unduh sampel harian sebagai CSV",
            data=daily.drop(columns=["report_time"]).to_csv(index=False).encode(
                "utf-8-sig"
            ),
            file_name=f"lapan_a3_{report_date:%Y%m%d}.csv",
            mime="text/csv",
            key="download_daily_data",
        )


def build_weekly_summary(frame: pd.DataFrame, metric: str) -> pd.DataFrame:
    working = frame.dropna(subset=["report_time"]).copy()
    working[metric] = pd.to_numeric(working[metric], errors="coerce")
    working = working.dropna(subset=[metric])
    if working.empty:
        return pd.DataFrame()
    working["week_start"] = working["report_time"].dt.to_period("W-SUN").dt.start_time
    summary = (
        working.groupby("week_start")
        .agg(
            sample_count=(metric, "count"),
            pass_count=("pass_id", "nunique"),
            median_value=(metric, "median"),
            mean_value=(metric, "mean"),
            minimum_value=(metric, "min"),
            maximum_value=(metric, "max"),
        )
        .reset_index()
        .sort_values("week_start")
    )
    week_index = pd.date_range(
        summary["week_start"].min(),
        summary["week_start"].max(),
        freq="7D",
        name="week_start",
    )
    summary = summary.set_index("week_start").reindex(week_index)
    summary.index.name = "week_start"
    summary = summary.reset_index()
    summary["sample_count"] = summary["sample_count"].fillna(0).astype(int)
    summary["pass_count"] = summary["pass_count"].fillna(0).astype(int)
    summary["previous_week_samples"] = summary["sample_count"].shift(1, fill_value=0)
    summary["median_change"] = summary["median_value"].diff()
    previous_median = summary["median_value"].shift(1)
    summary["median_change_percent"] = (
        summary["median_value"].div(previous_median).sub(1).mul(100)
    )
    summary.loc[previous_median.eq(0), "median_change_percent"] = float("nan")
    return summary


def build_weekly_report_summary(
    frame: pd.DataFrame,
    metrics: tuple[str, ...],
    week_start: pd.Timestamp,
) -> pd.DataFrame:
    current_start = pd.Timestamp(week_start).normalize()
    previous_start = current_start - pd.Timedelta(days=7)
    current_end = current_start + pd.Timedelta(days=7)
    previous_data = frame[
        frame["report_time"].ge(previous_start)
        & frame["report_time"].lt(current_start)
    ]
    current_data = frame[
        frame["report_time"].ge(current_start)
        & frame["report_time"].lt(current_end)
    ]
    rows = []
    for metric in metrics:
        if metric not in frame.columns:
            continue
        previous_values = pd.to_numeric(
            previous_data[metric], errors="coerce"
        ).dropna()
        current_values = pd.to_numeric(current_data[metric], errors="coerce").dropna()
        if current_values.empty:
            continue
        previous_median = previous_values.median()
        current_median = current_values.median()
        change = (
            current_median - previous_median
            if not previous_values.empty
            else float("nan")
        )
        change_percent = (
            change / previous_median * 100
            if not previous_values.empty and previous_median != 0
            else float("nan")
        )
        rows.append(
            {
                "metric": metric,
                "sample_count": len(current_values),
                "previous_sample_count": len(previous_values),
                "previous_median": previous_median,
                "median_value": current_median,
                "median_change": change,
                "median_change_percent": change_percent,
            }
        )
    return pd.DataFrame(rows)


def _render_weekly_report(working: pd.DataFrame) -> None:
    valid = working.dropna(subset=["report_time"])
    if valid.empty:
        st.info("Tidak ada timestamp valid untuk menyusun laporan mingguan.")
        return

    weeks = sorted(
        pd.Timestamp(week)
        for week in valid["report_time"].dt.to_period("W-SUN").dt.start_time.unique()
    )
    selected_week = st.selectbox(
        "Minggu laporan (Senin–Minggu)",
        weeks,
        index=len(weeks) - 1,
        format_func=lambda start: (
            f"{start:%Y-%m-%d} – {(start + pd.Timedelta(days=6)):%Y-%m-%d}"
        ),
        key="weekly_report_week",
    )
    week_end = selected_week + pd.Timedelta(days=7)
    report_data = valid[
        valid["report_time"].ge(selected_week) & valid["report_time"].lt(week_end)
    ].sort_values("report_time")
    previous_start = selected_week - pd.Timedelta(days=7)
    previous_data = valid[
        valid["report_time"].ge(previous_start)
        & valid["report_time"].lt(selected_week)
    ]
    st.markdown(
        f"#### Laporan telemetri: {selected_week:%d/%m/%Y} – "
        f"{(week_end - pd.Timedelta(days=1)):%d/%m/%Y}"
    )
    st.caption(
        f"Data teramati pada {report_data['report_time'].min():%d/%m/%Y %H:%M}–"
        f"{report_data['report_time'].max():%d/%m/%Y %H:%M}. "
        "Periode yang belum memiliki data tetap ditampilkan sebagai minggu "
        "parsial; semua waktu mengikuti timestamp laporan."
    )
    cards = st.columns(4)
    cards[0].metric("Pass", f"{report_data['pass_id'].nunique():,}", border=True)
    cards[1].metric("Sampel telemetry", f"{len(report_data):,}", border=True)
    cards[2].metric(
        "Jenis telemetry",
        f"{report_data['telemetry_type'].nunique():,}",
        border=True,
    )
    cards[3].metric(
        "Sampel minggu sebelumnya",
        f"{len(previous_data):,}",
        border=True,
    )

    report_metrics = tuple(
        metric
        for _, _, metrics in WEEKLY_REPORT_SERIES
        for metric in metrics
        if metric in report_data.columns
    )
    summary = build_weekly_report_summary(valid, report_metrics, selected_week)
    if summary.empty:
        st.info("Tidak ada parameter bernilai numerik pada minggu yang dipilih.")
    else:
        st.markdown("##### Ringkasan perubahan median vs minggu sebelumnya")
        display = summary.copy()
        display["metric"] = display["metric"].map(display_name)
        display = display.rename(
            columns={
                "metric": "Parameter",
                "sample_count": "Sampel minggu ini",
                "previous_sample_count": "Sampel minggu sebelumnya",
                "previous_median": "Median minggu sebelumnya",
                "median_value": "Median minggu ini",
                "median_change": "Perubahan median",
                "median_change_percent": "Perubahan median [%]",
            }
        )
        st.dataframe(
            display,
            hide_index=True,
            alt="Perbandingan median parameter telemetri dengan minggu sebelumnya",
        )
        st.download_button(
            "Unduh ringkasan mingguan CSV",
            data=display.to_csv(index=False).encode("utf-8-sig"),
            file_name=f"lapan_a3_weekly_{selected_week:%Y%m%d}.csv",
            mime="text/csv",
            key="download_weekly_report",
        )
        a3_report = prepare_weekly_report(valid, selected_week)
        st.download_button(
            "Unduh laporan teknis mingguan Word",
            data=build_weekly_report_docx(a3_report),
            file_name=report_filename(selected_week),
            mime=(
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            ),
            key="download_weekly_report_docx",
        )

    active_section = None
    for section, title, metrics in WEEKLY_REPORT_SERIES:
        available = [
            metric
            for metric in metrics
            if metric in report_data.columns
            and pd.to_numeric(report_data[metric], errors="coerce").notna().any()
        ]
        if not available:
            continue
        if section != active_section:
            st.markdown(f"#### {section}")
            active_section = section
        st.markdown(f"##### {title}")
        chart = report_data[["report_time", *available]].copy()
        for metric in available:
            chart[metric] = pd.to_numeric(chart[metric], errors="coerce")
        chart = chart.dropna(subset=["report_time"]).sort_values("report_time")
        chart = chart.dropna(subset=available, how="all")
        if len(chart) > 10_000:
            chart = chart.iloc[:: (len(chart) // 10_000 + 1)]
        chart = chart.rename(
            columns={metric: display_name(metric) for metric in available}
        )
        st.line_chart(
            chart,
            x="report_time",
            y=[display_name(metric) for metric in available],
            alt=f"Tren {title} pada minggu terpilih",
        )

    if not report_data.empty:
        station_usage = (
            report_data.groupby("ground_station")
            .agg(
                Pass=("pass_id", "nunique"),
                Sampel=("pass_id", "size"),
            )
            .reset_index()
        )
        if not station_usage.empty:
            st.markdown("#### GS USAGE")
            st.bar_chart(
                station_usage,
                x="ground_station",
                y="Pass",
                alt="Jumlah pass telemetri yang tercatat per ground station",
            )
            st.dataframe(
                station_usage,
                hide_index=True,
                alt="Jumlah pass dan sampel telemetri per ground station",
            )
            st.caption(
                "CSV all-passes tidak memuat hasil command sukses/gagal; "
                "bagian ini menunjukkan pass dan sampel yang tercatat per "
                "stasiun, bukan tingkat keberhasilan command."
            )
    st.caption(
        "Perubahan adalah perbandingan statistik nilai yang tercatat, bukan "
        "diagnosis kesehatan, alarm batas operasi, atau interpretasi attitude. "
        "Makna parameter turunan memerlukan ICD dan batas engineering yang "
        "disetujui."
    )


def render_weekly_analysis(data: pd.DataFrame) -> None:
    st.subheader("Analisis perubahan telemetri mingguan")
    st.caption(
        "Pilih satu jenis telemetry dan parameter agar sumber pengukuran tidak "
        "tercampur. Minggu dihitung Senin–Minggu."
    )
    working = _station_filter(data, "weekly_station")
    _render_weekly_report(working)
    st.divider()
    st.markdown("#### Analisis parameter pilihan")
    weekly_types = [
        telemetry_type
        for telemetry_type, group in working.groupby("telemetry_type")
        if numeric_columns(group)
    ]
    if not weekly_types:
        st.info("Tidak ada parameter numerik untuk analisis mingguan.")
        return

    default_type = "PCU" if "PCU" in weekly_types else weekly_types[0]
    telemetry_type = st.selectbox(
        "Jenis telemetry",
        weekly_types,
        index=weekly_types.index(default_type),
        key="weekly_type",
    )
    type_data = working[working["telemetry_type"] == telemetry_type].copy()
    metrics = numeric_columns(type_data)
    preferred_metric = next(
        (
            candidate
            for candidate in ("p_sol_total_w", "batt_1_ma", "css_x_plus_ma")
            if candidate in metrics
        ),
        metrics[0],
    )
    metric = st.selectbox(
        "Parameter yang dianalisis",
        metrics,
        index=metrics.index(preferred_metric),
        format_func=display_name,
        key="weekly_metric",
    )
    summary = build_weekly_summary(type_data, metric)
    if summary.empty:
        st.info("Belum ada nilai dan timestamp valid untuk parameter ini.")
        return

    latest = summary.iloc[-1]
    cards = st.columns(3)
    cards[0].metric("Median minggu terbaru", f"{latest['median_value']:,.4g}", border=True)
    cards[1].metric("Sampel minggu terbaru", f"{int(latest['sample_count']):,}", border=True)
    if latest["previous_week_samples"] > 0 and pd.notna(latest["median_change"]):
        delta = f"{latest['median_change']:+,.4g}"
        if pd.notna(latest["median_change_percent"]):
            delta += f" ({latest['median_change_percent']:+.2f}%)"
    else:
        delta = "Tidak ada data minggu sebelumnya"
    cards[2].metric("Perubahan median mingguan", delta, border=True)

    visible_weeks = st.selectbox(
        "Rentang minggu yang ditampilkan",
        [
            "8 minggu terakhir",
            "12 minggu terakhir",
            "26 minggu terakhir",
            "52 minggu terakhir",
            "Seluruh periode",
        ],
        index=1,
        key="weekly_range",
    )
    count_by_range = {
        "8 minggu terakhir": 8,
        "12 minggu terakhir": 12,
        "26 minggu terakhir": 26,
        "52 minggu terakhir": 52,
        "Seluruh periode": None,
    }
    number_of_weeks = count_by_range[visible_weeks]
    visible = (
        summary.tail(number_of_weeks)
        if number_of_weeks is not None
        else summary
    )
    chart = visible[["week_start", "median_value"]].rename(
        columns={
            "week_start": "Awal minggu",
            "median_value": "Median mingguan",
        }
    )
    st.line_chart(
        chart,
        x="Awal minggu",
        y="Median mingguan",
        alt=f"Median mingguan {display_name(metric)}",
    )
    changes = visible.dropna(subset=["median_change_percent"])
    if not changes.empty:
        change_chart = changes[["week_start", "median_change_percent"]].rename(
            columns={
                "week_start": "Awal minggu",
                "median_change_percent": "Perubahan median [%]",
            }
        )
        st.bar_chart(
            change_chart,
            x="Awal minggu",
            y="Perubahan median [%]",
            alt="Persentase perubahan median dari minggu sebelumnya",
        )

    display = visible[
        [
            "week_start",
            "sample_count",
            "pass_count",
            "median_value",
            "previous_week_samples",
            "median_change",
            "median_change_percent",
            "minimum_value",
            "maximum_value",
        ]
    ].rename(
        columns={
            "week_start": "Awal minggu",
            "sample_count": "Jumlah sampel",
            "pass_count": "Jumlah pass",
            "median_value": "Median mingguan",
            "previous_week_samples": "Sampel minggu sebelumnya",
            "median_change": "Selisih median vs minggu sebelumnya",
            "median_change_percent": "Perubahan median [%]",
            "minimum_value": "Minimum",
            "maximum_value": "Maksimum",
        }
    )
    st.dataframe(
        display,
        hide_index=True,
        alt="Ringkasan perubahan parameter telemetri per minggu",
    )
    st.caption(
        "Perubahan menunjukkan pergeseran nilai telemetri, bukan penilaian "
        "kesehatan satelit atau batas operasi."
    )


def render_telemetry_overview(data: pd.DataFrame) -> None:
    st.subheader("Ikhtisar telemetri")
    st.caption(
        "Ringkasan cakupan dan nilai terakhir berdasarkan unggahan. Ini bukan "
        "diagnosis kesehatan atau penilaian batas operasi."
    )
    overview = _station_filter(data, "overview_station")
    overview = overview.dropna(subset=["report_time"]).sort_values("report_time")
    if overview.empty:
        st.info("Tidak ada data dengan timestamp valid untuk filter ini.")
        return

    latest = overview["report_time"].max()
    first_recent = latest.normalize() - pd.Timedelta(days=6)
    recent = overview[overview["report_time"].between(first_recent, latest)]
    cards = st.columns(4)
    cards[0].metric("Timestamp terbaru", latest.strftime("%Y-%m-%d %H:%M:%S"), border=True)
    cards[1].metric("Pass dalam 7 hari data", f"{recent['pass_id'].nunique():,}", border=True)
    cards[2].metric(
        "Jenis telemetry dalam 7 hari",
        f"{recent['telemetry_type'].nunique():,}",
        border=True,
    )
    cards[3].metric(
        "Ground station dalam 7 hari",
        f"{recent['ground_station'].nunique():,}",
        border=True,
    )

    first_day = latest.normalize() - pd.Timedelta(days=6)
    recent = overview[overview["report_time"].between(first_day, latest)].copy()
    recent["Hari"] = recent["report_time"].dt.normalize()
    coverage = (
        recent.groupby(["Hari", "telemetry_type"])
        .size()
        .unstack(fill_value=0)
        .reindex(pd.date_range(first_day, latest.normalize(), freq="D"), fill_value=0)
    )
    coverage.index.name = "Hari"
    st.markdown("#### Cakupan data selama 7 hari terakhir")
    st.bar_chart(
        coverage,
        alt="Jumlah sampel per hari berdasarkan jenis telemetry",
    )

    snapshot_rows = []
    for telemetry_type, group in overview.groupby("telemetry_type"):
        for column in numeric_columns(group):
            available = group.dropna(subset=[column])
            if available.empty:
                continue
            last_row = available.iloc[-1]
            snapshot_rows.append(
                {
                    "Jenis telemetry": telemetry_type,
                    "Parameter": display_name(column),
                    "Nilai terakhir": last_row[column],
                    "Waktu": last_row["report_time"],
                    "Pass": last_row["pass_id"],
                }
            )
    st.markdown("#### Pembacaan terakhir per jenis telemetry")
    if snapshot_rows:
        st.dataframe(
            pd.DataFrame(snapshot_rows),
            hide_index=True,
            alt="Nilai numerik terakhir dari setiap jenis telemetry",
        )
    else:
        st.info("Belum ada parameter numerik untuk diringkas.")


def render_data_quality(data: pd.DataFrame, summary: CsvSummary) -> None:
    st.subheader("Kualitas data")
    st.caption(
        "Pemeriksaan struktural pada CSV; nilai ekstrem tidak dianggap anomali "
        "engineering karena ICD dan batas tervalidasi belum tersedia."
    )
    quality_columns = st.columns(4)
    quality_columns[0].metric("Baris", f"{len(data):,}", border=True)
    quality_columns[1].metric(
        "Kolom",
        f"{len(data.columns):,}",
        border=True,
    )
    quality_columns[2].metric("Baris duplikat", f"{summary.duplicate_rows:,}", border=True)
    quality_columns[3].metric("Sel kosong", f"{summary.missing_cells:,}", border=True)
    if summary.invalid_timestamps:
        st.warning(
            f"{summary.invalid_timestamps:,} baris memiliki timestamp yang tidak "
            "valid dan tidak akan masuk ke grafik berbasis waktu."
        )
    missing_columns = summary.missing_required_columns
    if missing_columns:
        st.error("Kolom wajib tidak ditemukan: " + ", ".join(missing_columns))

    valid = data.dropna(subset=["report_time"]).copy()
    if not valid.empty:
        daily_counts = valid.set_index("report_time").resample("1D").size()
        no_sample_days = daily_counts[daily_counts == 0].index
        st.write(
            {
                "Timestamp pertama": valid["report_time"].min(),
                "Timestamp terakhir": valid["report_time"].max(),
                "Hari tanpa sampel dalam rentang": len(no_sample_days),
            }
        )
        if len(no_sample_days):
            st.dataframe(
                pd.DataFrame({"Hari tanpa sampel": no_sample_days}),
                hide_index=True,
                alt="Tanggal tanpa sampel telemetri di dalam rentang data",
            )
    st.dataframe(
        pd.DataFrame(
            {
                "Kolom": data.columns,
                "Nilai kosong": [int(data[column].isna().sum()) for column in data],
                "Tipe data": [str(data[column].dtype) for column in data],
            }
        ).sort_values("Nilai kosong", ascending=False),
        hide_index=True,
        alt="Jumlah data kosong dan tipe data setiap kolom",
    )
