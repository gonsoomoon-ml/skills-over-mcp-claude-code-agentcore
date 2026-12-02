"""Agent Registry 에 Runtime 주소를 올린다 — registry 와 레코드가 없으면 만들고, 주소가 바뀌었으면 레코드를 새로 만든다.

레코드는 손으로 적는다(주소로 동기화하지 않는다) → Registry 는 Runtime 을 부르지 않는다.
"""
import json
import time

import boto3

from common import RECORD, REGION, REGISTRY, load_state, runtime_url, save_state

state = load_state()
cp = boto3.client("agent-registry-control", region_name=REGION)  # 만들고 고치는 쪽(관리용)
dp = boto3.client("agent-registry", region_name=REGION)          # 찾는 쪽(검색용)
url = runtime_url(state["arn"])


def pages(call, key, **kw):
    token = None
    while True:
        out = call(**kw, **({"nextToken": token} if token else {}))
        yield from out.get(key, [])
        token = out.get("nextToken")
        if not token:
            return


def wait(read, done, label):
    """read() 가 돌려준 status 가 done 안에 들 때까지 기다린다(최대 5분)."""
    for _ in range(60):
        out = read()
        if out["status"] in done:
            break
        time.sleep(5)
    print(label, out["status"], out.get("statusReason", ""))
    return out


# ① registry — 검색은 IAM 인증으로 받고, 제출한 레코드는 자동 승인한다(혼자 쓰므로 검토자가 없다)
reg = next((r["registryArn"] for r in pages(cp.list_registries, "registries") if r["name"] == REGISTRY), None)
if reg is None:
    reg = cp.create_registry(
        name=REGISTRY,
        description="Agents, MCP servers and skills of the daily AI briefing project",
        discoveryConfiguration={"authorizerType": "AWS_IAM"},
        approvalConfiguration={"autoApprovalRules": ["APPROVE_ALL"]},
    )["registryArn"]
save_state(registry=reg)
wait(lambda: cp.get_registry(registryId=reg), ("READY", "CREATE_FAILED"), "① registry")

# ② 레코드 — 이미 같은 주소로 승인돼 있으면 그대로 둔다. 주소가 다르면 지우고 새로 만든다
old = next((r for r in pages(cp.list_registry_records, "registryRecords", registryId=reg) if r["name"] == RECORD), None)
if old:
    full = cp.get_registry_record(registryId=reg, recordId=old["recordArn"])
    same = json.loads(full["descriptors"]["mcpServer"]["data"]).get("remotes", [{}])[0].get("url") == url
    if same and full["status"] == "APPROVED":
        save_state(record=old["recordArn"])
        print("② record already up to date")
        raise SystemExit(0)
    cp.delete_registry_record(registryId=reg, recordId=old["recordArn"])
    for _ in range(24):  # 지워질 때까지 기다린다 — 같은 이름으로 바로 만들면 충돌한다
        if not any(r["name"] == RECORD for r in pages(cp.list_registry_records, "registryRecords", registryId=reg)):
            break
        time.sleep(5)
    print("② old record deleted")

# MCP 서버 정의(server.json 형식). Runtime 주소는 remotes 에 적는다
server_json = {
    "name": "briefing/briefing-search",
    "description": "Search articles delivered in the daily AI briefing by keyword. Serves the article-search skill.",
    "version": "1.0.0",
    "remotes": [{"type": "streamable-http", "url": url}],
}
rec = cp.create_registry_record(
    registryId=reg,
    name=RECORD,
    displayName="Briefing Search MCP",
    description="MCP server on AgentCore Runtime (token auth). Tool search_articles: keyword search over the daily "
                "AI briefing ledger (headline, run date, verification decision, URL). Skill: article-search.",
    recordType="MCP",
    recordVersion="1.0.0",
    descriptors={"mcpServer": {"data": json.dumps(server_json), "dataSchemaVersion": "2025-12-11"}},
)["recordArn"]
save_state(record=rec)
read = lambda: cp.get_registry_record(registryId=reg, recordId=rec)  # noqa: E731
out = wait(read, ("DRAFT", "CREATE_FAILED"), "② record")
if out["status"] != "DRAFT":
    raise SystemExit("레코드가 만들어지지 않았다 — 위의 사유(형식 검증 오류일 수 있다)를 본다")

# ③ 승인 요청 — 자동 승인이라 곧 APPROVED 가 된다. 승인된 레코드만 검색에 나온다
cp.submit_registry_record_for_approval(registryId=reg, recordId=rec)
wait(read, ("APPROVED", "REJECTED"), "③ record")

# ④ 확인 — 검색으로 찾아 주소를 꺼내 넣은 주소와 비교한다
hits = []
for _ in range(12):  # 검색 색인에 오르기까지 잠깐 걸릴 수 있다
    hits = dp.search_discoverable_registry_records(registryIds=[reg], searchQuery="briefing article search")["registryRecords"]
    if hits:
        break
    time.sleep(10)
for h in hits:
    found = json.loads(h["descriptors"]["mcpServer"]["data"])["remotes"][0]["url"]
    print("④ found", h["name"], "| url matches:", found == url)
if not hits:
    print("④ 검색 결과가 없다")
