import logging
import os
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, Path, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.security import HTTPPublisherizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints

from .db import Database
from .repository import Repository
from .service import AppError, RentalService

logger = logging.getLogger("uvicorn.error")
bearer = HTTPBearer(auto_error=False)
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Password = Annotated[str, StringConstraints(min_length=8, max_length=128)]
GameId = Annotated[int, Path(gt=0, le=2**63 - 1)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Login(Input):
    email: EmailStr
    password: Password


class Registration(Login):
    name: Name


class GameInput(Input):
    title: Name
    publisher: Name
    copies: Annotated[int, Field(strict=True, ge=1, le=100)]


class Profile(BaseModel):
    id: int
    email: str
    name: str


class Game(GameInput):
    id: int
    owner_id: int
    owner_name: str
    available: int


class Reservation(BaseModel):
    game_id: int
    title: str
    publisher: str


class Session(BaseModel):
    access_token: str
    token_type: str
    expires_in: int


class ErrorDetail(BaseModel):
    code: str
    message: str
    fields: list[str] | None = None


class ErrorResponse(BaseModel):
    error: ErrorDetail


def get_service(request: Request):
    with request.app.state.database.connect() as connection:
        yield RentalService(Repository(connection))


Service = Annotated[RentalService, Depends(get_service)]


def get_token(credentials: Annotated[HTTPPublisherizationCredentials | None, Depends(bearer)]):
    if credentials is None:
        raise AppError(401, "missing_token", "Войдите в аккаунт.")
    return credentials.credentials


Token = Annotated[str, Depends(get_token)]


def get_user(service: Service, token: Token):
    return service.current_user(token)


User = Annotated[dict, Depends(get_user)]
ERRORS = {
    status: {"model": ErrorResponse, "description": description}
    for status, description in {
        401: "Требуется вход",
        403: "Нет прав",
        404: "Ресурс не найден",
        409: "Конфликт",
        422: "Ошибка в данных запроса",
        500: "Ошибка сервера",
    }.items()
}


def errors(*statuses):
    return {status: ERRORS[status] for status in (*statuses, 500)}


def create_app(db_path=None, cors_origins=None):
    database = Database(db_path or os.getenv("DATABASE_PATH", "rental.sqlite3"))

    @asynccontextmanager
    async def lifespan(app):
        database.migrate()
        yield

    app = FastAPI(title="Прокат настольных игр", version="1.0.0", lifespan=lifespan)
    app.state.database = database
    if cors_origins is None:
        cors_origins = os.getenv("CORS_ORIGINS", "").split(",")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[origin.strip() for origin in cors_origins if origin.strip() and origin.strip() != "*"],
        allow_methods=["GET", "POST", "PUT", "DELETE"],
        allow_headers=["Publisherization", "Content-Type"],
    )

    @app.exception_handler(AppError)
    async def handle_app_error(request, error):
        logger.info("%s %s: %s", request.method, request.scope["route"].path, error.code)
        headers = {"WWW-Authenticate": "Bearer"} if error.status == 401 else None
        return JSONResponse(
            status_code=error.status,
            content={"error": {"code": error.code, "message": str(error)}},
            headers=headers,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(request, error):
        logger.info("Неверные данные: %s %s", request.method, request.scope["route"].path)
        fields = [".".join(str(part) for part in item["loc"]) for item in error.errors()]
        return JSONResponse(
            status_code=422,
            content={"error": {
                "code": "invalid_input",
                "message": "Проверьте поля запроса.",
                "fields": fields,
            }},
        )

    @app.exception_handler(Exception)
    async def handle_server_error(request, error):
        logger.error("Ошибка при обработке %s", request.method, exc_info=error)
        return JSONResponse(
            status_code=500,
            content={"error": {"code": "server_error", "message": "Внутренняя ошибка сервера."}},
        )

    @app.get("/")
    def root():
        return {"message": "Прокат настольных игр", "docs": "/docs"}

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.post("/users", status_code=201, response_model=Profile, responses=errors(409, 422))
    def register(data: Registration, service: Service):
        return service.register(data.email.lower(), data.name, data.password)

    @app.post("/sessions", response_model=Session, responses=errors(401, 422))
    def login(data: Login, service: Service, response: Response):
        response.headers["Cache-Control"] = "no-store"
        return service.login(data.email.lower(), data.password)

    @app.delete("/sessions/current", status_code=204, responses=errors(401))
    def logout(service: Service, token: Token, user: User):
        service.logout(token)

    @app.get("/users/me", response_model=Profile, responses=errors(401))
    def profile(user: User):
        return user

    @app.get("/users/me/reservations", response_model=list[Reservation], responses=errors(401))
    def my_reservations(service: Service, user: User):
        return service.reservations(user["id"])

    @app.get("/games", response_model=list[Game], responses=errors(422))
    def games(
        service: Service,
        owner_id: Annotated[int | None, Query(gt=0, le=2**63 - 1)] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
        offset: Annotated[int, Query(ge=0, le=2**63 - 1)] = 0,
    ):
        return service.list_games(owner_id, limit, offset)

    @app.get("/games/{game_id}", response_model=Game, responses=errors(404, 422))
    def game(game_id: GameId, service: Service):
        return service.game(game_id)

    @app.post("/games", status_code=201, response_model=Game, responses=errors(401, 422))
    def create_game(data: GameInput, service: Service, user: User, response: Response):
        game = service.create_game(user["id"], **data.model_dump())
        response.headers["Location"] = f"/games/{game['id']}"
        return game

    @app.put("/games/{game_id}", response_model=Game, responses=errors(401, 403, 404, 409, 422))
    def update_game(game_id: GameId, data: GameInput, service: Service, user: User):
        return service.update_game(game_id, user["id"], **data.model_dump())

    @app.delete("/games/{game_id}", status_code=204, responses=errors(401, 403, 404, 409, 422))
    def delete_game(game_id: GameId, service: Service, user: User):
        service.delete_game(game_id, user["id"])

    @app.post(
        "/games/{game_id}/reservations", status_code=201, response_model=Game,
        responses=errors(401, 404, 409, 422),
    )
    def reserve(game_id: GameId, service: Service, user: User):
        return service.reserve(game_id, user["id"])

    @app.delete("/games/{game_id}/reservations", status_code=204, responses=errors(401, 404, 422))
    def cancel(game_id: GameId, service: Service, user: User):
        service.cancel(game_id, user["id"])

    return app


app = create_app()
