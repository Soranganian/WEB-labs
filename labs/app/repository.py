from contextlib import contextmanager


GAMES = """
    SELECT b.id, b.title, b.publisher, b.copies, b.owner_id,
           u.name AS owner_name, b.copies - COUNT(r.user_id) AS available
    FROM games b
    JOIN users u ON u.id = b.owner_id
    LEFT JOIN reservations r ON r.game_id = b.id
"""


class Repository:
    def __init__(self, connection):
        self.db = connection

    @contextmanager
    def write(self):
        # Lock writes before checking availability so concurrent requests cannot overgame.
        self.db.execute("BEGIN IMMEDIATE")
        with self.db:
            yield

    def create_user(self, email, name, password_hash):
        return self.db.execute(
            "INSERT INTO users(email, name, password_hash) VALUES (?, ?, ?)",
            (email, name, password_hash),
        ).lastrowid

    def user_by_email(self, email):
        return self.db.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()

    def create_session(self, token_hash, user_id, expires_at):
        self.db.execute("DELETE FROM sessions WHERE expires_at <= unixepoch()")
        self.db.execute("INSERT INTO sessions VALUES (?, ?, ?)", (token_hash, user_id, expires_at))

    def session_user(self, token_hash):
        return self.db.execute(
            """SELECT u.id, u.email, u.name FROM users u
               JOIN sessions s ON s.user_id = u.id
               WHERE s.token_hash = ? AND s.expires_at > unixepoch()""",
            (token_hash,),
        ).fetchone()

    def delete_session(self, token_hash):
        self.db.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash,))

    def games(self, owner_id, limit, offset):
        condition = "WHERE b.owner_id = ?" if owner_id is not None else ""
        params = (owner_id, limit, offset) if owner_id is not None else (limit, offset)
        return self.db.execute(
            f"{GAMES} {condition} GROUP BY b.id ORDER BY b.id LIMIT ? OFFSET ?", params
        ).fetchall()

    def game(self, game_id):
        return self.db.execute(
            GAMES + " WHERE b.id = ? GROUP BY b.id", (game_id,)
        ).fetchone()

    def add_game(self, title, publisher, copies, owner_id):
        return self.db.execute(
            "INSERT INTO games(title, publisher, copies, owner_id) VALUES (?, ?, ?, ?)",
            (title, publisher, copies, owner_id),
        ).lastrowid

    def update_game(self, game_id, title, publisher, copies):
        self.db.execute(
            "UPDATE games SET title = ?, publisher = ?, copies = ? WHERE id = ?",
            (title, publisher, copies, game_id),
        )

    def delete_game(self, game_id):
        self.db.execute("DELETE FROM games WHERE id = ?", (game_id,))

    def is_reserved(self, game_id, user_id):
        return self.db.execute(
            "SELECT 1 FROM reservations WHERE game_id = ? AND user_id = ?", (game_id, user_id)
        ).fetchone() is not None

    def reserve(self, game_id, user_id):
        self.db.execute("INSERT INTO reservations VALUES (?, ?)", (game_id, user_id))

    def cancel(self, game_id, user_id):
        return self.db.execute(
            "DELETE FROM reservations WHERE game_id = ? AND user_id = ?", (game_id, user_id)
        ).rowcount

    def reservations(self, user_id):
        return self.db.execute(
            """SELECT b.id AS game_id, b.title, b.publisher FROM reservations r
               JOIN games b ON b.id = r.game_id WHERE r.user_id = ? ORDER BY b.id""",
            (user_id,),
        ).fetchall()
