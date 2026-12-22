from __future__ import annotations

from pathlib import Path
from zipfile import BadZipFile

import openpyxl
import pandas as pd
import streamlit as st

from telemetry_dashboard import (
    prepare_dashboard_data,
    render_data_quality,
    render_daily_report,
    render_pass_analysis,
    render_telemetry_overview,
    render_weekly_analysis,
)
from telemetry_parser import (
    PUBLIC_EVENT_COLUMNS,
    inspect_xlsx,
    parse_text_events,
    read_csv_upload,
    summarize_binary,
    summarize_csv,
)


st.set_page_config(
    page_title="Analisis telemetri LAPAN-A3",
    page_icon=":material/satellite_alt:",
    layout="wide",
)

st.title("Dashboard telemetri LAPAN-A3")
st.caption(
    "Hasil lokal all-passes dimuat otomatis. Anda juga dapat mengunggah CSV "
    "untuk menggantikannya selama sesi ini."
)
st.warning(
    "Aplikasi publik memproses file di server Streamlit Cloud. Jangan unggah "
    "data pemerintah yang dibatasi tanpa persetujuan untuk pemrosesan cloud. "
    "Nilai CSV ditampilkan apa adanya; parser tidak menebak decoder atau batas "
    "operasi A3.",
    icon=":material/lock:",
)

uploaded_csv = st.sidebar.file_uploader(
    "Unggah CSV telemetry",
    type=["csv"],
    key="all_passes_upload",
)
with st.sidebar.expander("Periksa file log mentah A3"):
    uploaded_raw_files = st.file_uploader(
        "Unggah TXT, PCDHS, atau XLSX",
        type=["txt", "pcdhs", "xlsx"],
        accept_multiple_files=True,
        key="raw_a3_uploads",
    )
st.sidebar.caption(
    "Skema yang diharapkan mengikuti all-passes: "
    "`timestamp_log`, `telemetry_type`, dan `pass_id`."
)

local_csv_path = (
    Path(__file__).resolve().parent
    / "parsed_output"
    / "all_passes_telemetry.csv"
)
csv_contents: bytes | None = None
csv_source_name = None
if uploaded_csv is not None:
    csv_contents = uploaded_csv.getvalue()
    csv_source_name = uploaded_csv.name
elif local_csv_path.is_file():
    csv_contents = local_csv_path.read_bytes()
    csv_source_name = local_csv_path.name

data: pd.DataFrame | None = None
csv_summary = None
if csv_contents is not None:
    try:
        raw_data = read_csv_upload(csv_contents)
        csv_summary = summarize_csv(raw_data)
    except (
        UnicodeDecodeError,
        pd.errors.EmptyDataError,
        pd.errors.ParserError,
        ValueError,
    ) as exc:
        st.error(f"CSV tidak dapat dibaca: {exc}")
    else:
        if csv_summary.missing_required_columns:
            st.error(
                "Kolom wajib tidak ditemukan: "
                + ", ".join(csv_summary.missing_required_columns)
            )
        else:
            data = prepare_dashboard_data(raw_data)
            excluded_future_rows = len(raw_data) - len(data)
            if excluded_future_rows:
                today = pd.Timestamp.now().date().isoformat()
                st.warning(
                    f"{excluded_future_rows:,} baris dengan tanggal setelah "
                    f"{today} dikecualikan dari analisis."
                )
            if csv_summary.invalid_timestamps:
                st.warning(
                    f"{csv_summary.invalid_timestamps:,} baris memiliki timestamp "
                    "tidak valid dan tidak disertakan pada grafik berbasis waktu."
                )

st.sidebar.divider()
selected_page = st.sidebar.segmented_control(
    "Tampilan",
    [
        "Analisis per pass",
        "Laporan harian",
        "Analisis mingguan",
        "Ikhtisar telemetri",
        "Kualitas data",
    ],
    default="Analisis per pass",
    key="dashboard_page",
)

if data is not None and csv_summary is not None and csv_source_name is not None:
    st.caption(
        f"File: {csv_source_name} · {len(data):,} dari {csv_summary.row_count:,} "
        f"baris digunakan · {csv_summary.column_count:,} kolom"
    )
    if selected_page == "Analisis per pass":
        render_pass_analysis(data)
    elif selected_page == "Laporan harian":
        render_daily_report(data)
    elif selected_page == "Analisis mingguan":
        render_weekly_analysis(data)
    elif selected_page == "Ikhtisar telemetri":
        render_telemetry_overview(data)
    elif selected_page == "Kualitas data":
        render_data_quality(data, csv_summary)
