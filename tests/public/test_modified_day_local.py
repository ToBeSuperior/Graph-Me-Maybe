"""The day a file was changed is said in the same clock as the days a question names: the
computer's own. Said in UTC, a file saved on the morning of 1 December in Seoul read as
30 November, a day off the period the question asked for."""
from __future__ import annotations

import time
from datetime import datetime

import pytest

from graphme.adapters.storage.graph_rag import _day


@pytest.mark.skipif(not hasattr(time, "tzset"),
                    reason="the clock's zone is set by TZ on POSIX only")
def test_a_change_is_dated_by_the_local_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TZ", "Asia/Seoul")
    time.tzset()
    try:
        # 23:30 UTC on 30 November
        saved = datetime.fromisoformat("2026-12-01T08:30:00+09:00").timestamp()
        assert _day(saved) == "2026-12-01"
    finally:
        monkeypatch.undo()
        time.tzset()
