"""RESTful API для FHIR-ресурса Patient.

Лабораторная работа 4.
Запуск:  python app.py
Документация (Swagger UI): http://127.0.0.1:5000/apidocs
API-ключ по умолчанию: fhir-secret-key (заголовок X-API-Key)
"""
from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone

from flasgger import Swagger
from flask import Flask, g, jsonify, request
from flask_restful import Api, Resource

from models import (
    DB_PATH,
    ValidationError,
    get_db,
    init_db,
    normalize_patient,
    to_fhir,
    to_fhir_list,
    utcnow,
)

API_KEY = os.environ.get("FHIR_API_KEY", "fhir-secret-key")
LOG_FILE = os.environ.get("FHIR_LOG", os.path.join(os.path.dirname(__file__), "api.log"))
MAX_PAGE_SIZE = 100

# --------------------------------------------------------------------------
# Логирование
# --------------------------------------------------------------------------
logger = logging.getLogger("fhir_api")
logger.setLevel(logging.INFO)
formatter = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")

console = logging.StreamHandler()
console.setFormatter(formatter)
logger.addHandler(console)

file_handler = logging.FileHandler(LOG_FILE, encoding="utf-8")
file_handler.setFormatter(formatter)
logger.addHandler(file_handler)


def operation_outcome(code: str, message: str, status: int) -> tuple[dict, int]:
    """Ответ об ошибке в формате FHIR OperationOutcome."""
    return (
        {
            "resourceType": "OperationOutcome",
            "issue": [
                {
                    "severity": "error",
                    "code": code,
                    "diagnostics": message,
                }
            ],
        },
        status,
    )


app = Flask(__name__)
app.json.ensure_ascii = False
api = Api(app)

swagger_template = {
    "swagger": "2.0",
    "info": {
        "title": "FHIR Patient API",
        "description": "Лабораторная работа 4. CRUD-API для ресурса FHIR Patient "
        "(SQLite, API-ключ, логирование, пагинация и фильтрация).",
        "version": "1.0.0",
    },
    "basePath": "/",
    "schemes": ["http"],
    "securityDefinitions": {
        "ApiKeyAuth": {"type": "apiKey", "in": "header", "name": "X-API-Key"}
    },
    "security": [{"ApiKeyAuth": []}],
    "tags": [{"name": "Patient", "description": "Операции с ресурсом Patient"}],
}
Swagger(app, template=swagger_template)


@app.before_request
def authenticate():
    """Простая аутентификация по API-ключу для всех /patients."""
    if not request.path.startswith("/patients"):
        return None
    if request.method == "OPTIONS":
        return None

    key = request.headers.get("X-API-Key")
    if not key:
        auth = request.headers.get("Authorization", "")
        if auth.lower().startswith("bearer "):
            key = auth[7:].strip()

    if key != API_KEY:
        logger.warning("401 Unauthorized %s %s", request.method, request.path)
        return operation_outcome("login", "Неверный или отсутствующий API-ключ", 401)
    return None


@app.after_request
def log_request(response):
    if request.path.startswith("/patients"):
        logger.info(
            "%s %s -> %s (ip=%s)",
            request.method,
            request.full_path.rstrip("?"),
            response.status_code,
            request.remote_addr,
        )
    return response


@app.errorhandler(404)
def not_found(_error):
    if request.path.startswith("/patients"):
        return operation_outcome("not-found", "Ресурс не найден", 404)
    return jsonify({"error": "Not found"}), 404


@app.errorhandler(405)
def method_not_allowed(_error):
    return operation_outcome("not-supported", "Метод не поддерживается", 405)


@app.errorhandler(500)
def internal_error(error):
    logger.exception("Внутренняя ошибка: %s", error)
    return operation_outcome("exception", "Внутренняя ошибка сервера", 500)