elif csv_contents is None:
    st.info(
        "Belum ada CSV all-passes yang tersedia. Pilih “Analisis mingguan” "
        "di sidebar dan unggah CSV telemetry yang memiliki kolom "
        "`timestamp_log`, `telemetry_type`, dan `pass_id` untuk membuat "
        "laporan. CSV lokal tidak ikut ter-deploy ke Streamlit Cloud."
    )
elif csv_summary is not None and csv_summary.missing_required_columns:
    st.info(
        f"Tampilan “{selected_page}” memerlukan CSV all-passes dengan kolom "
        "`timestamp_log`, `telemetry_type`, dan `pass_id`."
    )
else:
    st.info(
        f"Tampilan “{selected_page}” belum dapat dibuat. Unggah CSV "
        "all-passes yang valid melalui sidebar."
    )

if uploaded_raw_files:
    st.divider()
    st.subheader("Pemeriksaan log mentah A3")
    st.caption(
        "Log TXT diringkas berdasarkan timestamp/event; PCDHS hanya diperiksa "
        "ukuran dan hash; XLSX hanya menampilkan metadata sheet. Tidak ada "
        "payload mentah yang didekode."
    )
    for index, uploaded_file in enumerate(uploaded_raw_files):
        extension = Path(uploaded_file.name).suffix.lower()
        contents = uploaded_file.getvalue()
        with st.container(border=True):
            st.markdown(f"**{uploaded_file.name}**")
            st.caption(f"Jenis: {extension} · Ukuran: {len(contents):,} byte")

            if extension == ".txt":
                parsed = parse_text_events(contents)
                events = parsed.events
                first, second, third = st.columns(3)
                first.metric("Baris log", f"{parsed.line_count:,}", border=True)
                second.metric(
                    "Baris event bertimestamp",
                    f"{parsed.timestamped_line_count:,}",
                    border=True,
                )
                third.metric(
                    "Jenis event",
                    f"{events['event_type'].nunique() if not events.empty else 0:,}",
                    border=True,
                )
                if events.empty:
                    st.info("Tidak ditemukan event dengan timestamp yang dikenali.")
                else:
                    counts = (
                        events.groupby("event_type")
                        .size()
                        .rename("Jumlah")
                        .rename_axis("Jenis event")
                        .reset_index()
                    )
                    st.dataframe(
                        counts,
                        hide_index=True,
                        alt="Jumlah event berdasarkan kategori pada log TXT",
                    )
                    timeline = (
                        events.set_index("timestamp")
                        .resample("1min")
                        .size()
                        .rename("Jumlah event")
                        .reset_index()
                    )
                    st.line_chart(
                        timeline,
                        x="timestamp",
                        y="Jumlah event",
                        alt="Jumlah event log per menit",
                    )
                    st.download_button(
                        "Unduh ringkasan event CSV",
                        data=events.loc[:, PUBLIC_EVENT_COLUMNS]
                        .to_csv(index=False)
                        .encode("utf-8"),
                        file_name=f"event_timeline_{index}.csv",
                        mime="text/csv",
                        key=f"download_events_{index}",
                    )
                if st.checkbox(
                    "Tampilkan baris log asli (dapat memuat lokasi, command, atau payload)",
                    key=f"show_raw_{index}",
                ):
                    st.dataframe(
                        events,
                        hide_index=True,
                        alt="Baris asli bertimestamp untuk pemeriksaan pengunggah",
                    )
            elif extension == ".pcdhs":
                binary_summary = summarize_binary(contents)
                st.write(
                    {
                        "Ukuran (byte)": binary_summary["size_bytes"],
                        "SHA-256": binary_summary["sha256"],
                    }
                )
                st.info("File PCDHS biner belum didekode.")
            elif extension == ".xlsx":
                try:
                    sheets = inspect_xlsx(contents)
                except (
                    BadZipFile,
                    OSError,
                    ValueError,
                    openpyxl.utils.exceptions.InvalidFileException,
                ) as exc:
                    st.error(f"Workbook tidak dapat dibaca: {exc}")
                else:
                    st.dataframe(
                        pd.DataFrame(sheets),
                        hide_index=True,
                        alt="Nama sheet, ukuran, dan header workbook Excel",
                    )
                    st.info("Isi sel workbook tidak ditampilkan.")

st.divider()
st.caption(
    "Parser mengambil field yang berlabel eksplisit pada log PCU/ACS/VAS-STS/LTT. "
    "Interpretasi turunan orbit/attitude, diagnosis kesehatan, dan anomali "
    "berbasis batas tetap memerlukan ICD, referensi koordinat, serta batas "
    "parameter yang disetujui."
)
