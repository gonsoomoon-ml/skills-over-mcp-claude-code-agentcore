"""배포된 서버를 Claude Code 와 같은 조건으로 불러 보는 점검 — 배포할 때마다 돌린다.

headers_helper 로 헤더를 얻고(AWS 자격증명 없이) Runtime 에 MCP 요청 5건을 보낸다.
하나라도 기대와 다르면 실패로 끝낸다.  사용: python3 check_live.py ["키워드"]
"""
import json
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import quote

HELPER = Path(__file__).parent / "headers_helper.py"
STATE = Path.home() / ".config" / "briefing-search" / "state.json"
REGION = "us-east-1"
KEYWORDS = sys.argv[1] if len(sys.argv) > 1 else "claude code"
META = {
    "io.modelcontextprotocol/protocolVersion": "2026-07-28",
    "io.modelcontextprotocol/clientInfo": {"name": "check_live", "version": "1.0"},
    "io.modelcontextprotocol/clientCapabilities": {"extensions": {"io.modelcontextprotocol/skills": {}}},
}

t0 = time.time()
out = subprocess.run([sys.executable, str(HELPER)], capture_output=True, text=True, timeout=10)  # Claude Code 의 제한 = 10초
if out.returncode:
    raise SystemExit(f"helper failed: {out.stderr.strip()}")
headers = json.loads(out.stdout)  # 요청 5건이 같은 헤더(같은 세션 ID)를 쓴다 → microVM 하나
print(f"helper {time.time() - t0:.1f}s")

arn = json.loads(STATE.read_text())["arn"]
url = f"https://bedrock-agentcore.{REGION}.amazonaws.com/runtimes/{quote(arn, safe='')}/invocations?qualifier=DEFAULT"
failures = []


def call(i: int, method: str, params: dict, name: str | None = None) -> dict:
    extra = {"Mcp-Name": name} if name else {}
    req = urllib.request.Request(url, method="POST", headers={
        **headers, **extra, "Content-Type": "application/json", "Accept": "application/json, text/event-stream",
        "MCP-Protocol-Version": "2026-07-28", "Mcp-Method": method,
    }, data=json.dumps({"jsonrpc": "2.0", "id": i, "method": method, "params": {**params, "_meta": META}}).encode())
    started = time.time()
    try:
        with urllib.request.urlopen(req, timeout=120) as r:  # 첫 호출은 microVM 이 뜨느라 느릴 수 있다
            raw = r.read().decode("utf-8", "replace").strip()
    except urllib.error.HTTPError as e:
        raise SystemExit(f"{method} FAILED http {e.code} {e.read().decode('utf-8', 'replace')[:300]}")
    if not raw.startswith("{"):  # 응답이 SSE(event-stream)면 data: 줄에서 꺼낸다
        raw = [line[5:].strip() for line in raw.splitlines() if line.startswith("data:")][-1]
    body = json.loads(raw)
    body["_ms"] = round((time.time() - started) * 1000)
    return body


def check(label: str, ok: bool, detail: str = "") -> None:
    print(f"{'ok  ' if ok else 'FAIL'} {label} {detail}")
    if not ok:
        failures.append(label)


r = call(1, "skills/list", {})
check("skills/list returns article-search", [s["frontmatter"]["name"] for s in r["result"]["skills"]] == ["article-search"], f"({r['_ms']} ms)")

r = call(2, "tools/list", {})
tool = r["result"]["tools"][0]
check("tools/list returns search_articles with its parameters",
      tool["name"] == "search_articles" and set(tool["inputSchema"]["properties"]) == {"keywords", "days", "limit", "offset"})

r = call(3, "tools/call", {"name": "search_articles", "arguments": {"keywords": KEYWORDS, "days": 90, "limit": 5}}, "search_articles")
data = r["result"].get("structuredContent") or {}
items = data.get("items", [])
check(f"search '{KEYWORDS}' (90 days) finds real articles", data.get("total", 0) > 0 and len(items) > 0,
      f"total={data.get('total')} returned={data.get('returned')} has_more={data.get('has_more')} ({r['_ms']} ms)")
check("every item has headline, UTC date, decision, url and source",
      all(i["headline"] and re.fullmatch(r"\d{4}-\d{2}-\d{2}", i["run_date"]) and i["decision"] in ("PUBLISH", "QUARANTINE")
          and i["url"].startswith("http") and i["source"] for i in items))
check("newest first", [i["run_date"] for i in items] == sorted((i["run_date"] for i in items), reverse=True))
for i in items[:3]:
    print("     ", i["run_date"], i["decision"], i["source"], "|", i["headline"][:64])

r = call(4, "tools/call", {"name": "search_articles", "arguments": {"keywords": "zzqqxxnotaword"}}, "search_articles")
data = r["result"].get("structuredContent") or {}
check("no match gives total 0 and a hint", data.get("total") == 0 and bool(data.get("hint")), f"({r['_ms']} ms)")

r = call(5, "tools/call", {"name": "search_articles", "arguments": {"keywords": "   "}}, "search_articles")
check("blank keywords are rejected as a tool error", r.get("result", {}).get("isError") is True or "error" in r)

print("live check:", "PASSED" if not failures else f"FAILED {failures}")
raise SystemExit(1 if failures else 0)
