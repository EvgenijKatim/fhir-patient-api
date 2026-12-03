"""Слой данных и преобразование ресурса FHIR Patient.

Лабораторная работа 4. RESTful API для FHIR на Flask.
"""
from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timezone
from typing import Any

DB_PATH = os.environ.get("FHIR_DB", os.path.join(os.path.dirname(__file__), "patients.db"))


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def get_db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db() -> None:
    with get_db() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS patients (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                data       TEXT    NOT NULL,
                version    INTEGER NOT NULL DEFAULT 1,
                created_at TEXT    NOT NULL,
                updated_at TEXT    NOT NULL
            )
            """
        )


class ValidationError(ValueError):
    """Ошибка валидации входных данных (HTTP 422)."""


# --------------------------------------------------------------------------
# Нормализация входных данных: принимаем как «плоский» JSON из методички,
# так и полноценный FHIR Patient.
# --------------------------------------------------------------------------
def normalize_patient(payload: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValidationError("Тело запроса должно быть JSON-объектом")

    data = dict(payload)
    data.pop("resourceType", None)
    data.pop("id", None)
    data.pop("meta", None)

    # name: "Doe" | {"family": "Doe"} | [HumanName, ...]
    if "name" in data:
        name = data["name"]
        if isinstance(name, str):
            data["name"] = [{"use": "official", "family": name}]
        elif isinstance(name, dict):
            data["name"] = [name]
        elif isinstance(name, list):
            if not all(isinstance(n, dict) for n in name):
                raise ValidationError("name должен быть строкой, объектом или списком объектов")
        else:
            raise ValidationError("Некорректный тип поля name")
        if not data["name"]:
            del data["name"]

    # telecom: "+7..." | {"system": "phone", "value": "..."} | [...]
    if "telecom" in data and isinstance(data["telecom"], (str, dict)):
        t = data["telecom"]
        if isinstance(t, str):
            data["telecom"] = [{"system": "phone", "value": t, "use": "mobile"}]
        else:
            data["telecom"] = [t]

    # address: "г. Москва..." | {"text": "..."} | [...]
    if "address" in data and isinstance(data["address"], (str, dict)):
        a = data["address"]
        if isinstance(a, str):
            data["address"] = [{"use": "home", "text": a}]
        else:
            data["address"] = [a]

    if "gender" in data and data["gender"] not in ("male", "female", "other", "unknown"):
        raise ValidationError("gender должен быть male, female, other или unknown")

    if "birthDate" in data:
        value = data["birthDate"]
        try:
            datetime.strptime(value, "%Y-%m-%d")
        except (TypeError, ValueError):
            raise ValidationError("birthDate должен быть в формате YYYY-MM-DD")

    if not data.get("name") and not data.get("telecom") and not data.get("address"):
        raise ValidationError("Нужно указать хотя бы одно из полей: name, telecom, address")

    validate_fhir({"resourceType": "Patient", **data})
    return data


def validate_fhir(resource: dict[str, Any]) -> None:
    """Проверка ресурса библиотекой fhir.resources."""
    from fhir.resources.patient import Patient

    try:
        Patient.parse_obj(resource)
    except Exception as exc:  # pydantic.ValidationError и др.
        raise ValidationError(f"Ресурс не соответствует FHIR: {exc}")


def to_fhir(row: sqlite3.Row) -> dict[str, Any]:
    resource = {"resourceType": "Patient", "id": str(row["id"])}
    resource["meta"] = {
        "versionId": str(row["version"]),
        "lastUpdated": row["updated_at"],
    }
    resource.update(json.loads(row["data"]))
    return resource


def to_fhir_list(rows: list[sqlite3.Row]) -> dict[str, Any]:
    return {
        "resourceType": "Bundle",
        "type": "searchset",
        "total": len(rows),
        "entry": [{"resource": to_fhir(r)} for r in rows],
    }
