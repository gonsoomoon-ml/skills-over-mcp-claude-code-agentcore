# /// script
# requires-python = ">=3.10"
# dependencies = ["fastmcp==4.2.6"]
# ///
"""Skills over MCP 로컬 예제 — 스킬 1개(article-search)와 도구 1개(search_articles)를 내보내는 MCP 서버.

예제용으로 지어낸 기사 6건을 키워드로 찾는다. AWS 계정이 필요 없다.
실행: uv run server.py   →  http://127.0.0.1:8000/mcp
"""
import time
from pathlib import Path

from fastmcp import FastMCP
from fastmcp.skills.provider import SkillsDirectoryProvider
from starlette.middleware import Middleware

# (발송일, 헤드라인, 주소) — 예제용으로 지어낸 기사다
ARTICLES = [
    ("2026-11-28", "Deploying an MCP server to AgentCore Runtime", "https://example.com/en/mcp-server-on-agentcore-runtime"),
    ("2026-11-27", "AgentCore 런타임에서 세션이 끝나는 시점", "https://example.com/ko/agentcore-session-lifetime"),
    ("2026-11-25", "AgentCore Runtime cold starts, measured", "https://example.com/en/agentcore-runtime-cold-starts"),
    ("2026-11-24", "Building AgentCore agents with Claude Code", "https://example.com/en/agentcore-agents-with-claude-code"),
    ("2026-11-21", "Claude Code 스킬 작성 요령", "https://example.com/ko/claude-code-skill-tips"),
    ("2026-11-19", "에이전트 메모리 설계 패턴", "https://example.com/ko/agent-memory-patterns"),
]

mcp = FastMCP("briefing")
mcp.add_provider(SkillsDirectoryProvider(Path(__file__).parent / "skills"))  # skills/ 폴더의 스킬을 내보낸다


@mcp.tool
def search_articles(keywords: str) -> list[dict]:
    """Search delivered briefing articles, newest first. Every word in `keywords` must appear in the headline or URL."""
    words = keywords.lower().split()
    return [{"run_date": day, "headline": title, "url": url} for day, title, url in ARTICLES
            if all(w in f"{title} {url}".lower() for w in words)]


class RequestLog:
    """요청이 도착할 때마다 이름을 한 줄 찍는다 — MCP 클라이언트가 보내는 Mcp-Method · Mcp-Name 헤더를 읽는다."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        headers = dict(scope.get("headers", []))
        method = headers.get(b"mcp-method", b"").decode()
        if method:
            print(f"{time.strftime('%H:%M:%S')}  {method:<24} {headers.get(b'mcp-name', b'').decode()}", flush=True)
        await self.app(scope, receive, send)


if __name__ == "__main__":
    mcp.run(transport="http", host="127.0.0.1", port=8000, path="/mcp", stateless_http=True,
            middleware=[Middleware(RequestLog)], uvicorn_config={"access_log": False}, show_banner=False)
