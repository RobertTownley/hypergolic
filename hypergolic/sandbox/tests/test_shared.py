"""Tests for the per-project persistent /shared dir + seeded starter CLI."""

from hypergolic.sandbox.shared import (
    _slug,
)


def test_slug_sanitizes_and_disambiguates():
    assert _slug("my-project_1").startswith("my-project_1-")
    assert _slug("a/b:c d").startswith("a-b-c-d-")
    # Distinct ids that sanitize to the same prefix get distinct slugs.
    assert _slug("a/b") != _slug("a-b")
    # An all-unsafe id still yields a stable, non-empty slug.
    assert _slug("///")
