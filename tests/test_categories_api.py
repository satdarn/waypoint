import pytest


def create(client, **body):
    return client.post("/api/v1/categories", json=body)


def test_create_returns_201_with_defaults(client, clock):
    resp = create(client, name="CSE 120")
    assert resp.status_code == 201
    assert resp.get_json() == {
        "id": 1, "name": "CSE 120", "type": "other", "color": None,
        "created_at": "2026-10-21T19:00:00Z",
    }


@pytest.mark.parametrize("type_", ["class", "club", "work", "personal", "other"])
def test_all_documented_types_accepted(client, type_):
    resp = create(client, name=f"cat-{type_}", type=type_, color="#3366CC")
    assert resp.status_code == 201
    assert resp.get_json()["type"] == type_
    assert resp.get_json()["color"] == "#3366cc"  # normalized to lowercase


def test_name_is_trimmed_and_whitespace_collapsed(client):
    assert create(client, name="  CSE    120 \t").get_json()["name"] == "CSE 120"


def test_duplicate_names_conflict_ignoring_case_and_spacing(client):
    assert create(client, name="CSE 120").status_code == 201
    for variant in ("cse 120", "CSE   120", " Cse 120 "):
        resp = create(client, name=variant)
        assert resp.status_code == 409
        assert resp.get_json()["error"]["code"] == "conflict"


@pytest.mark.parametrize("body", [
    {},
    {"name": ""},
    {"name": "   "},
    {"name": 5},
    {"name": None},
    {"name": "x" * 101},
    {"name": "ok", "type": "hobby"},
    {"name": "ok", "type": None},
    {"name": "ok", "color": "red"},
    {"name": "ok", "color": "#12345"},
    {"name": "ok", "color": 123456},
    {"name": "ok", "id": 7},
    {"name": "ok", "created_at": "2020-01-01T00:00:00Z"},
    {"name": "ok", "surprise": True},
])
def test_create_validation_errors(client, body):
    resp = create(client, **body)
    assert resp.status_code == 400
    assert resp.get_json()["error"]["code"] == "validation_error"
    assert client.get("/api/v1/categories").get_json()["total"] == 0


@pytest.mark.parametrize("raw", ["not json", "[1, 2]", '"str"', "null"])
def test_create_requires_json_object(client, raw):
    resp = client.post("/api/v1/categories", data=raw, content_type="application/json")
    assert resp.status_code == 400
    assert resp.get_json()["error"]["code"] == "invalid_json"


def test_list_is_sorted_by_name_ignoring_case_and_filterable(client):
    create(client, name="beta", type="club")
    create(client, name="Alpha", type="class")
    create(client, name="gamma", type="class")
    body = client.get("/api/v1/categories").get_json()
    assert [c["name"] for c in body["items"]] == ["Alpha", "beta", "gamma"]
    assert body["total"] == 3
    classes = client.get("/api/v1/categories?type=class").get_json()
    assert [c["name"] for c in classes["items"]] == ["Alpha", "gamma"]


def test_list_rejects_bad_type_and_unknown_params(client):
    assert client.get("/api/v1/categories?type=hobby").status_code == 400
    assert client.get("/api/v1/categories?sort=name").status_code == 400


def test_get_and_404(client):
    create(client, name="Robotics", type="club")
    assert client.get("/api/v1/categories/1").get_json()["name"] == "Robotics"
    resp = client.get("/api/v1/categories/99")
    assert resp.status_code == 404
    assert resp.get_json()["error"]["code"] == "not_found"
    assert client.get("/api/v1/categories/abc").status_code == 404


def test_patch_updates_only_given_fields(client):
    create(client, name="Robotics", type="club", color="#112233")
    resp = client.patch("/api/v1/categories/1", json={"type": "work"})
    assert resp.status_code == 200
    body = resp.get_json()
    assert (body["name"], body["type"], body["color"]) == ("Robotics", "work", "#112233")


def test_patch_can_clear_color_and_rename(client):
    create(client, name="Robotics", color="#112233")
    body = client.patch("/api/v1/categories/1", json={"color": None, "name": "  Robotics   Club"}).get_json()
    assert body["color"] is None
    assert body["name"] == "Robotics Club"


def test_patch_rename_to_own_name_in_different_case_is_allowed(client):
    create(client, name="Robotics")
    assert client.patch("/api/v1/categories/1", json={"name": "ROBOTICS"}).get_json()["name"] == "ROBOTICS"


def test_patch_name_conflict_and_errors(client):
    create(client, name="One")
    create(client, name="Two")
    assert client.patch("/api/v1/categories/2", json={"name": "one"}).status_code == 409
    assert client.patch("/api/v1/categories/2", json={"type": "bogus"}).status_code == 400
    assert client.patch("/api/v1/categories/2", json={"id": 9}).status_code == 400
    assert client.patch("/api/v1/categories/2", json={"name": ""}).status_code == 400
    assert client.patch("/api/v1/categories/99", json={"name": "x"}).status_code == 404
    assert client.get("/api/v1/categories/2").get_json()["name"] == "Two"  # unchanged by failures


def test_patch_empty_body_is_a_noop(client):
    create(client, name="One")
    resp = client.patch("/api/v1/categories/1", json={})
    assert resp.status_code == 200
    assert resp.get_json()["name"] == "One"


def test_delete_then_repeat_is_404(client):
    create(client, name="One")
    resp = client.delete("/api/v1/categories/1")
    assert resp.status_code == 200
    assert resp.get_json() == {"deleted": True, "id": 1}
    assert client.delete("/api/v1/categories/1").status_code == 404
    assert client.get("/api/v1/categories").get_json()["total"] == 0


def test_delete_blocked_while_tasks_reference_category(client, conn):
    create(client, name="One")
    conn.execute("INSERT INTO tasks (title, category_id, created_at, updated_at) VALUES ('t', 1, 'x', 'x')")
    resp = client.delete("/api/v1/categories/1")
    assert resp.status_code == 409
    assert "1 task" in resp.get_json()["error"]["message"]
    conn.execute("DELETE FROM tasks")
    assert client.delete("/api/v1/categories/1").status_code == 200
