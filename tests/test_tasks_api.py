import pytest

URL = "/api/v1/tasks"


def mk(client, **body):
    body.setdefault("title", "task")
    resp = client.post(URL, json=body)
    assert resp.status_code == 201, resp.get_json()
    return resp.get_json()


def mk_category(client, name="CSE 120", type_="class"):
    resp = client.post("/api/v1/categories", json={"name": name, "type": type_})
    assert resp.status_code == 201
    return resp.get_json()["id"]


def ids(client, query=""):
    resp = client.get(f"{URL}{query}")
    assert resp.status_code == 200, resp.get_json()
    return [t["id"] for t in resp.get_json()["items"]]


# --- create ------------------------------------------------------------------

def test_create_minimal_applies_defaults(client):
    assert mk(client, title="Finish lab report") == {
        "id": 1, "title": "Finish lab report", "description": "", "category_id": None,
        "priority": "normal", "status": "open", "due_at": None, "due_date": None,
        "estimated_minutes": None, "created_at": "2026-10-21T19:00:00Z",
        "updated_at": "2026-10-21T19:00:00Z", "completed_at": None,
    }


def test_create_with_all_fields(client):
    category = mk_category(client)
    task = mk(client, title="  Lab 3  ", description="graphs", category_id=category,
              priority="high", due_at="2026-10-24T17:00", estimated_minutes=90)
    assert task["title"] == "Lab 3"
    assert task["description"] == "graphs"
    assert task["category_id"] == category
    assert task["priority"] == "high"
    assert task["due_at"] == "2026-10-25T00:00:00Z"
    assert task["estimated_minutes"] == 90


@pytest.mark.parametrize("given,stored", [
    ("2026-10-24T17:00", "2026-10-25T00:00:00Z"),            # naive: local PDT
    ("2026-10-24 17:00", "2026-10-25T00:00:00Z"),            # space separator
    ("2026-10-24T10:00:00-07:00", "2026-10-24T17:00:00Z"),   # explicit offset
    ("2026-10-24T17:00:00Z", "2026-10-24T17:00:00Z"),        # already UTC
    ("2026-11-02T17:00", "2026-11-03T01:00:00Z"),            # naive after DST ends: PST
])
def test_due_at_is_stored_as_utc(client, given, stored):
    assert mk(client, due_at=given)["due_at"] == stored


def test_naive_due_at_uses_configured_timezone(make_app):
    client = make_app(TIMEZONE="Asia/Tokyo").test_client()  # UTC+9, no DST
    assert mk(client, due_at="2026-10-24T09:00")["due_at"] == "2026-10-24T00:00:00Z"


def test_date_only_deadline_stays_a_calendar_date(client, conn):
    task = mk(client, due_date="2026-10-24")
    assert task["due_date"] == "2026-10-24"
    assert task["due_at"] is None
    row = conn.execute("SELECT due_at, due_date FROM tasks").fetchone()
    assert (row["due_at"], row["due_date"]) == (None, "2026-10-24")


def test_due_at_and_due_date_are_mutually_exclusive(client):
    resp = client.post(URL, json={"title": "t", "due_at": "2026-10-24T17:00", "due_date": "2026-10-24"})
    assert resp.status_code == 400
    assert "not both" in resp.get_json()["error"]["message"]
    # Explicit null alongside a value is fine
    assert mk(client, due_at=None, due_date="2026-10-24")["due_date"] == "2026-10-24"


def test_create_with_completed_status_records_completed_at(client):
    task = mk(client, status="completed")
    assert task["completed_at"] == "2026-10-21T19:00:00Z"
    assert mk(client, status="cancelled")["completed_at"] is None


