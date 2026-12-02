"""브리핑 원장 읽기 — DynamoDB 두 테이블을 **읽기 전용**으로 조회한다.

- briefing-ledger       사용자별 발송 기록(PK=user_id, SK=run_date#source_id): 헤드라인 · 발송일 · 검증 결정
- briefing-source-store 기사 원문 저장소(PK=source_id): 여기서는 주소와 제목 칸만 읽는다(본문 칸은 IAM 으로도 막혀 있다)

같은 microVM 안에서는 읽은 것을 기억해 다시 읽지 않는다.
- 원장: 5분 동안 기억한다(매일 새 기록이 쌓이므로 오래 두지 않는다).
- 기사 주소·제목: 계속 기억한다(원문 저장소의 항목은 한 번 쓰이면 바뀌지 않는다).
"""
from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor

import boto3
from botocore.config import Config

BATCH = 100       # BatchGetItem 한 번의 상한
MAX_ROUNDS = 5    # 처리되지 않은 키(UnprocessedKeys)를 다시 요청하는 횟수


class LedgerReader:
    def __init__(self, *, user_id: str, ledger_table: str, source_table: str, region: str,
                 ttl_seconds: float = 300, resource=None, clock=time.monotonic) -> None:
        self._user = user_id
        self._source_table = source_table
        self._ttl = ttl_seconds
        self._clock = clock
        # 느린 호출이 요청을 붙잡지 않게 시간 제한을 걸고, 일시 오류는 SDK 가 다시 시도한다
        self._ddb = resource or boto3.resource("dynamodb", region_name=region, config=Config(
            connect_timeout=3, read_timeout=5, retries={"max_attempts": 4, "mode": "standard"}))
        self._ledger = self._ddb.Table(ledger_table)
        self._lock = threading.Lock()
        self._cache: tuple[float, str, list[dict]] | None = None   # (읽은 시각, since_date, 항목들)
        self._meta: dict[str, dict] = {}

    def entries(self, since_date: str) -> list[dict]:
        """since_date(YYYY-MM-DD) 이후의 원장 항목. 기억해 둔 범위 안이면 DynamoDB 를 다시 읽지 않는다."""
        with self._lock:
            c = self._cache
            if c and self._clock() - c[0] < self._ttl and c[1] <= since_date:
                return [e for e in c[2] if e["run_date"] >= since_date]
            items = self._query(since_date)
            self._cache = (self._clock(), since_date, items)
            return list(items)

    def _query(self, since_date: str) -> list[dict]:
        kw = {
            # "2026-11-01" <= "2026-11-01#…" 이므로 날짜 앞부분으로 그날 이후를 범위 질의한다
            "KeyConditionExpression": "#u = :u AND #s >= :since",
            "ProjectionExpression": "#r, #i, #d, #h",
            "ExpressionAttributeNames": {"#u": "user_id", "#s": "sk", "#r": "run_date", "#i": "source_id",
                                         "#d": "decision", "#h": "headline"},
            "ExpressionAttributeValues": {":u": self._user, ":since": since_date},
        }
        items: list[dict] = []
        while True:  # 끝 쪽까지 읽는다 — 첫 쪽(1MB)만 읽으면 조용히 잘린다
            resp = self._ledger.query(**kw)
            items.extend(resp.get("Items", []))
            if "LastEvaluatedKey" not in resp:
                break
            kw["ExclusiveStartKey"] = resp["LastEvaluatedKey"]
        return [{"run_date": it.get("run_date", ""), "source_id": it.get("source_id", ""),
                 "decision": it.get("decision", ""), "headline": it.get("headline", "")} for it in items]

    def source_meta(self, source_ids) -> dict[str, dict]:
        """source_id → {"url", "title"}. 처음 보는 것만 원문 저장소에서 읽는다."""
        wanted = list(dict.fromkeys(source_ids))
        with self._lock:
            missing = [s for s in wanted if s not in self._meta]
        chunks = [missing[i:i + BATCH] for i in range(0, len(missing), BATCH)]
        if chunks:
            with ThreadPoolExecutor(max_workers=min(8, len(chunks))) as pool:
                fetched = list(pool.map(self._batch_get, chunks))
            with self._lock:
                for part in fetched:
                    self._meta.update(part)
                for s in missing:  # 저장소에 없는 기사도 기억해 두어 다시 묻지 않는다
                    self._meta.setdefault(s, {})
        with self._lock:
            return {s: self._meta[s] for s in wanted}

    def _batch_get(self, ids: list[str]) -> dict[str, dict]:
        request = {self._source_table: {
            "Keys": [{"source_id": s} for s in ids],
            "ProjectionExpression": "#i, #u, #t",   # 본문(text) 칸은 요청하지 않는다
            "ExpressionAttributeNames": {"#i": "source_id", "#u": "url", "#t": "title"},
        }}
        out: dict[str, dict] = {}
        for attempt in range(MAX_ROUNDS):
            resp = self._ddb.batch_get_item(RequestItems=request)
            for it in resp.get("Responses", {}).get(self._source_table, []):
                out[it["source_id"]] = {"url": it.get("url", ""), "title": it.get("title", "")}
            request = resp.get("UnprocessedKeys") or {}
            if not request:
                break
            time.sleep(0.1 * 2 ** attempt)  # 처리량 제한에 걸린 키는 조금 쉬었다가 다시 요청한다
        return out
