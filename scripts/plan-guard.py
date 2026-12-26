#!/usr/bin/env python3
"""Reads `terraform show -json` and decides whether a robot may apply it.

Ordinary releases change the website's files and the functions' code. Everything else, such as
permissions, the database or sign-in, is left to a person with their own login.
"""

import json
import os
import sys

FUNCTIONS = {"aws_lambda_function.api", "aws_lambda_function.reset", "aws_lambda_function.worker"}
CODE = {"source_code_hash", "source_code_size", "code_sha256", "last_modified", "version", "qualified_arn",
        "qualified_invoke_arn"}


def unsure(value) -> bool:
    """Terraform marks what it cannot know yet with true, at any depth."""
    if isinstance(value, dict):
        return any(map(unsure, value.values()))
    if isinstance(value, list):
        return any(map(unsure, value))
    return value is True


def changed(change: dict) -> set[str]:
    before, after = change.get("before") or {}, change.get("after") or {}
    unknown = {key for key, value in (change.get("after_unknown") or {}).items() if unsure(value)}
    return {key for key in before.keys() | after.keys() if before.get(key) != after.get(key)} | unknown


def safe(item: dict) -> bool:
    if item["type"] == "aws_s3_object" and item["name"] == "site":
        return True
    actions = item["change"]["actions"]
    return item["address"] in FUNCTIONS and actions == ["update"] and changed(item["change"]) <= CODE


def judge(plan: dict) -> tuple[str, list[tuple[str, str, bool]]]:
    found = [(item["address"], "+".join(item["change"]["actions"]), safe(item))
             for item in plan.get("resource_changes", [])
             if item.get("mode") == "managed" and item["change"]["actions"] not in (["no-op"], ["read"])]
    if not found:
        return "none", found
    return ("deploy" if all(ok for *_, ok in found) else "manual"), found


def main() -> int:
    verdict, found = judge(json.load(sys.stdin))
    expect_none = "--expect-none" in sys.argv
    title = {"none": "Nothing to change", "deploy": "Ready for release", "manual": "Needs a person"}[verdict]
    if expect_none and found:
        title = "AWS differs from main"
    # Names only. Values may be private and these logs are public.
    lines = [f"### {title}", ""]
    if found:
        lines += ["| Resource | Change | Automatic |", "| --- | --- | --- |"]
        lines += [f"| `{address}` | {action} | {'yes' if ok else '**no**'} |" for address, action, ok in found]
    print("\n".join(lines))
    for name, text in (("GITHUB_STEP_SUMMARY", "\n".join(lines) + "\n"), ("GITHUB_OUTPUT", f"verdict={verdict}\n")):
        if os.environ.get(name):
            with open(os.environ[name], "a") as file:
                file.write(text)
    if expect_none:
        return 1 if found else 0
    if verdict == "manual":
        print("\nApply this change from your own computer, with `terraform plan` and `terraform apply`.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