@pytest.mark.parametrize("body", [
    {},
    {"title": ""}, {"title": "   "}, {"title": 5}, {"title": None}, {"title": "x" * 201},
    {"description": 5}, {"description": "x" * 5001},
    {"priority": "critical"}, {"priority": None}, {"priority": 1},
    {"status": "done"}, {"status": None},
    {"category_id": 99}, {"category_id": "1"}, {"category_id": True}, {"category_id": 1.5},
    {"estimated_minutes": 0}, {"estimated_minutes": -5}, {"estimated_minutes": 1.5},
    {"estimated_minutes": True}, {"estimated_minutes": "10"}, {"estimated_minutes": 1_000_001},
    {"due_date": "2026-10-24T10:00"}, {"due_date": "10/24/2026"}, {"due_date": "20261024"},
    {"due_date": "2026-02-30"}, {"due_date": 5},
    {"due_at": "2026-10-24"}, {"due_at": "tomorrow"}, {"due_at": 12345}, {"due_at": "2026-13-01T10:00"},
    {"surprise": 1},
    {"id": 5}, {"completed_at": "2026-10-24T00:00:00Z"}, {"created_at": "x"}, {"updated_at": "x"},
])
def test_create_validation_errors(client, body):
    if "title" not in body and body:
        body = {"title": "t", **body}
    resp = client.post(URL, json=body)
    assert resp.status_code == 400
    assert resp.get_json()["error"]["code"] == "validation_error"
    assert client.get(URL).get_json()["total"] == 0


@pytest.mark.parametrize("raw", ["not json", "[]", "null", '"s"'])
def test_create_requires_json_object(client, raw):
    resp = client.post(URL, data=raw, content_type="application/json")
    assert resp.status_code == 400
    assert resp.get_json()["error"]["code"] == "invalid_json"


def test_hostile_strings_are_stored_verbatim_and_harmless(client):
    title = "Robert'); DROP TABLE tasks;--"
    mk(client, title=title)
    assert client.get(f"{URL}/1").get_json()["title"] == title
    assert client.get(URL).get_json()["total"] == 1


# --- read / update / delete --------------------------------------------------

def test_get_and_404(client):
    mk(client, title="a")
    assert client.get(f"{URL}/1").get_json()["title"] == "a"
    resp = client.get(f"{URL}/99")
    assert resp.status_code == 404
    assert resp.get_json()["error"]["code"] == "not_found"
    assert client.get(f"{URL}/abc").status_code == 404


def test_patch_updates_only_given_fields_and_bumps_updated_at(client, clock):
    category = mk_category(client)
    mk(client, title="a", priority="low", category_id=category, estimated_minutes=30)
    clock.advance(hours=1)
    body = client.patch(f"{URL}/1", json={"priority": "urgent"}).get_json()
    assert body["priority"] == "urgent"
    assert (body["title"], body["category_id"], body["estimated_minutes"]) == ("a", category, 30)
    assert body["created_at"] == "2026-10-21T19:00:00Z"
    assert body["updated_at"] == "2026-10-21T20:00:00Z"


def test_patch_null_clears_optional_fields(client):
    category = mk_category(client)
    mk(client, category_id=category, due_date="2026-10-24", estimated_minutes=30, description="d")
    body = client.patch(
        f"{URL}/1",
        json={"category_id": None, "due_date": None, "estimated_minutes": None, "description": None},
    ).get_json()
    assert (body["category_id"], body["due_date"], body["estimated_minutes"], body["description"]) == (
        None, None, None, "")


def test_patch_cannot_create_both_deadlines_but_can_swap_them(client):
    mk(client, due_date="2026-10-24")
    resp = client.patch(f"{URL}/1", json={"due_at": "2026-10-24T17:00"})
    assert resp.status_code == 400
    assert client.get(f"{URL}/1").get_json()["due_date"] == "2026-10-24"  # unchanged
    swapped = client.patch(f"{URL}/1", json={"due_date": None, "due_at": "2026-10-24T17:00"}).get_json()
    assert (swapped["due_date"], swapped["due_at"]) == (None, "2026-10-25T00:00:00Z")


def test_patch_validation_and_missing(client):
    mk(client, title="a")
    assert client.patch(f"{URL}/1", json={"category_id": 99}).status_code == 400
    assert client.patch(f"{URL}/1", json={"priority": "x"}).status_code == 400
    assert client.patch(f"{URL}/1", json={"title": ""}).status_code == 400
    assert client.patch(f"{URL}/1", json={"id": 2}).status_code == 400
    assert client.patch(f"{URL}/99", json={"title": "b"}).status_code == 404
    assert client.get(f"{URL}/1").get_json()["title"] == "a"


def test_patch_empty_body_changes_nothing(client, clock):
    mk(client, title="a")
    clock.advance(hours=1)
    body = client.patch(f"{URL}/1", json={}).get_json()
    assert body["updated_at"] == "2026-10-21T19:00:00Z"


