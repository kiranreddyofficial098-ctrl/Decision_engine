import unittest
from unittest.mock import MagicMock

from scripts.generate_data import generate
from scripts.seed_database import load
from scripts.validate_data import validate


class DatasetTests(unittest.TestCase):
    def test_repeatable_standard_scenarios(self):
        data = generate()
        self.assertEqual(data, generate())
        validate(data)

    def test_unknown_customer(self):
        data = generate()
        data["orders"][0]["customer_id"] = "UNKNOWN"
        with self.assertRaisesRegex(ValueError, "ORD00001"):
            validate(data)

    def test_inventory_drift(self):
        data = generate()
        data["inventory"][0]["current_stock"] += 1
        with self.assertRaisesRegex(ValueError, "Inventory mismatch"):
            validate(data)

    def test_missing_movement(self):
        data = generate()
        data["stock_movements"].pop()
        with self.assertRaisesRegex(ValueError, "movements disagree"):
            validate(data)

    def test_no_inserts_if_last_collection_occupied(self):
        data = generate()
        db = MagicMock()
        db.name = "nexora"
        db.client.address = ("localhost", 27017)
        db.list_collection_names.return_value = list(data)
        collection = db.__getitem__.return_value
        collection.find_one.side_effect = [None] * 6 + [{"_id": "INV001"}]
        with self.assertRaisesRegex(RuntimeError, "Existing records"):
            load(db, data)
        collection.insert_many.assert_not_called()
