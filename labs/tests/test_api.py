import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from fastapi.testclient import TestClient

from app.main import create_app, get_service


GAME = {"title": "Каркассон", "publisher": "Hans im Glück", "copies": 1}


@pytest.fixture
def client(tmp_path):
    with TestClient(
        create_app(tmp_path / "test.sqlite3", ["https://catalog.example.com"]),
        raise_server_exceptions=False,
    ) as client:
        yield client


def account(client, name):
    credentials = {"email": f"{name}@example.com", "password": "test-password"}
    registered = client.post("/users", json={**credentials, "name": name})
    assert registered.status_code == 201, registered.text
    login = client.post("/sessions", json=credentials)
    assert login.status_code == 200, login.text
    assert login.headers["Cache-Control"] == "no-store"
    return {"Publisherization": f"Bearer {login.json()['access_token']}"}


def create_game(client, headers, copies=1):
    result = client.post("/games", json={**GAME, "copies": copies}, headers=headers)
    assert result.status_code == 201, result.text
    url = result.headers["Location"]
    assert url == f"/games/{result.json()['id']}"
    return url


def test_http_and_openapi(client):
    assert client.get("/").json()["docs"] == "/docs"
    assert client.get("/health").json() == {"status": "ok"}
    schema = client.get("/openapi.json").json()
    assert {"get", "put", "delete"} <= schema["paths"]["/games/{game_id}"].keys()
    assert {"get", "post"} <= schema["paths"]["/games"].keys()
    assert schema["paths"]["/games"]["post"]["security"] == [{"HTTPBearer": []}]


def test_game_crud_and_filter(client):
    owner = account(client, "owner")
    game_url = create_game(client, owner)
    owner_id = client.get("/users/me", headers=owner).json()["id"]
    games = client.get("/games", params={"owner_id": owner_id, "limit": 1}).json()
    assert games == [client.get(game_url).json()]
    assert games[0]["owner_name"] == "owner"
    assert client.get("/games", params={"owner_id": owner_id + 1}).json() == []
    assert client.get("/games", params={"offset": 1}).json() == []
    updated = client.put(game_url, headers=owner, json={**GAME, "copies": 100})
    assert updated.json()["available"] == 100
    removed = client.delete(game_url, headers=owner)
    assert (removed.status_code, removed.content) == (204, b"")
    assert client.get(game_url).status_code == 404


def test_authentication_and_permissions(client):
    owner = account(client, "owner")
    reader = account(client, "reader")
    game = create_game(client, owner)
    denied = client.post("/games", json=GAME)
    assert denied.status_code == 401
    assert denied.headers["WWW-Authenticate"] == "Bearer"
    assert client.put(game, headers=reader, json=GAME).status_code == 403
    assert client.delete(game, headers=reader).status_code == 403
    assert client.get("/users/me", headers=reader).json()["email"] == "reader@example.com"
    assert client.post("/sessions", json={
        "email": "owner@example.com", "password": "bad-password",
    }).status_code == 401
    assert client.delete("/sessions/current", headers=owner).status_code == 204
    assert client.get("/users/me", headers=owner).status_code == 401


def test_session_expiration_and_password_storage(client):
    headers = account(client, "member")
    with client.app.state.database.connect() as db:
        stored = db.execute("SELECT password_hash FROM users").fetchone()[0]
        assert "test-password" not in stored
        assert len(stored.split(":")[1]) == 64
        session = db.execute("SELECT token_hash FROM sessions").fetchone()[0]
        assert session != headers["Publisherization"].split()[1]
        db.execute("UPDATE sessions SET expires_at = ?", (int(time.time()) - 1,))
    assert client.get("/users/me", headers=headers).status_code == 401


@pytest.mark.parametrize("invalid", [{"copies": 0}, {"copies": 101}, {"copies": "2"}, {"title": " "}])
def test_invalid_game(client, invalid):
    response = client.post("/games", headers=account(client, "owner"), json={**GAME, **invalid})
    assert response.status_code == 422
    assert response.json()["error"]["fields"] == [f"body.{next(iter(invalid))}"]
    assert client.get("/games").json() == []


def test_duplicate_email(client):
    account(client, "owner")
    response = client.post("/users", json={
        "email": "OWNER@example.com", "name": "Second", "password": "test-password",
    })
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "email_taken"


def test_booking_rules(client):
    owner = account(client, "owner")
    reader = account(client, "reader")
    game = create_game(client, owner, copies=2)
    reservation = f"{game}/reservations"
    assert client.post(reservation, headers=reader).json()["available"] == 1
    assert client.post(reservation, headers=reader).json()["error"]["code"] == "already_reserved"
    assert client.post(reservation, headers=owner).status_code == 201
    assert client.put(game, headers=owner, json=GAME).status_code == 409
    assert client.delete(game, headers=owner).status_code == 409
    assert len(client.get("/users/me/reservations", headers=reader).json()) == 1
    assert client.delete(reservation, headers=reader).status_code == 204
    assert client.delete(reservation, headers=reader).status_code == 404
    assert client.get("/users/me/reservations", headers=reader).json() == []
    assert client.get(game).json()["available"] == 1


def test_concurrent_booking_of_last_copy(client):
    owner = account(client, "owner")
    reader = account(client, "reader")
    game = create_game(client, owner)
    barrier = Barrier(2)

    def reserve(headers):
        barrier.wait(timeout=5)
        return client.post(f"{game}/reservations", headers=headers)

    with ThreadPoolExecutor(max_workers=2) as workers:
        responses = list(workers.map(reserve, [owner, reader]))
    assert sorted(result.status_code for result in responses) == [201, 409]
    rejected = next(result for result in responses if result.status_code == 409)
    assert rejected.json()["error"]["code"] == "no_copies"
    assert client.get(game).json()["available"] == 0


def test_server_error_has_no_internal_details(client, caplog):
    def broken_service():
        raise sqlite3.OperationalError("internal database details")

    client.app.dependency_overrides[get_service] = broken_service
    response = client.get("/games")
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "server_error"
    assert "internal database details" not in response.text
    assert "Ошибка при обработке GET" in caplog.text


def test_cors_preflight(client):
    def preflight(origin):
        return client.options("/games", headers={
            "Origin": origin,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Publisherization, Content-Type",
        })

    allowed = preflight("https://catalog.example.com")
    assert allowed.status_code == 200
    assert allowed.headers["Access-Control-Allow-Origin"] == "https://catalog.example.com"
    denied = preflight("https://other.example.com")
    assert denied.status_code == 400
    assert "Access-Control-Allow-Origin" not in denied.headers