class PatientListResource(Resource):
    def get(self):
        """Список пациентов с пагинацией и фильтрацией
        Получить список пациентов (FHIR Bundle).
        ---
        tags: [Patient]
        security:
          - ApiKeyAuth: []
        parameters:
          - name: _count
            in: query
            type: integer
            default: 10
            description: Размер страницы (1-100)
          - name: _offset
            in: query
            type: integer
            default: 0
            description: Смещение от начала списка
          - name: name
            in: query
            type: string
            description: Поиск по фамилии или имени (частичное совпадение)
          - name: gender
            in: query
            type: string
            enum: [male, female, other, unknown]
            description: Фильтр по полу
          - name: birthDate
            in: query
            type: string
            description: Точная дата рождения (YYYY-MM-DD)
        responses:
          200:
            description: FHIR Bundle типа searchset
          401:
            description: Неверный API-ключ
        """
        try:
            count = int(request.args.get("_count", 10))
            offset = int(request.args.get("_offset", 0))
        except ValueError:
            return operation_outcome("invalid", "_count и _offset должны быть целыми числами", 400)

        count = max(1, min(count, MAX_PAGE_SIZE))
        offset = max(0, offset)

        where, params = [], []
        if request.args.get("gender"):
            where.append("json_extract(data, '$.gender') = ?")
            params.append(request.args["gender"])
        if request.args.get("birthDate"):
            where.append("json_extract(data, '$.birthDate') = ?")
            params.append(request.args["birthDate"])
        if request.args.get("name"):
            where.append("(json_extract(data, '$.name[0].family') LIKE ? "
                         "OR json_extract(data, '$.name[0].given[0]') LIKE ?)")
            like = f"%{request.args['name']}%"
            params.extend([like, like])

        clause = f" WHERE {' AND '.join(where)}" if where else ""

        with get_db() as conn:
            total = conn.execute(
                f"SELECT COUNT(*) AS n FROM patients{clause}", params
            ).fetchone()["n"]
            rows = conn.execute(
                f"SELECT * FROM patients{clause} ORDER BY id LIMIT ? OFFSET ?",
                [*params, count, offset],
            ).fetchall()

        bundle = to_fhir_list(rows)
        bundle["total"] = total
        bundle["link"] = [
            {"relation": "self", "url": request.full_path.rstrip("?")},
        ]
        if offset + count < total:
            bundle["link"].append(
                {
                    "relation": "next",
                    "url": f"/patients?_count={count}&_offset={offset + count}",
                }
            )
        return bundle, 200

    def post(self):
        """Создать пациента
        Создать новый ресурс Patient.
        ---
        tags: [Patient]
        security:
          - ApiKeyAuth: []
        parameters:
          - name: body
            in: body
            required: true
            schema:
              type: object
              example:
                name: Doe
                gender: male
                birthDate: "1980-01-01"
                telecom: "+7-900-123-45-67"
                address: "г. Москва, ул. Ленина, д. 1"
        responses:
          201:
            description: Ресурс создан
          400:
            description: Некорректный JSON
          422:
            description: Ошибка валидации
        """
        payload = request.get_json(silent=True)
        if payload is None:
            return operation_outcome("invalid", "Ожидается JSON в теле запроса", 400)
        try:
            data = normalize_patient(payload)
        except ValidationError as exc:
            return operation_outcome("invalid", str(exc), 422)

        now = utcnow()
        with get_db() as conn:
            cur = conn.execute(
                "INSERT INTO patients(data, version, created_at, updated_at) VALUES (?, 1, ?, ?)",
                (json.dumps(data, ensure_ascii=False), now, now),
            )
            row = conn.execute("SELECT * FROM patients WHERE id = ?", (cur.lastrowid,)).fetchone()

        resource = to_fhir(row)
        logger.info("Создан Patient/%s", resource["id"])
        response = jsonify(resource)
        response.status_code = 201
        response.headers["Location"] = f"/patients/{resource['id']}"
        response.headers["ETag"] = f'W/"{resource["meta"]["versionId"]}"'
        return response


