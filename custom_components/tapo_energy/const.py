"""Konstanten für die Tapo-Energy-Integration."""

from datetime import timedelta

DOMAIN = "tapo_energy"
MANUFACTURER = "TP-Link"

CONF_HOST = "host"
CONF_USERNAME = "username"
CONF_PASSWORD = "password"
CONF_SCAN_INTERVAL = "scan_interval"

DEFAULT_SCAN_INTERVAL = timedelta(seconds=30)

# Kein multipleRequest: jede Abfrage einzeln senden.
# Umgeht das 403-Problem der P110/P115-Firmware mit gebündelten Requests.
DEFAULT_BATCH_SIZE = 1

PLATFORMS: list[str] = ["sensor", "switch"]
