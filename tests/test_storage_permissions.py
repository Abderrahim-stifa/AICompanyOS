"""Regression tests for private permissions on local application data files."""
import logging
import os
import stat

import pytest

from core.database import Database
from core.settings import Settings, save_settings


pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX file modes are unavailable")


def _mode(path):
    return stat.S_IMODE(path.stat().st_mode)


def test_sqlite_database_is_created_and_restricted_to_owner(tmp_path):
    path = tmp_path / "company.db"
    path.write_bytes(b"")
    path.chmod(0o644)

    db = Database(str(path))
    assert _mode(path) == 0o600
    db.init()
    assert _mode(path) == 0o600

    fresh_path = tmp_path / "fresh.db"
    Database(str(fresh_path)).init()
    assert _mode(fresh_path) == 0o600


def test_database_rejects_directory_as_database_path(tmp_path):
    directory = tmp_path / "not-a-database"
    directory.mkdir()
    original_mode = _mode(directory)
    with pytest.raises(IsADirectoryError):
        Database(str(directory))
    assert _mode(directory) == original_mode


def test_settings_file_is_created_with_private_permissions(tmp_path, monkeypatch):
    import core.settings as settings_module

    target = tmp_path / "settings.json"
    monkeypatch.setattr(settings_module, "SETTINGS_FILE", target)
    save_settings(Settings(api_key="local-test-key"))

    assert _mode(target) == 0o600
    assert "local-test-key" in target.read_text(encoding="utf-8")


def test_rotating_logs_and_directory_are_private(tmp_path, monkeypatch):
    import core.logs as logs_module

    logger = logging.getLogger("aicos")
    previous_handlers = list(logger.handlers)
    previous_configured = logs_module._configured
    for handler in previous_handlers:
        logger.removeHandler(handler)

    log_dir = tmp_path / "private-logs"
    try:
        logs_module._configured = False
        logs_module.setup_logging(str(log_dir))
        logs_module.get_logger("permissions-test").info("sensitive test record")

        log_file = log_dir / "aicompanyos.log"
        assert _mode(log_dir) == 0o700
        assert _mode(log_file) == 0o600

        file_handler = next(
            handler for handler in logger.handlers
            if isinstance(handler, logs_module.PrivateRotatingFileHandler)
        )
        file_handler.doRollover()
        assert _mode(log_file) == 0o600
        assert _mode(log_dir / "aicompanyos.log.1") == 0o600
    finally:
        for handler in list(logger.handlers):
            logger.removeHandler(handler)
            handler.close()
        for handler in previous_handlers:
            logger.addHandler(handler)
        logs_module._configured = previous_configured
