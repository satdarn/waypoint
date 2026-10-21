from app import db as dbmod


def test_health_ok(client):
    resp = client.get("/api/v1/health")
    assert resp.status_code == 200
    assert resp.get_json() == {"status": "ok", "schema_version": 1}


def test_health_reports_unmigrated_database(make_app):
    client = make_app(migrate=False).test_client()
    resp = client.get("/api/v1/health")
    assert resp.status_code == 503
    assert resp.get_json()["error"]["code"] == "database_not_migrated"


def test_unknown_route_returns_json_error(client):
    resp = client.get("/api/v1/nope")
    assert resp.status_code == 404
    assert resp.get_json() == {"error": {"code": "not_found", "message": resp.get_json()["error"]["message"]}}


def test_wrong_method_returns_json_error(client):
    resp = client.post("/api/v1/health")
    assert resp.status_code == 405
    assert resp.get_json()["error"]["code"] == "method_not_allowed"


def test_locked_database_returns_503_with_retry_after(make_app):
    app = make_app(BUSY_TIMEOUT_MS=50)
    blocker = dbmod.connect(app.config["DATABASE"], app.config["TZ"])
    blocker.execute("BEGIN IMMEDIATE")  # hold the write lock
    try:
        # Any write endpoint would do; health is read-only, so exercise the handler directly.
        @app.get("/boom-locked")
        def boom():
            conn = dbmod.get_db()
            with dbmod.transaction(conn):
                pass
            return "unreachable"

        resp = app.test_client().get("/boom-locked")
    finally:
        blocker.execute("ROLLBACK")
        blocker.close()
    assert resp.status_code == 503
    assert resp.get_json()["error"]["code"] == "database_busy"
    assert resp.headers["Retry-After"] == "1"


def test_unexpected_errors_return_json_500_without_leaking_details(make_app):
    app = make_app()

    @app.get("/boom")
    def boom():
        raise RuntimeError("secret internal detail")

    resp = app.test_client().get("/boom")
    assert resp.status_code == 500
    body = resp.get_json()
    assert body["error"]["code"] == "internal_error"
    assert "secret" not in body["error"]["message"]
