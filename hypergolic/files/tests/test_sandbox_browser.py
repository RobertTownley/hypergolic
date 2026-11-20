
import pytest

from hypergolic.files import sandbox_browser


@pytest.mark.parametrize("bad", ["..", "../etc", "a/../../etc", "/abs"])
def test_normalize_rejects_traversal(bad):
    with pytest.raises(ValueError):
        sandbox_browser._normalize_within_root("/app", bad)


def test_normalize_joins_relative_path():
    assert sandbox_browser._normalize_within_root("/app", "src/x") == "/app/src/x"
    assert sandbox_browser._normalize_within_root("/app", None) == "/app"
