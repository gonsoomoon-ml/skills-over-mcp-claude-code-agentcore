"""Claude Code 에 MCP 서버를 등록한다 — 주소는 Agent Registry 의 승인된 레코드에서 읽어 온다.

- 이 명령을 실행한 폴더(프로젝트)에서 연 세션에만 붙는다(local scope). 설정은 ~/.claude.json 의 그 프로젝트 항목에 저장된다.
- 토큰은 설정에 적지 않는다 — Claude Code 가 연결할 때마다 headers_helper.py 를 실행해 받아 온다.
- 주소는 등록할 때 한 번 읽어 설정에 적는다. Runtime 을 새로 만들어 주소가 바뀌면 이 스크립트를 다시 돌린다.
사용: 등록할 프로젝트 폴더에서 실행(boto3 1.44.15 이상).   해제는  claude mcp remove briefing --scope local
"""
import json
import subprocess
import sys
from pathlib import Path

import boto3

sys.path.insert(0, str(Path(__file__).parent.parent / "aws"))
from common import HELPER, RECORD, REGION, REGISTRY, SERVER, save_state  # noqa: E402

cp = boto3.client("agent-registry-control", region_name=REGION)
dp = boto3.client("agent-registry", region_name=REGION)  # 찾는 쪽 — 승인된 레코드만 보인다

# ① registry 를 이름으로 찾고, 그 안에서 레코드를 이름으로 정확히 고른다(검색 순위에 기대지 않는다)
registry = next((r["registryArn"] for r in cp.list_registries()["registries"] if r["name"] == REGISTRY), None)
if registry is None:
    raise SystemExit(f"registry '{REGISTRY}' 가 없다 — aws/registry_add.py 를 먼저 돌린다")
summary = next((r for r in dp.list_discoverable_registry_records(registryId=registry)["registryRecords"]
                if r["name"] == RECORD), None)
if summary is None:
    raise SystemExit(f"승인된 레코드 '{RECORD}' 가 없다 — 승인 전이거나 폐기된 레코드는 여기에 나오지 않는다")
record = dp.batch_get_discoverable_registry_record(
    entries=[{"registryId": registry, "recordIds": [summary["recordId"]]}])["registryRecords"][0]

# ② 읽은 값을 쓰기 전에 확인한다 — 승인 상태인가 · MCP 레코드인가 · 주소가 이 리전의 AgentCore Runtime 모양인가
url = json.loads(record["descriptors"]["mcpServer"]["data"])["remotes"][0]["url"]
expected = f"https://bedrock-agentcore.{REGION}.amazonaws.com/runtimes/"
if record["status"] != "APPROVED" or record["recordType"] != "MCP":
    raise SystemExit(f"레코드 상태가 맞지 않다: {record['status']} / {record['recordType']}")
if not (url.startswith(expected) and "/invocations" in url):
    raise SystemExit("레코드의 주소가 AgentCore Runtime 주소 모양이 아니다 — 등록하지 않는다")
print(f"found '{record['name']}' v{record['recordVersion']} ({record['status']}) in registry '{REGISTRY}'")

# ③ 등록 — 주소와 헤더 생성 명령만 적는다
config = {"type": "http", "url": url, "headersHelper": f"python3 {HELPER.resolve()}"}
subprocess.run(["claude", "mcp", "remove", SERVER, "--scope", "local"], capture_output=True)  # 다시 등록할 때를 위해 먼저 지운다
subprocess.run(["claude", "mcp", "add-json", SERVER, json.dumps(config), "--scope", "local"], check=True)
save_state(cc_project=str(Path.cwd()))  # cleanup.py 가 등록을 지울 때 쓴다
print("registered", SERVER, "in", Path.cwd())
