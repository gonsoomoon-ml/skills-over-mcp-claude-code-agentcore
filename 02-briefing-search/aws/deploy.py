"""briefing-search 를 AgentCore Runtime 에 올린다 — 처음이면 만들고, 이미 있으면 고친다(같은 명령을 다시 돌려도 된다).

먼저 돌릴 것: build_zip.py(zip 만들기) → cognito_setup.py(토큰 발급처).
하는 일: ① zip 을 S3 에 올린다 ② 실행 역할과 최소 권한 ③ Runtime 만들기/고치기 ④ 로그 보존 기간.
"""
import json
import time

import boto3

from common import (ACCOUNT, BUCKET, KEY, LEDGER_TABLE, LOG_RETENTION_DAYS, NAME, POLICY, REGION, ROLE, SOURCE_TABLE,
                    ZIP, load_state, save_state)

state = load_state()
missing = [k for k in ("discovery_url", "client_id", "ledger_user_id") if not state.get(k)]
if missing:
    raise SystemExit(f"state.json 에 값이 없다: {missing} — cognito_setup.py 를 먼저 돌리고 ledger_user_id 를 넣는다")

s3 = boto3.client("s3", region_name=REGION)
iam = boto3.client("iam")
ctl = boto3.client("bedrock-agentcore-control", region_name=REGION)
logs = boto3.client("logs", region_name=REGION)

# ① zip 업로드
s3.upload_file(str(ZIP), BUCKET, KEY, ExtraArgs={"ExpectedBucketOwner": ACCOUNT})
print(f"① uploaded {KEY} ({ZIP.stat().st_size / 1e6:.1f} MB)")

# ② 실행 역할 — Runtime 이 쓰는 권한. 필요한 것만 준다(최소 권한)
trust = {"Version": "2012-10-17", "Statement": [{
    "Effect": "Allow", "Principal": {"Service": "bedrock-agentcore.amazonaws.com"}, "Action": "sts:AssumeRole",
    "Condition": {"StringEquals": {"aws:SourceAccount": ACCOUNT},
                  "ArnLike": {"aws:SourceArn": f"arn:aws:bedrock-agentcore:{REGION}:{ACCOUNT}:*"}}}]}
log_group = f"arn:aws:logs:{REGION}:{ACCOUNT}:log-group:/aws/bedrock-agentcore/runtimes/*"
table = f"arn:aws:dynamodb:{REGION}:{ACCOUNT}:table"
policy = {"Version": "2012-10-17", "Statement": [
    {"Sid": "WriteOwnLogs", "Effect": "Allow", "Action": ["logs:DescribeLogStreams", "logs:CreateLogGroup"], "Resource": [log_group]},
    {"Sid": "FindLogGroups", "Effect": "Allow", "Action": ["logs:DescribeLogGroups"], "Resource": [f"arn:aws:logs:{REGION}:{ACCOUNT}:log-group:*"]},
    {"Sid": "WriteLogEvents", "Effect": "Allow", "Action": ["logs:CreateLogStream", "logs:PutLogEvents"], "Resource": [f"{log_group}:log-stream:*"]},
    {"Sid": "ReadOwnCodeZip", "Effect": "Allow", "Action": ["s3:GetObject"], "Resource": [f"arn:aws:s3:::{BUCKET}/{KEY}"]},
    # 원장: 조회(Query)만, 그리고 파티션 키가 이 사용자인 행만 — 다른 사용자의 원장은 읽지 못한다
    {"Sid": "QueryOnlyThisUsersLedgerRows", "Effect": "Allow", "Action": ["dynamodb:Query"],
     "Resource": [f"{table}/{LEDGER_TABLE}"],
     "Condition": {"ForAllValues:StringEquals": {"dynamodb:LeadingKeys": [state["ledger_user_id"]]}}},
    # 원문 저장소: 주소와 제목 칸만 — 본문(text) 칸을 요청하면 거절된다
    {"Sid": "ReadOnlyArticleUrlAndTitle", "Effect": "Allow", "Action": ["dynamodb:BatchGetItem"],
     "Resource": [f"{table}/{SOURCE_TABLE}"],
     "Condition": {"ForAllValues:StringEquals": {"dynamodb:Attributes": ["source_id", "url", "title"]},
                   "StringEqualsIfExists": {"dynamodb:Select": "SPECIFIC_ATTRIBUTES"}}},
]}
try:
    role_arn = iam.create_role(RoleName=ROLE, AssumeRolePolicyDocument=json.dumps(trust),
                               Description="briefing-search MCP server on AgentCore Runtime: read-only ledger search")["Role"]["Arn"]
    created_role = True
