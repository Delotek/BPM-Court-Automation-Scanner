from __future__ import annotations

from typing import Any, Callable

from PySide6.QtWidgets import QWidget

from bpm_court_autoscan.gui.collect_tab import CollectTab
from bpm_court_autoscan.gui.courts.oh_2nd.collect_panel import Oh2ndCollectPanel


def create_court_panel(
    court_id: str,
    config: Any,
    on_status: Callable[[str], None],
    on_state_changed: Callable | None = None,
    parent: QWidget | None = None,
) -> QWidget:
    if court_id == "ny_ad2":
        panel = CollectTab(
            config,
            on_status=on_status,
            on_state_changed=on_state_changed,
            parent=parent,
        )
        return panel
    if court_id == "oh_2nd":
        return Oh2ndCollectPanel(
            config,
            on_status,
            on_state_changed=on_state_changed,
            parent=parent,
        )
    raise ValueError(f"Unknown court id: {court_id}")