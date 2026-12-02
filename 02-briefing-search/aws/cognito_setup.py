"""토큰을 발급하는 Cognito 를 만든다: 사용자 풀 → 앱 클라이언트 → 사용자 1명. 이미 있으면 아무것도 하지 않는다.

Claude Code 는 AWS 서명(SigV4)을 붙이지 못한다 → Runtime 을 토큰(JWT) 인증으로 열고, 이 풀이 그 토큰을 발급한다.
지우기 = cleanup.py(풀을 지우면 클라이언트와 사용자도 함께 지워진다).
"""
import secrets

import boto3

from common import POOL, PREFIX, REGION, USER, load_state, save_state

idp = boto3.client("cognito-idp", region_name=REGION)
state = load_state()

if state.get("pool_id") and state.get("client_id") and state.get("password"):
    try:
        idp.describe_user_pool(UserPoolId=state["pool_id"])
        print("cognito already set up — nothing to do")
        raise SystemExit(0)
    except idp.exceptions.ResourceNotFoundException:
        pass  # 풀이 지워졌다 → 아래에서 다시 만든다

# ① 사용자 풀 — 계정은 관리자만 만들 수 있다(아무나 가입할 수 없다)
pool_id = idp.create_user_pool(
    PoolName=POOL,
    AdminCreateUserConfig={"AllowAdminCreateUserOnly": True},
)["UserPool"]["Id"]
save_state(pool_id=pool_id)  # 뒤 단계가 실패해도 cleanup 이 풀을 찾을 수 있게 먼저 적는다

# ② 앱 클라이언트 — 아이디와 비밀번호로 토큰을 받는 흐름만 켠다. 비밀 키는 만들지 않는다
client_id = idp.create_user_pool_client(
    UserPoolId=pool_id,
    ClientName=f"{PREFIX}-client",
    GenerateSecret=False,
    ExplicitAuthFlows=["ALLOW_USER_PASSWORD_AUTH", "ALLOW_REFRESH_TOKEN_AUTH"],
)["UserPoolClient"]["ClientId"]

# ③ 사용자 — 비밀번호는 무작위로 만들어 저장소 밖 state.json 에만 둔다(메일은 보내지 않는다)
password = secrets.token_urlsafe(24) + "aA1!"  # 끝의 4글자는 대문자·소문자·숫자·기호 규칙을 채운다
idp.admin_create_user(UserPoolId=pool_id, Username=USER, MessageAction="SUPPRESS")
idp.admin_set_user_password(UserPoolId=pool_id, Username=USER, Password=password, Permanent=True)

# Runtime 은 이 주소에서 토큰 검증에 쓸 공개 키를 가져온다
discovery_url = f"https://cognito-idp.{REGION}.amazonaws.com/{pool_id}/.well-known/openid-configuration"
save_state(client_id=client_id, username=USER, password=password, discovery_url=discovery_url)
print("created cognito pool, client and user")
