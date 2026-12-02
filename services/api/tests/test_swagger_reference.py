"""Keep the Swagger credential and operation documentation in sync with the API."""

import unittest

from fastapi.testclient import TestClient
from shipsense_api.main import create_app


class SwaggerReferenceTests(unittest.TestCase):
    def test_swagger_serves_dedicated_schema_and_documents_both_workspace_credentials(self):
        with TestClient(create_app()) as client:
            page = client.get("/docs")
            self.assertEqual(page.status_code, 200)
            self.assertIn("ShipSense FastAPI Backend", page.text)
            self.assertIn("/openapi.json", page.text)
            document = client.get("/openapi.json").json()
            paths = document["paths"]
            security = [{"BffServiceCredential": [], "ShipSenseSession": []}]
            self.assertEqual(paths["/api/v1/tools/inventory"]["post"]["security"], security)
            self.assertEqual(
                paths["/api/v1/projects/actions"]["post"]["security"],
                security,
            )
            self.assertIn("409", paths["/api/v1/projects/actions"]["post"]["responses"])
            self.assertEqual(
                document["components"]["securitySchemes"]["ShipSenseSession"]["name"],
                "X-ShipSense-Session",
            )
            self.assertNotIn("security", paths["/health/live"]["get"])
            denied = client.post("/api/v1/projects/actions", json={"kind": "dashboard"})
            self.assertEqual(denied.status_code, 401)
