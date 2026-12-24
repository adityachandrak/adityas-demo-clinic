import json
import pathlib
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).parents[1] / "app"))
sys.modules.setdefault("boto3", mock.MagicMock())
sys.modules.setdefault("botocore", mock.MagicMock())
sys.modules.setdefault("botocore.config", mock.MagicMock())

import main  # noqa: E402


def call(method, path):
    event = {"rawPath": path, "requestContext": {"http": {"method": method}}}
    result = main.handler(event, None)
    return result["statusCode"], json.loads(result["body"])


class Health(unittest.TestCase):
    def setUp(self):
        self.table = mock.MagicMock()
        patch = mock.patch.object(main, "table", return_value=self.table)
        patch.start()
        self.addCleanup(patch.stop)

    def test_healthy(self):
        self.assertEqual(call("GET", "/api/health"), (200, {"status": "healthy", "database": "ok"}))

    def test_database_down_hides_the_reason(self):
        self.table.get_item.side_effect = RuntimeError("secret detail")
        status, body = call("GET", "/api/health")
        self.assertEqual(status, 503)
        self.assertNotIn("secret detail", json.dumps(body))

    def test_other_paths_and_methods_are_refused(self):
        self.assertEqual(call("GET", "/api/anything")[0], 404)
        self.assertEqual(call("POST", "/api/health")[0], 404)


if __name__ == "__main__":
    unittest.main()