class PatientResource(Resource):
    def get(self, patient_id: int):
        """Получить пациента по идентификатору
        ---
        tags: [Patient]
        security:
          - ApiKeyAuth: []
        parameters:
          - name: patient_id
            in: path
            type: integer
            required: true
        responses:
          200:
            description: Ресурс Patient
          404:
            description: Пациент не найден
        """
        with get_db() as conn:
            row = conn.execute("SELECT * FROM patients WHERE id = ?", (patient_id,)).fetchone()
        if row is None:
            return operation_outcome("not-found", f"Patient/{patient_id} не найден", 404)

        response = jsonify(to_fhir(row))
        response.headers["ETag"] = f'W/"{row["version"]}"'
        return response

    def put(self, patient_id: int):
        """Обновить пациента (полностью или частично)
        ---
        tags: [Patient]
        security:
          - ApiKeyAuth: []
        parameters:
          - name: patient_id
            in: path
            type: integer
            required: true
          - name: body
            in: body
            required: true
            schema:
              type: object
              example:
                name: John Doe
                telecom: "+7-900-765-43-21"
        responses:
          200:
            description: Обновлённый ресурс
          404:
            description: Пациент не найден
        """
        return self._update(patient_id, partial=False)

    def patch(self, patient_id: int):
        """Частично обновить пациента
        ---
        tags: [Patient]
        security:
          - ApiKeyAuth: []
        parameters:
          - name: patient_id
            in: path
            type: integer
            required: true
          - name: body
            in: body
            required: true
            schema:
              type: object
              example:
                address: "г. Санкт-Петербург, Невский пр., д. 10"
        responses:
          200:
            description: Обновлённый ресурс
          404:
            description: Пациент не найден
        """
        return self._update(patient_id, partial=True)

    def _update(self, patient_id: int, partial: bool):
        payload = request.get_json(silent=True)
        if payload is None:
            return operation_outcome("invalid", "Ожидается JSON в теле запроса", 400)

        with get_db() as conn:
            row = conn.execute("SELECT * FROM patients WHERE id = ?", (patient_id,)).fetchone()
            if row is None:
                return operation_outcome("not-found", f"Patient/{patient_id} не найден", 404)

            try:
                incoming = normalize_patient(payload)
            except ValidationError as exc:
                return operation_outcome("invalid", str(exc), 422)

            # И PUT, и PATCH в учебном API допускают частичное обновление:
            # присланные поля заменяют существующие, остальные сохраняются.
            merged = json.loads(row["data"])
            merged.update(incoming)
            data = merged

            version = row["version"] + 1
            now = utcnow()
            conn.execute(
                "UPDATE patients SET data = ?, version = ?, updated_at = ? WHERE id = ?",
                (json.dumps(data, ensure_ascii=False), version, now, patient_id),
            )
            row = conn.execute("SELECT * FROM patients WHERE id = ?", (patient_id,)).fetchone()

        resource = to_fhir(row)
        logger.info(
            "%s Patient/%s, новая версия %s",
            "PATCH" if partial else "PUT",
            patient_id,
            resource["meta"]["versionId"],
        )
        response = jsonify(resource)
        response.headers["ETag"] = f'W/"{resource["meta"]["versionId"]}"'
        return response

    def delete(self, patient_id: int):
        """Удалить пациента
        ---
        tags: [Patient]
        security:
          - ApiKeyAuth: []
        parameters:
          - name: patient_id
            in: path
            type: integer
            required: true
        responses:
          204:
            description: Ресурс удалён
          404:
            description: Пациент не найден
        """
        with get_db() as conn:
            cur = conn.execute("DELETE FROM patients WHERE id = ?", (patient_id,))
        if cur.rowcount == 0:
            return operation_outcome("not-found", f"Patient/{patient_id} не найден", 404)
        logger.info("Удалён Patient/%s", patient_id)
        return "", 204


api.add_resource(PatientListResource, "/patients")
api.add_resource(PatientResource, "/patients/<int:patient_id>")


@app.route("/")
def index():
    return jsonify(
        {
            "service": "FHIR Patient API",
            "version": "1.0.0",
            "documentation": "/apidocs",
            "endpoints": ["/patients", "/patients/<id>"],
            "auth": "X-API-Key: fhir-secret-key",
        }
    )


@app.route("/health")
def health():
    return jsonify({"status": "ok", "time": datetime.now(timezone.utc).isoformat()})


if __name__ == "__main__":
    init_db()
    logger.info("FHIR Patient API запущен. База: %s", DB_PATH)
    app.run(host="127.0.0.1", port=5000, debug=False)
