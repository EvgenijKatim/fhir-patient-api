# FHIR Patient API

Учебный программный продукт: RESTful API для работы с медицинскими данными
в формате [FHIR](https://hl7.org/fhir/) (ресурс `Patient`), реализованный на
Python и Flask.

API позволяет создавать, читать, обновлять и удалять записи о пациентах,
хранит данные в SQLite, проверяет ресурсы библиотекой `fhir.resources`
и возвращает ошибки в формате FHIR `OperationOutcome`.

## Возможности

- CRUD-операции для ресурса `Patient`: `GET`, `POST`, `PUT`, `PATCH`, `DELETE`.
- Хранение данных в SQLite (файл `patients.db` создаётся автоматически).
- Валидация входящих ресурсов библиотекой `fhir.resources`.
- Аутентификация по API-ключу: заголовок `X-API-Key` или `Authorization: Bearer`.
- Ошибки в формате FHIR `OperationOutcome` с корректными HTTP-кодами.
- Пагинация (`_count`, `_offset`) и фильтрация (`name`, `gender`, `birthDate`).
- Логирование операций в консоль и файл `api.log`.
- Интерактивная документация Swagger UI.
- Автотесты на `pytest`.

## Стек

Python 3.11, Flask, Flask-RESTful, flasgger, fhir.resources, SQLite, pytest.

## Структура репозитория

```
fhir-patient-api/
├── app.py                 # Flask-приложение: маршруты, авторизация, Swagger
├── models.py              # SQLite, нормализация и FHIR-валидация
├── requirements.txt       # зависимости
├── tests/
│   └── test_api.py        # тесты API
├── .github/workflows/     # непрерывная интеграция (CI)
├── .gitignore
├── CONTRIBUTING.md        # процесс внесения изменений и работа с PR
├── LICENSE
└── README.md
```

## Установка и запуск

```powershell
git clone https://github.com/<username>/fhir-patient-api.git
cd fhir-patient-api

python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

Приложение запускается на <http://127.0.0.1:5000>, документация — на
<http://127.0.0.1:5000/apidocs>.

API-ключ по умолчанию — `fhir-secret-key`. Его можно изменить переменной
окружения `FHIR_API_KEY`.

## Эндпоинты

| Метод | Путь | Назначение |
|---|---|---|
| `GET` | `/patients` | Список пациентов (пагинация, фильтры) |
| `POST` | `/patients` | Создать пациента |
| `GET` | `/patients/<id>` | Получить пациента по идентификатору |
| `PUT` | `/patients/<id>` | Полностью обновить пациента |
| `PATCH` | `/patients/<id>` | Частично обновить пациента |
| `DELETE` | `/patients/<id>` | Удалить пациента |

## Примеры запросов

```powershell
$h = @{ "X-API-Key" = "fhir-secret-key"; "Content-Type" = "application/json" }

# Создание
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:5000/patients -Headers $h -Body (@{
    name = "Doe"; gender = "male"; birthDate = "1980-01-01"
    telecom = "+7-900-123-45-67"; address = "г. Москва, ул. Ленина, д. 1"
} | ConvertTo-Json)

# Чтение, обновление, удаление
Invoke-RestMethod -Uri http://127.0.0.1:5000/patients/1 -Headers $h
Invoke-RestMethod -Method Put -Uri http://127.0.0.1:5000/patients/1 -Headers $h -Body '{"name":"John Doe"}'
Invoke-RestMethod -Method Delete -Uri http://127.0.0.1:5000/patients/1 -Headers $h
```

## Тесты

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

## Непрерывная интеграция

При каждом push и pull request GitHub Actions устанавливает зависимости и
запускает тесты — см. `.github/workflows/tests.yml`.

## Лицензия

Проект распространяется по лицензии MIT — см. [LICENSE](LICENSE).
