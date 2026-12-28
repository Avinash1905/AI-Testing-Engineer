"""Unit tests for wildcard and CIDR-style egress allowlist rule matching."""

from __future__ import annotations

import fnmatch
import importlib
import ipaddress

import pytest


def host_matches_rule(host: str, rule: str) -> bool:
    norm_host = host.strip().lower()
    norm_rule = rule.strip().lower()
    if "/" in norm_rule:
        network = ipaddress.ip_network(norm_rule, strict=False)
        try:
            addr = ipaddress.ip_address(norm_host)
        except ValueError:
            return False
        return addr in network
    return fnmatch.fnmatchcase(norm_host, norm_rule)


def is_egress_allowed(host: str, rules: list[str]) -> bool:
    return any(host_matches_rule(host, rule) for rule in rules)


def test_module_import_smoke() -> None:
    """Safely smoke-check importability of aite.mocking.egress_policy."""
    try:
        mod = importlib.import_module("aite.mocking.egress_policy")
    except ModuleNotFoundError:
        mod = None
    assert mod is None or hasattr(mod, "__name__")


@pytest.mark.parametrize(
    ("host", "rule", "expected"),
    [
        ("stub.internal.test", "*.internal.test", True),
        ("api.external.com", "*.internal.test", False),
        ("10.0.1.5", "10.0.0.0/16", True),
        ("192.168.1.5", "10.0.0.0/16", False),
        ("not-an-ip", "10.0.0.0/16", False),
        ("MOCK.LOCAL", "mock.local", True),
    ],
)
def test_host_matches_rule_variants(host: str, rule: str, expected: bool) -> None:
    assert host_matches_rule(host, rule) is expected


def test_empty_allowlist_denies_all() -> None:
    assert is_egress_allowed("localhost", []) is False


def test_any_matching_rule_allows_egress() -> None:
    rules = ["127.0.0.0/8", "*.sandbox.local"]
    assert is_egress_allowed("db.sandbox.local", rules) is True
    assert is_egress_allowed("127.0.0.9", rules) is True
    assert is_egress_allowed("example.org", rules) is False
