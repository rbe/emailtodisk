"""Deprecated. Use email_to_disk.settings.PipelineSettings.resolve() instead.

Kept only as a thin backward-compatible shim for any external code still
calling load_configuration(); it now delegates to the unified settings
resolver (config.json -> env vars -> defaults) instead of duplicating that
logic. Note the returned dict no longer contains "PASSWORD" - passwords are
never read from or written to config.json by this codepath any more, see
email_to_disk.secrets.
"""

from pathlib import Path

from email_to_disk.settings import PipelineSettings


def load_configuration(config_file: str = "config.json") -> dict:
    """Deprecated shim returning the legacy flat dict shape."""
    settings = PipelineSettings.resolve(config_file=Path(config_file))
    return {
        "IMAP_SERVER": settings.imap.server,
        "USERNAME": settings.imap.username,
        "FOLDER": settings.imap.folder,
        "OUTPUT_DIR": str(settings.output_dir),
        "TARGET_LANGUAGE": settings.translation.target_language,
    }
