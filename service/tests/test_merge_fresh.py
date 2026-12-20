"""A pending merge checked again against its sources (R-UI-6, T-MRG-2, 4, 7)."""

from pathlib import Path

from svn_support import Served, deposit_merge, on_branch, payload_of, put

from angel_service.merge.diffs import unpack
from angel_service.state import Status
from angel_service.storage.runs import read_diffs
from angel_service.web.display import Visible
from angel_service.web.merge_view import merge_view


def _pending(api, served: Served) -> str:
    revision = on_branch(served, lambda copy: put(copy, "a.txt", "un\ndeux\n"))
    response = deposit_merge(api, revision)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _refreshed(api, request_id: str):
    request = api.db(api.side.store.get, request_id)
    api.client.portal.call(api.side.runs.refresh, request)
    return api.db(api.side.store.get, request_id)


def test_r_ui_6_merge_unchanged_stays_pending(merge_api, served: Served) -> None:
    request_id = _pending(merge_api, served)
    assert _refreshed(merge_api, request_id).status == Status.PENDING


def test_t_mrg_2_branch_changed(merge_api, served: Served) -> None:
    request_id = _pending(merge_api, served)
    on_branch(served, lambda copy: put(copy, "b.txt", "plus\n"))
    request = _refreshed(merge_api, request_id)
    assert request.status == Status.STALE
    assert request.error.code == "source_changed"
    assert request.error.details["refusal"] == "branch_moved"


def test_t_mrg_2_trunk_changed(merge_api, served: Served) -> None:
    request_id = _pending(merge_api, served)
    served.change("trunk", lambda copy: put(copy, "c.txt", "trunk\n"))
    request = _refreshed(merge_api, request_id)
    assert request.status == Status.STALE
    assert request.error.details == {"fields": ["merges"]}


def test_t_mrg_4_binary_replaced(merge_api, served: Served) -> None:
    """R-MRG-10: two binaries, the same diff, two digests."""
    first = on_branch(served, lambda copy: put(copy, "bin.dat", b"\x00\x02"))
    signed = deposit_merge(merge_api, first).json()["id"]
    second = on_branch(served, lambda copy: put(copy, "bin.dat", b"\x00\x03"))
    request = _refreshed(merge_api, signed)
    assert request.status == Status.STALE
    assert request.error.details["refusal"] == "branch_moved"
    again = deposit_merge(merge_api, second).json()["id"]
    before = _binary(merge_api, signed)
    after = _binary(merge_api, again)
    # R-MRG-10: svn shows both binaries alike; only their digests differ.
    assert before[0] == after[0]
    assert before[1] != after[1]


def _binary(api, request_id: str) -> tuple[bytes, str]:
    """What the diff shows of bin.dat, and its digest in the payload."""
    payload = payload_of(api, request_id)
    stored = api.db(read_diffs, api.side.worker.connection, request_id)
    (shown,) = unpack(stored, payload)
    part = shown.diff.split(b"Index: bin.dat\n", 1)[1].split(b"Index: ", 1)[0]
    (item,) = [f for f in payload["merges"][0]["files"] if f["path"] == "bin.dat"]
    return part, item["sha256"]


def test_t_mrg_7_flagged_on_the_page(merge_api, served: Served) -> None:
    def edit(copy: Path) -> None:
        (copy / "lien").symlink_to("a.txt")
        served.svn("propset", "-q", "svn:executable", "*", "a.txt", cwd=copy)
        served.svn(
            "propset", "-q", "svn:externals", "x https://example.org/x", ".", cwd=copy
        )

    revision = on_branch(served, edit)
    request_id = deposit_merge(merge_api, revision).json()["id"]
    stored = merge_api.db(read_diffs, merge_api.side.worker.connection, request_id)
    view = merge_view(payload_of(merge_api, request_id), stored, Visible())
    assert view.diff_error == ""
    assert view.attention == [
        "Propriété svn:externals : .",
        "Propriété svn:executable : a.txt",
        "Propriété svn:special : lien",
    ]
    assert any(block.folded for block in view.merges[0].blocks)