def test_patch_status_maintains_completed_at(client, clock):
    mk(client)
    clock.advance(hours=1)
    done = client.patch(f"{URL}/1", json={"status": "completed"}).get_json()
    assert done["completed_at"] == "2026-10-21T20:00:00Z"
    clock.advance(hours=1)
    again = client.patch(f"{URL}/1", json={"status": "completed"}).get_json()
    assert again["completed_at"] == "2026-10-21T20:00:00Z"  # not re-stamped
    assert client.patch(f"{URL}/1", json={"status": "open"}).get_json()["completed_at"] is None
    client.patch(f"{URL}/1", json={"status": "completed"})
    assert client.patch(f"{URL}/1", json={"status": "cancelled"}).get_json()["completed_at"] is None


def test_delete_then_repeat_is_404(client):
    mk(client)
    resp = client.delete(f"{URL}/1")
    assert resp.status_code == 200
    assert resp.get_json() == {"deleted": True, "id": 1}
    assert client.delete(f"{URL}/1").status_code == 404
    assert client.get(f"{URL}/1").status_code == 404


def test_deleting_a_task_frees_its_category_for_deletion(client):
    category = mk_category(client)
    mk(client, category_id=category)
    assert client.delete(f"/api/v1/categories/{category}").status_code == 409
    client.delete(f"{URL}/1")
    assert client.delete(f"/api/v1/categories/{category}").status_code == 200


# --- complete / reopen -------------------------------------------------------

def test_complete_and_reopen(client, clock):
    mk(client)
    clock.advance(hours=2)
    done = client.post(f"{URL}/1/complete")
    assert done.status_code == 200
    body = done.get_json()
    assert (body["status"], body["completed_at"], body["updated_at"]) == (
        "completed", "2026-10-21T21:00:00Z", "2026-10-21T21:00:00Z")
    clock.advance(hours=1)
    reopened = client.post(f"{URL}/1/reopen").get_json()
    assert (reopened["status"], reopened["completed_at"], reopened["updated_at"]) == (
        "open", None, "2026-10-21T22:00:00Z")


def test_complete_and_reopen_are_idempotent(client, clock):
    mk(client)
    clock.advance(hours=1)
    first = client.post(f"{URL}/1/complete").get_json()
    clock.advance(hours=1)
    assert client.post(f"{URL}/1/complete").get_json() == first  # retry changes nothing
    client.post(f"{URL}/1/reopen")
    snapshot = client.get(f"{URL}/1").get_json()
    clock.advance(hours=1)
    assert client.post(f"{URL}/1/reopen").get_json() == snapshot


def test_complete_and_reopen_missing_task(client):
    assert client.post(f"{URL}/99/complete").status_code == 404
    assert client.post(f"{URL}/99/reopen").status_code == 404


def test_reopen_works_from_cancelled(client):
    mk(client, status="cancelled")
    assert client.post(f"{URL}/1/reopen").get_json()["status"] == "open"


# --- list: filters -----------------------------------------------------------

def test_filter_by_category_status_priority(client):
    c1 = mk_category(client, "CSE 120")
    c2 = mk_category(client, "Robotics", "club")
    mk(client, category_id=c1, priority="high")            # 1
    mk(client, category_id=c1, priority="low")             # 2
    mk(client, category_id=c2, priority="normal")          # 3
    mk(client, priority="urgent", status="cancelled")      # 4
    client.post(f"{URL}/2/complete")
    assert ids(client, f"?category_id={c1}") == [1, 2]
    assert ids(client, "?status=open") == [1, 3]
    assert ids(client, "?status=completed") == [2]
    assert ids(client, "?status=cancelled") == [4]
    assert ids(client, "?priority=high") == [1]
    assert ids(client, f"?category_id={c1}&status=open") == [1]
    assert ids(client, "?category_id=999") == []
    assert client.get(f"{URL}?category_id=999").get_json()["total"] == 0


