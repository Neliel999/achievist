"""
Pure-function tests for app/backup.py — filename validation and retention
selection. Both are exercised without touching the filesystem or Postgres.
"""

import asyncio

import pytest

from app import backup


class TestResolveBackupPath:
    def test_accepts_valid_filename(self):
        path = backup.resolve_backup_path("pantheon-20260802-120000.dump")
        assert path == backup.BACKUP_DIR / "pantheon-20260802-120000.dump"

    @pytest.mark.parametrize("name", [
        "../../etc/passwd",
        "pantheon-20260802-120000.dump/../../etc/passwd",
        "pantheon-2026080-120000.dump",
        "pantheon-20260802-1200000.dump",
        "pantheon-20260802-120000.tar",
        "not-a-backup.dump",
        "",
        "pantheon-20260802-120000.dump.exe",
    ])
    def test_rejects_invalid_filename(self, name):
        with pytest.raises(ValueError):
            backup.resolve_backup_path(name)


class TestSelectBackupsToRemove:
    def test_keeps_most_recent_n(self):
        names_with_mtime = [
            ("a", 1.0),
            ("b", 3.0),
            ("c", 2.0),
        ]
        assert backup.select_backups_to_remove(names_with_mtime, keep=2) == ["a"]

    def test_keeps_all_when_under_limit(self):
        names_with_mtime = [("a", 1.0), ("b", 2.0)]
        assert backup.select_backups_to_remove(names_with_mtime, keep=5) == []

    def test_empty_list(self):
        assert backup.select_backups_to_remove([], keep=14) == []

    def test_keep_zero_removes_everything(self):
        names_with_mtime = [("a", 1.0), ("b", 2.0)]
        assert set(backup.select_backups_to_remove(names_with_mtime, keep=0)) == {"a", "b"}


class TestCreateBackupPermissions:
    """A pg_dump backup contains every stored credential, so it must land at
    0600 on the host volume. The subprocess is faked; only the file handling
    is under test."""

    async def test_new_backup_is_0600(self, tmp_path, monkeypatch):
        import os
        import stat

        monkeypatch.setattr(backup, "BACKUP_DIR", tmp_path)

        class _FakeProc:
            returncode = 0

            async def communicate(self):
                return b"", b""

        async def fake_exec(*args, **kwargs):
            # pg_dump -f <dest>: write the target file like the real one would
            dest = args[args.index("-f") + 1]
            with open(dest, "wb") as f:
                f.write(b"PGDMP-stub")
            return _FakeProc()

        monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)

        dest = await backup.create_backup()

        assert stat.S_IMODE(os.stat(dest).st_mode) == 0o600
        assert dest.read_bytes() == b"PGDMP-stub"
