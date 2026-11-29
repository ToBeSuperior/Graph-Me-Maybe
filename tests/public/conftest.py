"""Every public test runs against a home of its own: a command started where there is no `.env`
reads the installed app's settings, and an app installed on the machine running the tests made
them read its provider and keys."""
from __future__ import annotations

from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def _a_home_of_its_own(tmp_path_factory: pytest.TempPathFactory,
                       monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path_factory.mktemp("graphme-home")
    monkeypatch.setenv("GRAPHME_HOME", str(home))
    return home


@pytest.fixture
def symlink():  # type: ignore[no-untyped-def]
    """`link.symlink_to(target)`, skipped where Windows refuses a link to an account without the
    right (Developer Mode off, not elevated)."""
    def make(link: Path, target: Path, *, directory: bool = False) -> None:
        try:
            link.symlink_to(target, target_is_directory=directory)
        except OSError as error:
            if getattr(error, "winerror", None) == 1314:
                pytest.skip("this Windows account may not create symbolic links")
            raise
    return make
