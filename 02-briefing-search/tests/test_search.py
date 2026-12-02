"""검색 로직(search.py) 테스트 — 가짜 원장으로 규칙을 하나씩 확인한다(AWS 호출 없음)."""
import pytest

import search as engine

ENTRIES = [
    {"run_date": "2026-11-25", "source_id": "a", "decision": "PUBLISH", "headline": "A practical guide to shipping with Claude Code"},
    {"run_date": "2026-11-22", "source_id": "b", "decision": "PUBLISH", "headline": "AgentCore CLI로 AI 에이전트 개발부터 배포까지"},
    {"run_date": "2026-11-23", "source_id": "c", "decision": "QUARANTINE", "headline": "skill-distill: Claude Code와 Codex의 성공 세션을 스킬로 다듬는 루프"},
    {"run_date": "2026-11-30", "source_id": "d", "decision": "PUBLISH", "headline": "Benchmarking MoE Training on Ironwood"},
    {"run_date": "2026-11-30", "source_id": "e", "decision": "PUBLISH", "headline": "AutoFA: Towards Targeted AI Improvement"},
]
META = {
    "a": {"url": "https://www.anthropic.com/engineering/shipping-with-claude-code", "title": "A practical guide to shipping with Claude Code"},
    "b": {"url": "https://aws.amazon.com/ko/blogs/tech/agentcore-cli/", "title": "AgentCore CLI 워크 플로우"},
    "c": {"url": "https://discuss.pytorch.kr/t/skill-distill/1234", "title": "skill-distill"},
    "d": {"url": "https://developers.googleblog.com/benchmarking-moe-training", "title": "Benchmarking MoE Training on Ironwood"},
    # "e" 는 원문 저장소에 없다
}


def heads(result):
    return [i["headline"] for i in result["items"]]


def test_every_word_must_match():
    assert engine.search(ENTRIES, META, "claude code")["total"] == 2
    assert engine.search(ENTRIES, META, "claude code shipping")["total"] == 1
    assert engine.search(ENTRIES, META, "claude gemini")["total"] == 0


def test_case_and_width_are_ignored():
    assert engine.search(ENTRIES, META, "CLAUDE Code")["total"] == 2
    assert engine.search(ENTRIES, META, "ｃｌａｕｄｅ")["total"] == 2  # 전각 문자


def test_korean_keywords():
    result = engine.search(ENTRIES, META, "에이전트")
    assert heads(result) == ["AgentCore CLI로 AI 에이전트 개발부터 배포까지"]


def test_publisher_matches_through_url():
    assert heads(engine.search(ENTRIES, META, "anthropic")) == ["A practical guide to shipping with Claude Code"]
    assert engine.search(ENTRIES, META, "googleblog")["items"][0]["source"] == "developers.googleblog.com"


def test_title_from_source_store_is_searched():
    assert heads(engine.search(ENTRIES, META, "워크 플로우")) == ["AgentCore CLI로 AI 에이전트 개발부터 배포까지"]


def test_english_word_matches_from_word_start_only():
    decoder = [{"run_date": "2026-11-29", "source_id": "z", "decision": "PUBLISH", "headline": "Anthropic rejects claims about Claude"}]
    meta = {"z": {"url": "https://the-decoder.com/anthropic-rejects-claims/", "title": ""}}
    assert engine.search(decoder, meta, "claude code")["total"] == 0   # decoder 의 'code' 에 걸리면 안 된다
    assert engine.search(decoder, meta, "decoder")["total"] == 1
    assert engine.search(ENTRIES, META, "agent")["total"] == 1          # AgentCore 는 낱말 앞부분이라 맞는다
    assert engine.search(ENTRIES, META, "code")["total"] == 2           # 'Code와' · 'Code' — 'Codex' 만 있는 글은 없다


def test_korean_word_matches_inside_compound():
    compound = [{"run_date": "2026-11-29", "source_id": "k", "decision": "PUBLISH", "headline": "멀티에이전트 평가 방법"}]
    assert engine.search(compound, {}, "에이전트")["total"] == 1


# 정렬·쪽 넘기기용 — 모든 헤드라인에 'ai' 가 들어 있다
MANY = [{"run_date": d, "source_id": s, "decision": "PUBLISH", "headline": h} for d, s, h in [
    ("2026-11-28", "m1", "AI one"), ("2026-11-30", "m2", "AI zebra"), ("2026-11-30", "m3", "AI apple"),
    ("2026-11-29", "m4", "AI four"), ("2026-11-27", "m5", "AI five"),
]]


def test_newest_first_then_headline():
    assert heads(engine.search(MANY, {}, "ai")) == ["AI apple", "AI zebra", "AI four", "AI one", "AI five"]


def test_result_fields_and_www_is_dropped():
    item = engine.search(ENTRIES, META, "shipping")["items"][0]
    assert item == {
        "headline": "A practical guide to shipping with Claude Code", "run_date": "2026-11-25", "decision": "PUBLISH",
        "url": "https://www.anthropic.com/engineering/shipping-with-claude-code", "source": "anthropic.com",
    }


def test_article_missing_from_source_store_still_returned():
    item = engine.search(ENTRIES, META, "autofa")["items"][0]
    assert (item["url"], item["source"]) == ("", "")


def test_repeated_article_keeps_first_delivery():
    repeated = ENTRIES + [{"run_date": "2026-11-28", "source_id": "a", "decision": "PUBLISH", "headline": "A practical guide to shipping with Claude Code"}]
    result = engine.search(repeated, META, "shipping")
    assert result["total"] == 1 and result["items"][0]["run_date"] == "2026-11-25"


def test_paging():
    first = engine.search(MANY, {}, "ai", limit=2)
    assert (first["total"], first["returned"], first["has_more"], first["offset"]) == (5, 2, True, 0)
    rest = engine.search(MANY, {}, "ai", limit=50, offset=2)
    assert (rest["total"], rest["returned"], rest["has_more"]) == (5, 3, False)
    assert heads(first) + heads(rest) == heads(engine.search(MANY, {}, "ai", limit=50))
    assert engine.search(MANY, {}, "ai", offset=99)["returned"] == 0


@pytest.mark.parametrize("kwargs", [{"limit": 0}, {"limit": engine.MAX_LIMIT + 1}, {"offset": -1}])
def test_bad_paging_is_rejected(kwargs):
    with pytest.raises(engine.QueryError):
        engine.search(ENTRIES, META, "claude", **kwargs)


@pytest.mark.parametrize("keywords", ["", "   ", "a b c d e f g h i"])
def test_bad_keywords_are_rejected(keywords):
    with pytest.raises(engine.QueryError):
        engine.search(ENTRIES, META, keywords)


def test_duplicate_words_count_once():
    assert engine.tokenize("Claude claude CLAUDE code") == ["claude", "code"]
