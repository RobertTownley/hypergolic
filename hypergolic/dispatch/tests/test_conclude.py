
from hypergolic.dispatch.conclude import set_concluded_at
from hypergolic.dispatch.tests._conclude_helpers import (
    seed,
)
from hypergolic.sessions import session_rows


def testset_concluded_at_writes_to_db():
    seed()
    result = set_concluded_at("s1")
    assert result.tzinfo is not None
    assert session_rows.fetch_one("s1").concluded_at == result
