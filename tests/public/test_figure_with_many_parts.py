"""A figure is read whole however many of its page's units it holds: the schema the model is
given cannot say how many parts are too many, so a limit only the reader knows turned a busy
chart (axis ticks, legend entries) into a malformed answer, asked again and lost.
Invented page."""
from __future__ import annotations

from graphme.adapters.vision.chat_completions import _ShortIdFigures
from graphme.domain.models import HierarchyFigureGroup


def test_a_figure_with_sixty_parts_keeps_them_all() -> None:
    full = {f"u{i}": f"unit-{i}" for i in range(61)}
    answer = {"figures": [{"figure": "u0", "parts": [f"u{i}" for i in range(1, 61)]}]}

    result = _ShortIdFigures.model_validate(answer).to_figure_result(full)

    assert len(result.figures) == 1
    assert result.figures[0].figure_id == "unit-0"
    assert len(result.figures[0].member_ids) == 60


def test_the_domain_holds_a_figure_of_sixty_parts() -> None:
    group = HierarchyFigureGroup(figure_id="f", member_ids=tuple(f"p{i}" for i in range(60)))
    assert len(group.member_ids) == 60
