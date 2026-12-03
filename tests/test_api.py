"""Тесты RESTful API (pytest). Запуск: pytest -v"""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import models  # noqa: E402
from app import API_KEY, app  # noqa: E402


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(models, "DB_PATH", str(tmp_path / "test.db"))
    models.init_db()
    app.config.update(TESTING=True)
    with app.test_client() as c:
        yield c


def auth(key=API_KEY):
    return {"X-API-Key": key}


def test_requires_api_key(client):
    response = client.get("/patients")
    assert response.status_code == 401
    assert response.get_json()["resourceType"] == "OperationOutcome"


def test_create_and_get_patient(client):
    response = client.post(
        "/patients",
        headers=auth(),
        json={
            "name": "Doe",
            "gender": "male",
            "birthDate": "1980-01-01",
            "telecom": "+7-900-123-45-67",
            "address": "г. Москва, ул. Ленина, д. 1",
        },
    )
    assert response.status_code == 201
    patient = response.get_json()
    assert patient["resourceType"] == "Patient"
    assert patient["name"][0]["family"] == "Doe"
    assert patient["telecom"][0]["value"] == "+7-900-123-45-67"
    assert response.headers["Location"] == f"/patients/{patient['id']}"

    response = client.get(f"/patients/{patient['id']}", headers=auth())
    assert response.status_code == 200
    assert response.get_json()["id"] == patient["id"]


def test_validation_error(client):
    response = client.post("/patients", headers=auth(), json={"gender": "male"})
    assert response.status_code == 422

    response = client.post(
        "/patients", headers=auth(), json={"name": "Doe", "birthDate": "01.01.1980"}
    )
    assert response.status_code == 422


def test_update_increments_version(client):
    created = client.post(
        "/patients", headers=auth(), json={"name": "Doe", "gender": "male"}
    ).get_json()

    response = client.put(
        f"/patients/{created['id']}", headers=auth(), json={"name": "John Doe"}
    )
    assert response.status_code == 200
    updated = response.get_json()
    assert updated["name"][0]["family"] == "John Doe"
    assert updated["meta"]["versionId"] == "2"
    assert updated["gender"] == "male"


def test_patch_merges_fields(client):
    created = client.post(
        "/patients", headers=auth(), json={"name": "Doe", "birthDate": "1980-01-01"}
    ).get_json()
    response = client.patch(
        f"/patients/{created['id']}", headers=auth(), json={"address": "г. Казань"}
    )
    assert response.status_code == 200
    assert response.get_json()["address"][0]["text"] == "г. Казань"
    assert response.get_json()["birthDate"] == "1980-01-01"


def test_delete_patient(client):
    created = client.post("/patients", headers=auth(), json={"name": "Doe"}).get_json()
    response = client.delete(f"/patients/{created['id']}", headers=auth())
    assert response.status_code == 204
    assert client.get(f"/patients/{created['id']}", headers=auth()).status_code == 404


def test_pagination_and_filter(client):
    for i, gender in enumerate(["male", "female", "male", "female", "male"]):
        client.post(
            "/patients",
            headers=auth(),
            json={"name": f"Patient{i}", "gender": gender},
        )

    response = client.get("/patients?_count=2&_offset=0", headers=auth())
    bundle = response.get_json()
    assert bundle["resourceType"] == "Bundle"
    assert bundle["total"] == 5
    assert len(bundle["entry"]) == 2

    response = client.get("/patients?gender=male", headers=auth())
    assert response.get_json()["total"] == 3

    response = client.get("/patients?name=Patient3", headers=auth())
    assert response.get_json()["total"] == 1
