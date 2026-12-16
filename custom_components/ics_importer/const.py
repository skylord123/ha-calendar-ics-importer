"""Constants for Calendar ICS Importer."""

from typing import Final

DOMAIN: Final = "ics_importer"

SERVICE_IMPORT_ICS: Final = "import_ics"
SERVICE_UNDO_LAST_IMPORT: Final = "undo_last_import"

ATTR_FILE_ID: Final = "file_id"
ATTR_PATH: Final = "path"
ATTR_ON_EXISTING: Final = "on_existing"
ATTR_DRY_RUN: Final = "dry_run"

CONF_ADMIN_ONLY: Final = "admin_only"
CONF_BACKUPS_TO_KEEP: Final = "backups_to_keep"
CONF_MAX_FILE_SIZE_MB: Final = "max_file_size_mb"

DEFAULT_ADMIN_ONLY: Final = False
DEFAULT_BACKUPS_TO_KEEP: Final = 20
DEFAULT_MAX_FILE_SIZE_MB: Final = 10

SUBENTRY_IMPORT: Final = "import"
CONF_CALENDAR: Final = "calendar"
CONF_FILE: Final = "file"

LOCAL_CALENDAR: Final = "local_calendar"
BACKUP_DIR: Final = ".storage/ics_importer/backups"
HISTORY_STORAGE_KEY: Final = "ics_importer.history"
HISTORY_STORAGE_VERSION: Final = 1
HISTORY_PER_CALENDAR: Final = 20

CARD_FILENAME: Final = "ics-importer-card.js"
CARD_URL_BASE: Final = "/ics_importer"
