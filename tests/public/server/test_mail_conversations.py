"""Mail in the document list: each message says the conversation it belongs to (`thread`, the
first message of it) and an attachment the mail that carried it (`attached_to`), so the page
shows a conversation together and an attachment under its mail. The map draws a reply as a
line to the message it answers. A fake space; invented messages."""
from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient

from graphme.server.state import Demo
from tests.public.server.conftest import FakeSpace


def _doc(doc: str, label: str, **more: Any) -> dict[str, Any]:
    return {"id": doc, "label": label, "title": None, "mentions": 0, "source_path": None,
            "content_hash": None, "modified_at": None, "replies_to": None,
            "attached_to": None, **more}


def test_a_conversation_and_its_attachments_are_said_on_each_row(
    demo: Demo, space: FakeSpace, client: TestClient
) -> None:
    space.documents = [
        _doc("m1", "Invented quote.eml"),
        _doc("m2", "Re Invented quote.eml", replies_to="m1"),
        _doc("m3", "Re Re Invented quote.eml", replies_to="m2"),
        _doc("x1", "quote.xlsx", attached_to="m1"),
        _doc("p1", "plan.docx"),
    ]

    items = {i["document_id"]: i for i in client.get("/v1/documents").json()["items"]}

    assert [items[d]["thread"] for d in ("m1", "m2", "m3")] == ["m1", "m1", "m1"]
    assert items["x1"]["attached_to"] == "m1" and items["x1"]["thread"] is None
    assert items["p1"]["thread"] is None and items["p1"]["attached_to"] is None


def test_a_reply_loop_does_not_hang_the_list(
    demo: Demo, space: FakeSpace, client: TestClient
) -> None:
    space.documents = [_doc("m1", "a.eml", replies_to="m2"), _doc("m2", "b.eml", replies_to="m1")]

    items = client.get("/v1/documents").json()["items"]

    assert {i["thread"] for i in items} <= {"m1", "m2"}


def test_the_map_draws_a_reply_as_a_line(demo: Demo, space: FakeSpace,
                                         client: TestClient) -> None:
    space.documents = [_doc("m1", "a.eml"), _doc("m2", "b.eml", replies_to="m1")]

    drawn = client.get("/v1/graph/map").json()

    assert {"from": "m2", "to": "m1", "count": 1, "matched_by": ["reply"]} in drawn["links"]
