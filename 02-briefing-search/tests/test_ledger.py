"""원장 읽기(ledger.py) 테스트 — 가짜 DynamoDB 로 쪽 넘기기 · 기억(cache) · 재요청을 확인한다(AWS 호출 없음)."""
from ledger import LedgerReader

LEDGER = [
    {"user_id": "me", "sk": f"2026-11-{d:02d}#s{d}", "run_date": f"2026-11-{d:02d}", "source_id": f"s{d}",
     "decision": "PUBLISH", "headline": f"headline {d}"} for d in range(1, 8)
] + [{"user_id": "other", "sk": "2026-11-05#x", "run_date": "2026-11-05", "source_id": "x", "decision": "PUBLISH", "headline": "not mine"}]


class FakeTable:
    """Query 를 2건씩 끊어 돌려준다 — 쪽 넘기기(LastEvaluatedKey)를 타게 하려고."""

    def __init__(self, items):
        self.items, self.queries = items, 0

    def query(self, **kw):
        if "ExclusiveStartKey" not in kw:
            self.queries += 1
        values = kw["ExpressionAttributeValues"]
        rows = [i for i in self.items if i["user_id"] == values[":u"] and i["sk"] >= values[":since"]]
        start = kw.get("ExclusiveStartKey", 0)
        resp = {"Items": rows[start:start + 2]}
        if start + 2 < len(rows):
            resp["LastEvaluatedKey"] = start + 2
        return resp


class FakeDdb:
    def __init__(self, sources, hold_back=0):
        self.table = FakeTable(LEDGER)
        self.sources, self.hold_back, self.requested = sources, hold_back, []

    def Table(self, name):
        return self.table

    def batch_get_item(self, RequestItems):
        (table, req), = RequestItems.items()
        assert set(req["ExpressionAttributeNames"].values()) == {"source_id", "url", "title"}  # 본문(text)은 요청하지 않는다
        keys = [k["source_id"] for k in req["Keys"]]
        self.requested.append(keys)
        served, held = keys, []
        if self.hold_back:  # 처음 한 번은 일부를 '처리 못 함'으로 돌려준다
            served, held = keys[:-self.hold_back], keys[-self.hold_back:]
            self.hold_back = 0
        resp = {"Responses": {table: [{"source_id": k, **self.sources[k]} for k in served if k in self.sources]}}
        if held:
            resp["UnprocessedKeys"] = {table: {**req, "Keys": [{"source_id": k} for k in held]}}
        return resp


def make(ddb, clock=lambda: 0.0):
    return LedgerReader(user_id="me", ledger_table="L", source_table="S", region="x", ttl_seconds=300, resource=ddb, clock=clock)


def test_reads_all_pages_and_only_my_rows():
    entries = make(FakeDdb({})).entries("2026-11-01")
    assert [e["source_id"] for e in entries] == [f"s{d}" for d in range(1, 8)]
    assert set(entries[0]) == {"run_date", "source_id", "decision", "headline"}


def test_since_date_is_respected():
    assert [e["run_date"] for e in make(FakeDdb({})).entries("2026-11-06")] == ["2026-11-06", "2026-11-07"]


def test_narrower_range_is_served_from_memory():
    ddb = FakeDdb({})
    reader = make(ddb)
    reader.entries("2026-11-01")
    assert len(reader.entries("2026-11-05")) == 3
    assert ddb.table.queries == 1


def test_wider_range_reads_again():
    ddb = FakeDdb({})
    reader = make(ddb)
    reader.entries("2026-11-05")
    assert len(reader.entries("2026-11-01")) == 7
    assert ddb.table.queries == 2


def test_memory_expires_after_ttl():
    now = [0.0]
    ddb = FakeDdb({})
    reader = make(ddb, clock=lambda: now[0])
    reader.entries("2026-11-01")
    now[0] = 299.0
    reader.entries("2026-11-01")
    assert ddb.table.queries == 1
    now[0] = 301.0
    reader.entries("2026-11-01")
    assert ddb.table.queries == 2


def test_source_meta_is_fetched_once_and_missing_ids_are_remembered():
    ddb = FakeDdb({"s1": {"url": "https://a.example/1", "title": "one"}})
    reader = make(ddb)
    assert reader.source_meta(["s1", "s2", "s1"]) == {"s1": {"url": "https://a.example/1", "title": "one"}, "s2": {}}
    reader.source_meta(["s1", "s2"])
    assert ddb.requested == [["s1", "s2"]]


def test_source_meta_splits_into_batches_of_100():
    sources = {f"k{i}": {"url": f"https://a.example/{i}", "title": str(i)} for i in range(250)}
    ddb = FakeDdb(sources)
    assert len(make(ddb).source_meta(list(sources))) == 250
    assert sorted(len(b) for b in ddb.requested) == [50, 100, 100]


def test_unprocessed_keys_are_requested_again():
    sources = {"s1": {"url": "u1", "title": "t1"}, "s2": {"url": "u2", "title": "t2"}, "s3": {"url": "u3", "title": "t3"}}
    ddb = FakeDdb(sources, hold_back=2)
    assert make(ddb).source_meta(["s1", "s2", "s3"]) == sources
    assert ddb.requested == [["s1", "s2", "s3"], ["s2", "s3"]]
