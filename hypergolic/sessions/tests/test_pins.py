
import pytest

from hypergolic.sessions.pins import validate_pins


def test_validate_pins_rejects_unknown_slots():
    with pytest.raises(ValueError, match="egress"):
        validate_pins({"egress": "x"})
    assert validate_pins(None) == {}
    assert validate_pins({"app": "a" * 40}) == {"app": "a" * 40}
    with pytest.raises(ValueError, match="pattern"):
        validate_pins({"app": "main"})
