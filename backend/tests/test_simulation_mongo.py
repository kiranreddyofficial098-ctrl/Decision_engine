"""Optional integration check. Starts an empty throwaway local server."""
import os
import socket
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from bson import Decimal128
from pymongo import MongoClient

from app.agents import execution
from app.schemas.purchase_order import PurchaseOrder


@unittest.skipUnless(os.getenv("NEXORA_TEST_MONGOD"), "Set NEXORA_TEST_MONGOD to a local mongod executable")
class MongoApprovalTests(unittest.TestCase):
    def test_atomic_review(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        process = subprocess.Popen([os.environ["NEXORA_TEST_MONGOD"], "--dbpath", directory,
            "--bind_ip", "127.0.0.1", "--port", str(port), "--logpath", os.path.join(directory, "test.log")],
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.addCleanup(process.wait, timeout=15)
        self.addCleanup(process.terminate)
        client = self.enterContext(MongoClient("127.0.0.1", port, serverSelectionTimeoutMS=15000))
        self.assertEqual(client.admin.command("serverStatus")["pid"], process.pid)
        db = client.approval_test
        self.enterContext(patch.object(execution, "get_database", return_value=db))
        product = dict(_id="P1", supplier_id="S1", name="Phone", cost_price=Decimal128("120.25"))
        db.products.insert_one(product)
        db.suppliers.insert_one(dict(_id="S1", name="Supplier", lead_time_days=3))
        db.inventory.insert_one(dict(product_id="P1", current_stock=2, max_stock_level=10))
        for action in ["approve", "reject"]:
            proposal = execution.quote(uuid4(), product, 3, "request")
            execution.save_pending(proposal)
            decision = execution.Review(decision=action)
            execution.resume(proposal, decision)
            doc = execution.ledger().find_one({"_id":str(proposal.id)})
            if action == "approve":
                order = PurchaseOrder.model_validate(doc["order"])
                self.assertEqual(order.items[0].quantity, 3)
                self.assertEqual(str(order.items[0].unit_cost), "120.25")
            else:
                self.assertNotIn("order", doc)
            self.assertEqual(doc["audit"][-1]["event"],doc["status"])
            with self.assertRaises(execution.Conflict):
                execution.resume(proposal, decision)
        self.assertEqual(db.purchase_orders.count_documents({}), 0)
        self.assertEqual(db.inventory.find_one()["current_stock"], 2)
