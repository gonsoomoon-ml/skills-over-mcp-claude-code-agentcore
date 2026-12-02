"""실행 역할이 '필요한 것만' 할 수 있는지 IAM 정책 시뮬레이터로 확인한다(읽기 전용 — 실제 호출은 하지 않는다).

허용돼야 하는 것 2가지와 거절돼야 하는 것들을 표로 찍고, 하나라도 기대와 다르면 실패로 끝낸다.
"""
import boto3

from common import ACCOUNT, LEDGER_TABLE, REGION, ROLE, SOURCE_TABLE, load_state

state = load_state()
iam = boto3.client("iam")
role_arn = iam.get_role(RoleName=ROLE)["Role"]["Arn"]
ledger = f"arn:aws:dynamodb:{REGION}:{ACCOUNT}:table/{LEDGER_TABLE}"
source = f"arn:aws:dynamodb:{REGION}:{ACCOUNT}:table/{SOURCE_TABLE}"
me = state["ledger_user_id"]


def ctx(**kv):
    return [{"ContextKeyName": k.replace("_", ":", 1), "ContextKeyValues": v if isinstance(v, list) else [v],
             "ContextKeyType": "stringList" if isinstance(v, list) else "string"} for k, v in kv.items()]


url_title = ["source_id", "url", "title"]
CASES = [  # (기대, 설명, 동작, 자원, 조건 값)
    ("allowed", "query my ledger rows", "dynamodb:Query", ledger, ctx(dynamodb_LeadingKeys=[me])),
    ("denied", "query another user's ledger rows", "dynamodb:Query", ledger, ctx(dynamodb_LeadingKeys=["someone-else"])),
    ("denied", "scan the whole ledger", "dynamodb:Scan", ledger, []),
    ("denied", "write to the ledger", "dynamodb:PutItem", ledger, ctx(dynamodb_LeadingKeys=[me])),
    ("allowed", "read article url and title", "dynamodb:BatchGetItem", source,
     ctx(dynamodb_Attributes=url_title, dynamodb_Select="SPECIFIC_ATTRIBUTES")),
    ("denied", "read article body text", "dynamodb:BatchGetItem", source,
     ctx(dynamodb_Attributes=url_title + ["text"], dynamodb_Select="SPECIFIC_ATTRIBUTES")),
    ("denied", "read whole article items", "dynamodb:BatchGetItem", source, ctx(dynamodb_Select="ALL_ATTRIBUTES")),
    ("denied", "scan the article store", "dynamodb:Scan", source, []),
    ("denied", "read other briefing tables", "dynamodb:Query", f"arn:aws:dynamodb:{REGION}:{ACCOUNT}:table/briefing-users", []),
]

bad = 0
for expected, label, action, resource, context in CASES:
    kw = dict(PolicySourceArn=role_arn, ActionNames=[action], ResourceArns=[resource])
    if context:
        kw["ContextEntries"] = context
    decision = iam.simulate_principal_policy(**kw)["EvaluationResults"][0]["EvalDecision"]
    actual = "allowed" if decision == "allowed" else "denied"
    ok = actual == expected
    bad += not ok
    print(f"{'ok  ' if ok else 'FAIL'} {expected:<7} | {label:<34} | {action}")
print("least-privilege check:", "PASSED" if not bad else f"FAILED ({bad})")
raise SystemExit(1 if bad else 0)
