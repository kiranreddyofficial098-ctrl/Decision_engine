import unittest
from unittest.mock import patch

from httpx import ASGITransport, AsyncClient
from pymongo.errors import ServerSelectionTimeoutError

from app.main import app


class ApiTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.client = AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
        self.addAsyncCleanup(self.client.aclose)

    async def test_overview_and_docs(self):
        self.assertEqual((await self.client.get("/")).json()["docs"], "/docs")
        self.assertIn("swagger-ui", (await self.client.get("/docs")).text)
        paths = (await self.client.get("/openapi.json")).json()["paths"]
        for route in ("/", "/health", "/health/database"):
            self.assertIn("get", paths[route])

    @patch("app.api.health.get_database")
    async def test_database_ping(self, get_database):
        db = get_database.return_value
        db.name = "nexora"
        response = await self.client.get("/health/database")
        db.command.assert_called_once_with("ping")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {
            "status": "healthy", "database": "nexora", "connection": "successful"
        })

    @patch("app.api.health.get_database")
    async def test_database_outage(self, get_database):
        get_database.return_value.command.side_effect = ServerSelectionTimeoutError("internal details")
        self.assertEqual((await self.client.get("/health")).json(), {"status": "healthy"})
        get_database.assert_not_called()
        response = await self.client.get("/health/database")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {"detail": "MongoDB unavailable"})
