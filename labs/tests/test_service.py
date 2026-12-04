from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock

from app.db import Database
from app.repository import Repository
from app.service import AppError, RentalService


class ServiceTests(TestCase):
    def test_rejects_booking_when_no_copies_left(self):
        repository = Mock(spec=Repository)
        repository.write.return_value = nullcontext()
        repository.game.return_value = {"available": 0}
        repository.is_reserved.return_value = False

        with self.assertRaises(AppError) as error:
            RentalService(repository).reserve(1, 2)

        self.assertEqual((error.exception.status, error.exception.code), (409, "no_copies"))
        repository.reserve.assert_not_called()

    def test_transaction_rolls_back_after_error(self):
        with TemporaryDirectory() as folder:
            database = Database(Path(folder) / "rollback.sqlite3")
            database.migrate()
            database.migrate()
            with database.connect() as connection:
                repository = Repository(connection)
                with self.assertRaises(RuntimeError):
                    with repository.write():
                        repository.create_user("reader@example.com", "Reader", "hash")
                        raise RuntimeError("rollback")
            with database.connect() as connection:
                self.assertIsNone(Repository(connection).user_by_email("reader@example.com"))
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM migrations").fetchone()[0], 2)
