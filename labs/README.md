# Лабораторные работы 1–8: прокат настольных игр

В каталоге можно добавить игру, указать количество экземпляров и забронировать один из них. Чтение открыто всем, для записи нужен вход. Только владелец игры может изменить или удалить её.

## Запуск в Docker

Для сборки контейнеров нужны Docker, Docker Compose v2 и плагин Docker Buildx. Проверьте их перед запуском.

```sh
docker compose version
docker buildx version
```

Если команда `docker buildx version` не работает, установите плагин Buildx для своей системы и повторите проверку.

Из папки `labs` выполните:

```sh
docker compose up --build -d
docker compose ps
docker compose logs api nginx
```

Откройте [описание API](https://localhost:8443/docs) или [статическую страницу](https://localhost:8443/static/index.html). HTTP на порту 8080 перенаправляет на HTTPS. Nginx создаёт самоподписанный сертификат для localhost, поэтому браузер покажет предупреждение. Для проверки через curl можно скопировать сертификат и передать его явно:

```sh
docker compose cp nginx:/etc/nginx/tls/localhost.crt ./localhost.crt
curl -i http://localhost:8080/health
curl --cacert localhost.crt -i https://localhost:8443/health
curl --cacert localhost.crt -i https://localhost:8443/static/index.html
docker compose down
```

В PowerShell используйте `curl.exe`. Данные и сертификат хранятся в именованных томах Docker. Для развёртывания на своём домене нужно подставить его имя в конфигурацию Nginx, проверить порты и подключить сертификат от доверенного центра.

## Запуск и тесты без Docker

Нужен Python 3.11 или новее. Из папки `labs` выполните:

```sh
python -m venv .venv
```

Активируйте окружение через `source .venv/bin/activate` в Bash или `.venv\Scripts\Activate.ps1` в PowerShell, затем выполните:

```sh
python -m pip install -r requirements-dev.txt
python -m pytest --cov=app --cov-report=term-missing
python show_index.py
python -m uvicorn app.main:app
```

Тесты бизнес-правил и отката транзакции можно запустить без установки зависимостей командой
`python -m unittest discover -s tests -p test_service.py`.

Откройте [Swagger UI](http://127.0.0.1:8000/docs). Машиночитаемая спецификация OpenAPI доступна по пути `/openapi.json`. Переменная `DATABASE_PATH` меняет путь к SQLite. В `CORS_ORIGINS` можно перечислить через запятую разрешённые адреса фронтенда вместе со схемой и портом. При пустом значении доступны запросы с того же источника.

## Демонстрация в Swagger UI

1. В `POST /users` зарегистрируйте пользователя с данными `{"email":"reader@example.com","name":"Читатель","password":"demo-password"}`. Ожидается ответ 201.
2. Вызовите `POST /sessions` с тем же email и паролем. Нажмите **Publisherize** и введите значение поля `access_token` из ответа.
3. В `POST /games` создайте игру с данными `{"title":"Каркассон","publisher":"Hans im Glück","copies":1}`. Ответ 201 содержит идентификатор игры. В `GET /games/{game_id}` поле `available` равно 1.
4. Забронируйте игру через `POST /games/{game_id}/reservations`. Теперь `available` равно 0, а `GET /users/me/reservations` возвращает бронь. Повторная бронь и попытка удалить игру с бронью вернут 409.
5. Отмените бронь через `DELETE /games/{game_id}/reservations`. После этого игру можно удалить через `DELETE /games/{game_id}`. Оба успешных удаления возвращают 204.

## Что сделано по каждой работе

| Работа | Реализация |
| --- | --- |
| 1 | HTTP-сервер, маршруты `/` и `/health`, Dockerfile и Compose. |
| 2 | CRUD игр, коды ответа и спецификация OpenAPI. |
| 3 | Проверка входных данных и правил бронирования, JSON с ошибками и логирование. |
| 4 | HTTP-обработчики в `app/main.py`, бизнес-правила в `app/service.py`, SQL в `app/repository.py`. FastAPI передаёт сервис в обработчики через `Depends`. |
| 5 | Модульный тест с mock и интеграционные тесты API с отдельной SQLite для каждого теста. |
| 6 | Регистрация, вход, выход, профиль, SQL-миграции и параметризованные запросы. |
| 7 | Транзакции для бронирования и изменения игр, индексы и проверка плана запроса. |
| 8 | Nginx с HTTPS и статикой, проверка владельца, параметризованные запросы и список разрешённых CORS-источников. |
