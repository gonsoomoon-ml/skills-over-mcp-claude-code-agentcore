#!/usr/bin/env python3
"""Claude Code 의 headersHelper — 연결할 때마다 실행되어 요청에 붙일 헤더를 JSON 으로 찍는다.

찍는 헤더 2개:
  Authorization                               Cognito 가 방금 발급한 토큰(60분 유효). Runtime 이 이것으로 인증한다.
  X-Amzn-Bedrock-AgentCore-Runtime-Session-Id  이 연결의 요청을 microVM 하나로 모으는 세션 ID(연결마다 새로 만든다).

Claude Code 는 이 명령이 10초 안에 끝나야 쓴다 → 표준 라이브러리만 쓰고 Cognito 를 한 번만 부른다.
토큰 발급(InitiateAuth)은 AWS 자격증명 없이 부를 수 있는 공개 API 라서 서명이 필요 없다.
비밀번호는 저장소 밖 ~/.config/briefing-search/state.json 에서 읽는다(이 파일에는 비밀 값이 없다).
"""
import json
import sys
import urllib.request
import uuid
from pathlib import Path

REGION = "us-east-1"
STATE = Path.home() / ".config" / "briefing-search" / "state.json"

try:
    state = json.loads(STATE.read_text())
    req = urllib.request.Request(
        f"https://cognito-idp.{REGION}.amazonaws.com/",
        method="POST",
        headers={"Content-Type": "application/x-amz-json-1.1",
                 "X-Amz-Target": "AWSCognitoIdentityProviderService.InitiateAuth"},
        data=json.dumps({"AuthFlow": "USER_PASSWORD_AUTH", "ClientId": state["client_id"],
                         "AuthParameters": {"USERNAME": state["username"], "PASSWORD": state["password"]}}).encode(),
    )
    with urllib.request.urlopen(req, timeout=8) as r:
        token = json.load(r)["AuthenticationResult"]["AccessToken"]
except Exception as e:  # 실패 사유는 stderr 로만 — stdout 에는 JSON 만 나가야 한다
    print(f"headers_helper failed: {type(e).__name__}: {e}", file=sys.stderr)
    raise SystemExit(1)

print(json.dumps({
    "Authorization": f"Bearer {token}",
    "X-Amzn-Bedrock-AgentCore-Runtime-Session-Id": "briefing-search-" + uuid.uuid4().hex,
}))
