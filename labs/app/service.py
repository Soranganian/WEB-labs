import hashlib
import hmac
import secrets
import sqlite3
import time


class AppError(Exception):
    def __init__(self, status, code, message):
        super().__init__(message)
        self.status = status
        self.code = code


def password_digest(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 600_000).hex()


def token_digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


class RentalService:
    def __init__(self, repository):
        self.repository = repository

    def register(self, email, name, password):
        salt = secrets.token_hex(16)
        password_hash = f"{salt}:{password_digest(password, salt)}"
        try:
            with self.repository.write():
                user_id = self.repository.create_user(email, name, password_hash)
        except sqlite3.IntegrityError as error:
            if error.sqlite_errorcode != sqlite3.SQLITE_CONSTRAINT_UNIQUE:
                raise
            raise AppError(409, "email_taken", "Этот email уже используется.") from error
        return {"id": user_id, "email": email, "name": name}

    def login(self, email, password):
        user = self.repository.user_by_email(email)
        salt, expected = user["password_hash"].split(":") if user else ("0" * 32, "")
        valid = hmac.compare_digest(password_digest(password, salt), expected)
        if user is None or not valid:
            raise AppError(401, "invalid_credentials", "Неверный email или пароль.")
        token = secrets.token_urlsafe(32)
        expires_in = 3600
        with self.repository.write():
            self.repository.create_session(token_digest(token), user["id"], int(time.time()) + expires_in)
        return {"access_token": token, "token_type": "bearer", "expires_in": expires_in}

    def current_user(self, token):
        user = self.repository.session_user(token_digest(token))
        if user is None:
            raise AppError(401, "invalid_token", "Токен недействителен или истёк.")
        return dict(user)

    def logout(self, token):
        with self.repository.write():
            self.repository.delete_session(token_digest(token))

    def list_games(self, owner_id, limit, offset):
        return [dict(game) for game in self.repository.games(owner_id, limit, offset)]

    def game(self, game_id):
        game = self.repository.game(game_id)
        if game is None:
            raise AppError(404, "game_not_found", "Игра не найдена.")
        return dict(game)

    def create_game(self, owner_id, title, publisher, copies):
        with self.repository.write():
            game_id = self.repository.add_game(title, publisher, copies, owner_id)
            return self.game(game_id)

    def owned_game(self, game_id, user_id):
        game = self.game(game_id)
        if game["owner_id"] != user_id:
            raise AppError(403, "not_owner", "Менять игру может только её владелец.")
        return game

    def update_game(self, game_id, user_id, title, publisher, copies):
        with self.repository.write():
            game = self.owned_game(game_id, user_id)
            if copies < game["copies"] - game["available"]:
                raise AppError(409, "active_reservations", "Экземпляров меньше, чем броней.")
            self.repository.update_game(game_id, title, publisher, copies)
            return self.game(game_id)

    def delete_game(self, game_id, user_id):
        with self.repository.write():
            game = self.owned_game(game_id, user_id)
            if game["copies"] != game["available"]:
                raise AppError(409, "active_reservations", "У игры есть активные брони.")
            self.repository.delete_game(game_id)

    def reserve(self, game_id, user_id):
        with self.repository.write():
            game = self.game(game_id)
            if self.repository.is_reserved(game_id, user_id):
                raise AppError(409, "already_reserved", "Вы уже забронировали эту игру.")
            if game["available"] == 0:
                raise AppError(409, "no_copies", "Свободных экземпляров нет.")
            self.repository.reserve(game_id, user_id)
            return self.game(game_id)

    def cancel(self, game_id, user_id):
        with self.repository.write():
            if not self.repository.cancel(game_id, user_id):
                raise AppError(404, "reservation_not_found", "Бронь не найдена.")

    def reservations(self, user_id):
        return [dict(row) for row in self.repository.reservations(user_id)]
