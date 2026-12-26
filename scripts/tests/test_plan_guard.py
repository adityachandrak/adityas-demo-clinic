"""The guard decides what a robot may change, so it gets its own tests."""

import importlib.util
import pathlib
import unittest

path = pathlib.Path(__file__).parents[1] / "plan-guard.py"
spec = importlib.util.spec_from_file_location("plan_guard", path)
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)


def item(address, actions, before=None, after=None, unknown=None, mode="managed"):
    kind, name = address.split("[")[0].split(".")
    return {"address": address, "type": kind, "name": name, "mode": mode,
            "change": {"actions": actions, "before": before, "after": after, "after_unknown": unknown or {}}}


def verdict(*items):
    return guard.judge({"resource_changes": list(items)})[0]


NEW_CODE = item("aws_lambda_function.api", ["update"], {"source_code_hash": "a", "timeout": 28, "role": "r"},
                {"source_code_hash": "b", "timeout": 28, "role": "r"}, {"last_modified": True, "environment": [{"variables": {}}], "tags_all": {}})


class Guard(unittest.TestCase):
    def test_nothing(self):
        self.assertEqual(verdict(), "none")
        self.assertEqual(verdict(item("aws_s3_bucket.site", ["no-op"]),
                                 item("aws_iam_policy_document.site", ["read"], mode="data")), "none")

    def test_ordinary_release(self):
        self.assertEqual(verdict(NEW_CODE, item('aws_s3_object.site["index.html"]', ["update"]),
                                 item('aws_s3_object.site["assets/a.js"]', ["create"]),
                                 item('aws_s3_object.site["assets/b.js"]', ["delete"])), "deploy")

    def test_everything_else_needs_a_person(self):
        settings = item("aws_lambda_function.api", ["update"], {"source_code_hash": "a", "timeout": 28},
                        {"source_code_hash": "b", "timeout": 900})
        hidden = item("aws_lambda_function.api", ["update"], {"source_code_hash": "a"}, {"source_code_hash": "b"},
                      {"environment": [{"variables": True}]})
        for change in (settings, hidden, item("aws_lambda_function.api", ["delete", "create"]),
                       item("aws_lambda_function.other", ["update"], {"source_code_hash": "a"}, {"source_code_hash": "b"}),
                       item("aws_iam_role_policy.api", ["update"]), item("aws_dynamodb_table.clinic", ["delete"]),
                       item('aws_s3_object.sample["xray.pdf"]', ["update"])):
            self.assertEqual(verdict(NEW_CODE, change), "manual", change["address"])


if __name__ == "__main__":
    unittest.main()
