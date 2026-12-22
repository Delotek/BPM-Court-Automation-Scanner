"""Registry for court adapters that maps court identifiers to adapter instances and configuration.

This module provides:
- A CourtAdapterRegistry class to manage court adapter registration and lookup
- Configuration loading from ny_ad2.yaml
- Safe initialization without modifying existing collect.py/worker.py behavior
- KY/OH remain disabled until actual adapters exist
"""

from __future__ import annotations

import yaml
from pathlib import Path
from typing import Any, Dict, Optional, List, Tuple
from bpm_court_autoscan.ny_ad2 import CourtAdapter, NYAD2Adapter, HumanVerificationRequired


class CourtAdapterConfig:
    """Configuration data for a court adapter."""

    def __init__(
        self,
        court_id: str,
        court_name: str,
        urls: Dict[str, str],
        selectors: Dict[str, Any],
        timeouts_ms: Dict[str, int],
        browser_channel: str,
        headless: bool = False,
    ) -> None:
        self.court_id = court_id
        self.court_name = court_name
        self.urls = urls
        self.selectors = selectors
        self.timeouts_ms = timeouts_ms
        self.browser_channel = browser_channel
        self.headless = headless

    def to_dict(self) -> dict[str, Any]:
        """Return this config as a plain dict for :class:`NYAD2Adapter`.

        NYAD2Adapter expects ``config.get("browser", {...})``, so ``browser_channel``
        is nested under a ``browser`` key rather than kept flat.
        """
        return {
            "court_id": self.court_id,
            "court_name": self.court_name,
            "urls": self.urls,
            "selectors": self.selectors,
            "timeouts_ms": self.timeouts_ms,
            "browser": {"channel": self.browser_channel},
            "headless": self.headless,
        }


class CourtAdapterRegistry:
    """Singleton registry for managing court adapter registration and lookup."""

    def __init__(self) -> None:
        self._adapters: Dict[str, Optional[CourtAdapter]] = {}
        self._configs: Dict[str, CourtAdapterConfig] = {}
        self._initialized = False

    def initialize(self) -> None:
        """Initialize registry by loading configuration from ny_ad2.yaml."""
        if self._initialized:
            return

        # Config is at project root / config, not inside package
        config_path = Path(__file__).parent.parent / "config" / "ny_ad2.yaml"
        if not config_path.exists():
            raise FileNotFoundError(f"Court configuration not found at {config_path}")

        with config_path.open("r", encoding="utf-8") as handle:
            raw_config = yaml.safe_load(handle) or {}

        # Load NY AD2 configuration
        court_cfg = raw_config.get("court", {})
        if not court_cfg or court_cfg.get("id") != "NY_AD2":
            raise ValueError("NY AD2 configuration not found in ny_ad2.yaml")

        self._configs["NY_AD2"] = CourtAdapterConfig(
            court_id=court_cfg["id"],
            court_name=court_cfg["name"],
            urls={
                "case_search": raw_config["urls"]["case_search"],
                "handdowns": raw_config["urls"]["handdowns"],
            },
            selectors={
                "handdowns": raw_config["selectors"]["handdowns"],
                "nyscef": raw_config["selectors"]["nyscef"],
            },
            timeouts_ms=raw_config["timeouts_ms"],
            browser_channel=raw_config["browser"]["channel"],
            headless=raw_config["browser"].get("headless", False),
        )

        # Initialize NY AD2 adapter instance (will be used via context)
        self._adapters["NY_AD2"] = None  # Will be created on-demand in context

        self._initialized = True

    def get_adapter(self, court_id: str) -> Optional[CourtAdapter]:
        """Get adapter instance for a court ID."""
        return self._adapters.get(court_id)

    def get_config(self, court_id: str) -> Optional[CourtAdapterConfig]:
        """Get configuration for a court ID."""
        return self._configs.get(court_id)

    def is_configured(self, court_id: str) -> bool:
        """Check if a court is configured."""
        return court_id in self._adapters and self._adapters[court_id] is not None

    def enable_court(self, court_id: str) -> None:
        """Enable an already configured court adapter."""
        if court_id not in self._configs:
            raise KeyError(f"Court {court_id} not configured")

        if self._adapters[court_id] is None:
            self._adapters[court_id] = NYAD2Adapter(
                config=self._configs[court_id].to_dict(),
                headless=self._configs[court_id].headless,
                on_human_verification=None,
            )

    def disable_court(self, court_id: str) -> None:
        """Disable a court adapter (set to None)."""
        if court_id in self._adapters:
            self._adapters[court_id] = None

    def list_configured_courts(self) -> List[str]:
        """List all configured court IDs."""
        return [cid for cid, adapter in self._adapters.items() if adapter is not None]


# Global registry instance
registry = CourtAdapterRegistry()