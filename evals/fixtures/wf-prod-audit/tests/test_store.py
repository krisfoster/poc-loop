import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from ledger import store  # noqa: E402


class StoreTests(unittest.TestCase):
    def test_insert_and_get(self):
        conn = store.connect(":memory:")
        entry_id = store.insert(conn, "cash", 1250, "coffee")
        self.assertEqual(store.get(conn, entry_id), {"id": entry_id, "account": "cash", "amount_cents": 1250, "memo": "coffee"})

    def test_missing(self):
        conn = store.connect(":memory:")
        self.assertIsNone(store.get(conn, 42))


if __name__ == "__main__":
    unittest.main()
