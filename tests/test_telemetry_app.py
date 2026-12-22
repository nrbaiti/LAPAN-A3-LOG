from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest


def test_weekly_page_is_available_when_cloud_has_no_local_csv() -> None:
    app_path = Path(__file__).resolve().parents[1] / "app.py"
    original_is_file = Path.is_file

    def is_file_without_local_telemetry(path: Path) -> bool:
        if path.name == "all_passes_telemetry.csv" and path.parent.name == "parsed_output":
            return False
        return original_is_file(path)

    with patch.object(Path, "is_file", is_file_without_local_telemetry):
        app = AppTest.from_file(str(app_path)).run()

    assert not app.exception
    page_selector = app.get("segmented_control")[0]
    assert "Analisis mingguan" in page_selector.options

    page_selector.set_value("Analisis mingguan").run()

    assert not app.exception
    assert any("CSV lokal tidak ikut ter-deploy" in item.value for item in app.info)
