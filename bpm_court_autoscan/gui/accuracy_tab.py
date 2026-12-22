"""Accuracy tab: compare manual results CSV against a month's scan state."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from PySide6.QtWidgets import (
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from bpm_court_autoscan.compare import compare_manual_to_state, load_manual_results_csv
from bpm_court_autoscan.gui.theme import mono_font
from bpm_court_autoscan.store import resolve_log_dir


class AccuracyTab(QWidget):
    """Compare manual verification results CSV against a saved month state JSON."""

    def __init__(self, config: dict[str, Any], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.config = config
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(8)

        form = QFormLayout()

        self.manual_csv_edit = QLineEdit()
        self.manual_csv_edit.setMinimumWidth(110)
        self.manual_csv_edit.setPlaceholderText("Select manual results CSV (docket,manual_result)…")
        self.manual_csv_edit.setFont(mono_font(9))
        csv_row = QHBoxLayout()
        csv_row.addWidget(self.manual_csv_edit)
        csv_btn = QPushButton("Browse…")
        csv_btn.clicked.connect(self._browse_csv)
        csv_row.addWidget(csv_btn)
        form.addRow("Manual Results CSV:", csv_row)

        self.state_json_edit = QLineEdit()
        self.state_json_edit.setMinimumWidth(110)
        self.state_json_edit.setPlaceholderText("Select month state JSON (NY_AD2_YYYY-MM.json)…")
        self.state_json_edit.setFont(mono_font(9))
        st_row = QHBoxLayout()
        st_row.addWidget(self.state_json_edit)
        st_btn = QPushButton("Browse…")
        st_btn.clicked.connect(self._browse_state)
        st_row.addWidget(st_btn)
        form.addRow("Month State JSON:", st_row)

        layout.addLayout(form)

        btn_row = QHBoxLayout()
        compare_btn = QPushButton("Compare")
        compare_btn.setObjectName("PrimaryButton")
        compare_btn.clicked.connect(self.run_comparison)
        btn_row.addWidget(compare_btn)

        self.summary_label = QLabel("Agreement: —")
        self.summary_label.setStyleSheet("font-weight: 700;")
        btn_row.addWidget(self.summary_label)
        btn_row.addStretch()
        layout.addLayout(btn_row)

        self.report_view = QPlainTextEdit()
        self.report_view.setReadOnly(True)
        self.report_view.setFont(mono_font(9))
        layout.addWidget(self.report_view, 1)

    def update_config(self, config: dict[str, Any]) -> None:
        self.config = config

    def _browse_csv(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Select Manual Results CSV", "", "CSV Files (*.csv);;All Files (*.*)"
        )
        if path:
            self.manual_csv_edit.setText(path)

    def _browse_state(self) -> None:
        start_dir = str(resolve_log_dir(self.config) / "state")
        path, _ = QFileDialog.getOpenFileName(
            self, "Select Month State JSON", start_dir, "JSON Files (*.json);;All Files (*.*)"
        )
        if path:
            self.state_json_edit.setText(path)

    def run_comparison(self) -> None:
        csv_path = Path(self.manual_csv_edit.text().strip())
        state_path = Path(self.state_json_edit.text().strip())
        if not csv_path.is_file():
            self.summary_label.setText("Manual CSV file not found.")
            return
        if not state_path.is_file():
            self.summary_label.setText("Month state JSON file not found.")
            return

        try:
            manual_rows = load_manual_results_csv(csv_path)
            with state_path.open("r", encoding="utf-8") as handle:
                state = json.load(handle)
        except Exception as exc:
            self.summary_label.setText(f"Could not load inputs: {exc}")
            return

        report = compare_manual_to_state(manual_rows, state)
        self.summary_label.setText(
            f"Agreement: {report.agreement_pct:.2f}% "
            f"({report.matches}/{report.compared_count} compared)"
        )

        lines = [
            f"Manual rows parsed:   {report.total_manual}",
            f"Compared in state:    {report.compared_count}",
            f"Matches:              {report.matches}",
            f"Agreement:            {report.agreement_pct:.2f}%",
            f"False positives:      {len(report.false_positives)}",
            f"Misses:               {len(report.misses)}",
            f"Missing from state:   {len(report.missing_from_state)}",
            "",
        ]
        if report.false_positives:
            lines.append("False Positives (automated found brief, manual did not):")
            for d, man, auto in report.false_positives:
                lines.append(f"  {d}  manual={man}  auto={auto}")
            lines.append("")
        if report.misses:
            lines.append("Misses (manual had brief, automated missed):")
            for d, man, auto in report.misses:
                lines.append(f"  {d}  manual={man}  auto={auto}")
            lines.append("")
        if report.missing_from_state:
            lines.append("Missing from State:")
            for d, man in report.missing_from_state:
                lines.append(f"  {d}  manual={man}")
            lines.append("")
        if report.invalid_rows:
            lines.append(f"Ignored invalid rows ({len(report.invalid_rows)}):")
            for row in report.invalid_rows[:20]:
                lines.append(f"  {row}")

        self.report_view.setPlainText("\n".join(lines))
