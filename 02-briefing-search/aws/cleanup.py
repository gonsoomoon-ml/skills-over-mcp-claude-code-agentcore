"""이 실험에서 만든 것을 모두 지운다.

순서: Registry 레코드 → registry → Runtime → 역할 → S3 객체 → Cognito 풀 → 로그 그룹 → Claude Code 등록 → 로컬 비밀 파일.
지울 대상은 state.json 의 ID 로 찾고, 그 파일이 없으면 이름(common.py)으로 찾는다 — 임시 폴더가 지워진 뒤에도 정리할 수 있다.
이미 없는 것은 건너뛴다 — 중간에 실패한 배포 뒤에도 그대로 돌릴 수 있다.
사용: python cleanup.py [--dry-run]   (--dry-run 은 지울 대상만 보여 주고 끝낸다)
"""
import subprocess
import sys
import time

import boto3
from botocore.exceptions import ClientError

from common import (BUCKET, CC_CONFIG, CONFIG_DIR, KEY, NAME, POLICY, POOL, RECORD, REGION, REGISTRY, ROLE, SERVER, STATE,
                    load_state)

reg = boto3.client("agent-registry-control", region_name=REGION)
ctl = boto3.client("bedrock-agentcore-control", region_name=REGION)
iam = boto3.client("iam")
s3 = boto3.client("s3", region_name=REGION)
idp = boto3.client("cognito-idp", region_name=REGION)
logs = boto3.client("logs", region_name=REGION)


def pages(call, key, **kw):
    """목록 API 를 끝까지 넘겨 가며 읽는다."""
    token = None
    while True:
        out = call(**kw, **({"nextToken": token} if token else {}))
        yield from out.get(key, [])
        token = out.get("nextToken")
        if not token:
            return


def by_name() -> dict:
    """이름이 정확히 같은 자원만 찾는다(다른 자원은 건드리지 않는다)."""
    found = {}
    for r in pages(ctl.list_agent_runtimes, "agentRuntimes"):
        if r["agentRuntimeName"] == NAME:
            found["id"] = r["agentRuntimeId"]
    for r in pages(reg.list_registries, "registries"):
        if r["name"] == REGISTRY:
            found["registry"] = r["registryArn"]
            for rec in pages(reg.list_registry_records, "registryRecords", registryId=r["registryArn"]):
                if rec["name"] == RECORD:
                    found["record"] = rec["recordArn"]
    for p in idp.list_user_pools(MaxResults=60).get("UserPools", []):
        if p["Name"] == POOL:
            found["pool_id"] = p["Id"]
    return found


named = by_name()
state = {**named, **load_state()}  # state.json 에 값이 있으면 그것을 우선한다
print("found by name:", sorted(named))
print("targets      :", {k: state[k].split("/")[-1] for k in ("id", "registry", "record", "pool_id") if state.get(k)})
if "--dry-run" in sys.argv:  # 무엇을 지울지만 보고 끝낸다
    raise SystemExit("dry run - nothing deleted")


def step(label, fn):
    try:
        fn()
        print("deleted", label)
    except ClientError as e:
        print("skip   ", label, "-", e.response["Error"].get("Code"))


if state.get("record"):
    step("registry record", lambda: reg.delete_registry_record(registryId=state["registry"], recordId=state["record"]))
    time.sleep(5)  # 레코드가 지워진 뒤에 registry 를 지운다
if state.get("registry"):
    step("registry", lambda: reg.delete_registry(registryId=state["registry"]))

if state.get("id"):
    step(f"runtime {state['id']}", lambda: ctl.delete_agent_runtime(agentRuntimeId=state["id"]))
    for _ in range(36):  # Runtime 이 완전히 사라질 때까지 기다린다(최대 3분)
        try:
            ctl.get_agent_runtime(agentRuntimeId=state["id"])
            time.sleep(5)
        except ClientError:
            break
step("role policy", lambda: iam.delete_role_policy(RoleName=ROLE, PolicyName=POLICY))
step(f"role {ROLE}", lambda: iam.delete_role(RoleName=ROLE))
step(f"s3://{BUCKET}/{KEY}", lambda: s3.delete_object(Bucket=BUCKET, Key=KEY))
if state.get("pool_id"):
    step(f"cognito pool {state['pool_id']}", lambda: idp.delete_user_pool(UserPoolId=state["pool_id"]))
if state.get("id"):
    # 로그 그룹은 Runtime 이 지워지는 동안 다시 생길 수 있어서 맨 뒤에 지운다
    step("log group", lambda: logs.delete_log_group(logGroupName=f"/aws/bedrock-agentcore/runtimes/{state['id']}-DEFAULT"))

if state.get("cc_project"):  # Claude Code 등록 해제 — 등록한 프로젝트 폴더에서 실행해야 지워진다
    subprocess.run(["claude", "mcp", "remove", SERVER, "--scope", "local"], cwd=state["cc_project"], capture_output=True)
    print("removed claude code registration in", state["cc_project"])
CC_CONFIG.unlink(missing_ok=True)  # (시험용) 토큰이 든 Claude Code 설정
STATE.unlink(missing_ok=True)      # 비밀번호가 든 상태 파일(저장소 밖)
if CONFIG_DIR.exists() and not any(CONFIG_DIR.iterdir()):
    CONFIG_DIR.rmdir()             # 비어 있으면 폴더도 지운다
print("local files removed")