except iam.exceptions.EntityAlreadyExistsException:
    role_arn = iam.get_role(RoleName=ROLE)["Role"]["Arn"]
    created_role = False
iam.put_role_policy(RoleName=ROLE, PolicyName=POLICY, PolicyDocument=json.dumps(policy))
print(f"② role {ROLE} ({'created' if created_role else 'updated'})")
if created_role:
    time.sleep(12)  # IAM 전파 대기 — 바로 쓰면 Runtime 이 역할을 못 찾는다

# ③ Runtime — 이름으로 찾아 있으면 고치고(새 버전) 없으면 만든다
settings = dict(
    agentRuntimeArtifact={"codeConfiguration": {
        "code": {"s3": {"bucket": BUCKET, "prefix": KEY}},
        "runtime": "PYTHON_3_12",
        "entryPoint": ["main.py"],
    }},
    networkConfiguration={"networkMode": "PUBLIC"},
    protocolConfiguration={"serverProtocol": "MCP"},
    roleArn=role_arn,
    authorizerConfiguration={"customJWTAuthorizer": {
        "discoveryUrl": state["discovery_url"],   # 토큰 검증에 쓸 공개 키를 가져올 곳
        "allowedClients": [state["client_id"]],   # 이 앱 클라이언트가 발급받은 토큰만 받는다
    }},
    # 호출이 끊기고 60초 뒤 세션 종료 · 세션은 길어도 15분(닫힌 Claude Code 의 연결이 과금을 끌고 가는 것을 막는 상한)
    lifecycleConfiguration={"idleRuntimeSessionTimeout": 60, "maxLifetime": 900},
    environmentVariables={
        "LEDGER_USER_ID": state["ledger_user_id"],
        "LEDGER_TABLE": LEDGER_TABLE,
        "SOURCE_TABLE": SOURCE_TABLE,
        "BRIEFING_REGION": REGION,
    },
)
existing = None
token = None
while existing is None:
    page = ctl.list_agent_runtimes(**({"nextToken": token} if token else {}))
    existing = next((r for r in page["agentRuntimes"] if r["agentRuntimeName"] == NAME), None)
    token = page.get("nextToken")
    if not token:
        break
if existing:
    resp = ctl.update_agent_runtime(agentRuntimeId=existing["agentRuntimeId"], **settings)
else:
    resp = ctl.create_agent_runtime(agentRuntimeName=NAME, **settings)
rt_id = resp["agentRuntimeId"]
save_state(arn=resp["agentRuntimeArn"], id=rt_id, role=ROLE)
print(f"③ runtime {rt_id} ({'updating' if existing else 'creating'})")

for _ in range(60):  # READY 까지 기다린다(최대 10분)
    st = ctl.get_agent_runtime(agentRuntimeId=rt_id)
    if st["status"] in ("READY", "CREATE_FAILED", "UPDATE_FAILED"):
        break
    time.sleep(10)
print("   status:", st["status"], "| version", st["agentRuntimeVersion"], st.get("failureReason", ""))
if st["status"] != "READY":
    raise SystemExit(1)

# ④ 로그 보존 — 기본은 무기한이라 기간을 정해 둔다
group = f"/aws/bedrock-agentcore/runtimes/{rt_id}-DEFAULT"
try:
    logs.create_log_group(logGroupName=group)
except logs.exceptions.ResourceAlreadyExistsException:
    pass
logs.put_retention_policy(logGroupName=group, retentionInDays=LOG_RETENTION_DAYS)
print(f"④ log retention {LOG_RETENTION_DAYS} days")