def test_due_filters_are_inclusive_and_use_local_calendar_dates(client):
    mk(client, title="A", due_date="2026-10-24")              # 1: local Oct 24
    mk(client, title="B", due_at="2026-10-25T06:30:00Z")      # 2: 23:30 PDT Oct 24
    mk(client, title="C", due_at="2026-10-25T07:30:00Z")      # 3: 00:30 PDT Oct 25
    mk(client, title="D")                                     # 4: no deadline
    assert sorted(ids(client, "?due_before=2026-10-24")) == [1, 2]
    assert sorted(ids(client, "?due_after=2026-10-25")) == [3]
    assert sorted(ids(client, "?due_after=2026-10-24")) == [1, 2, 3]
    assert sorted(ids(client, "?due_after=2026-10-24&due_before=2026-10-24")) == [1, 2]
    assert ids(client, "?due_before=2026-01-01") == []
    assert client.get(f"{URL}?due_after=2026-10-24").get_json()["total"] == 3  # D never matches


# --- list: sorting and pagination -------------------------------------------

def test_default_sort_orders_by_effective_deadline_with_undated_last(client):
    mk(client, title="date-only", due_date="2026-10-24")        # 1: ends 2026-10-25T07:00Z
    mk(client, title="evening", due_at="2026-10-24T20:00")      # 2: 2026-10-25T03:00Z
    mk(client, title="earlier", due_at="2026-10-23T08:00")      # 3
    mk(client, title="undated")                                 # 4
    assert ids(client) == [3, 2, 1, 4]
    assert ids(client, "?sort=due") == [3, 2, 1, 4]
    assert ids(client, "?sort=-due") == [1, 2, 3, 4]  # undated stays last


def test_equal_deadlines_tie_break_by_id(client):
    for _ in range(3):
        mk(client, due_at="2026-10-24T17:00")
    assert ids(client, "?sort=due") == [1, 2, 3]
    assert ids(client, "?sort=-due") == [1, 2, 3]


def test_priority_sorts_break_ties_by_deadline_then_id(client):
    mk(client, priority="low", due_date="2026-10-25")       # 1
    mk(client, priority="urgent")                            # 2
    mk(client, priority="urgent", due_date="2026-10-23")     # 3
    mk(client, priority="high")                              # 4
    mk(client, priority="normal")                            # 5
    assert ids(client, "?sort=-priority") == [3, 2, 4, 5, 1]
    assert ids(client, "?sort=priority") == [1, 5, 4, 3, 2]


def test_created_sorts(client, clock):
    for _ in range(3):
        mk(client)
        clock.advance(minutes=5)
    assert ids(client, "?sort=created") == [1, 2, 3]
    assert ids(client, "?sort=-created") == [3, 2, 1]


def test_pagination(client):
    for _ in range(5):
        mk(client)
    page = client.get(f"{URL}?limit=2&offset=2").get_json()
    assert [t["id"] for t in page["items"]] == [3, 4]
    assert (page["total"], page["limit"], page["offset"]) == (5, 2, 2)
    assert client.get(f"{URL}?offset=10").get_json()["items"] == []
    default = client.get(URL).get_json()
    assert (default["limit"], default["offset"]) == (50, 0)


@pytest.mark.parametrize("query", [
    "limit=0", "limit=201", "limit=abc", "limit=-1", "limit=1_0", "limit=", "limit=1.5",
    "offset=-1", "offset=x",
    "sort=bogus", "sort=id;DROP TABLE tasks", "sort=due,priority",
    "status=bogus", "status=open' OR '1'='1", "priority=bogus",
    "category_id=abc", "category_id=1_0", "category_id=-1",
    "due_before=2026-13-01", "due_after=nope", "due_before=2026-10-24T10:00", "due_after=20261024",
    "unknown=1",
    "status=open&status=completed",
])
def test_invalid_list_parameters_are_rejected(client, query):
    mk(client)
    resp = client.get(f"{URL}?{query}")
    assert resp.status_code == 400, query
    assert resp.get_json()["error"]["code"] == "validation_error"
    assert client.get(URL).get_json()["total"] == 1  # table untouched


# --- integrity ---------------------------------------------------------------

def test_completed_at_invariant_holds_after_every_transition(client, conn):
    mk(client)
    for action in (
        lambda: client.post(f"{URL}/1/complete"),
        lambda: client.patch(f"{URL}/1", json={"status": "cancelled"}),
        lambda: client.patch(f"{URL}/1", json={"status": "completed"}),
        lambda: client.post(f"{URL}/1/reopen"),
    ):
        assert action().status_code == 200
        row = conn.execute("SELECT status, completed_at FROM tasks").fetchone()
        assert (row["status"] == "completed") == (row["completed_at"] is not None)
