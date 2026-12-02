"""briefing-search 서비스의 공통 값 — 이름을 한 곳에 모아 모든 스크립트가 같은 자원을 가리키게 한다.

이름은 PREFIX 하나에서 나온다. 다른 이름으로 만든 자원을 다룰 때만 환경 변수로 바꾼다.
(예: 옛 시험 자원 정리 → SVC_PREFIX=skill-probe SVC_USER=probe-user SVC_REGISTRY=skill-probe-registry
      SVC_RECORD=article-search-mcp SVC_CC_SERVER=probe python cleanup.py)
"""
import json
import os
from pathlib import Path
from urllib.parse import quote

import boto3

REGION = "us-east-1"
PREFIX = os.environ.get("SVC_PREFIX", "briefing-search")
NAME = PREFIX.replace("-", "_")                   # AgentCore Runtime 이름(하이픈을 쓸 수 없다)
ROLE = f"{PREFIX}-runtime-role"                   # Runtime 실행 역할(IAM role)
POLICY = f"{PREFIX}-inline"                       # 그 역할에 붙이는 권한 정책 이름
KEY = f"{PREFIX}/deployment_package.zip"          # S3 안에서 zip 이 놓이는 위치
POOL = f"{PREFIX}-pool"                           # 토큰을 발급하는 Cognito 사용자 풀
USER = os.environ.get("SVC_USER", f"{PREFIX}-user")              # 그 풀의 사용자(이메일 주소가 아니다)
REGISTRY = os.environ.get("SVC_REGISTRY", "briefing-agent-registry")  # Agent Registry — 브리핑 프로젝트의 에이전트·MCP 서버 목록
RECORD = os.environ.get("SVC_RECORD", f"{PREFIX}-mcp")           # 그 안의 레코드 이름
SERVER = os.environ.get("SVC_CC_SERVER", "briefing")             # Claude Code 안에서 쓰는 서버 이름 → /briefing:article-search

LEDGER_TABLE = "briefing-ledger"                  # 읽기만 한다
SOURCE_TABLE = "briefing-source-store"            # 읽기만 한다(주소·제목 칸)
LOG_RETENTION_DAYS = 14

HERE = Path(__file__).parent
ROOT = HERE.parent
ZIP = ROOT / "build" / "deployment_package.zip"
CONFIG_DIR = Path.home() / ".config" / PREFIX     # 저장소 밖 — 비밀번호가 든 파일은 여기에만 둔다
STATE = CONFIG_DIR / "state.json"                 # 만든 자원의 ID · 사용자 비밀번호 · 원장 사용자 ID
CC_CONFIG = ROOT / "cc-run" / "runtime.mcp.json"  # (시험용) 토큰을 직접 적은 Claude Code 설정
HELPER = ROOT / "cc" / "headers_helper.py"        # Claude Code 가 연결할 때마다 실행하는 헤더 생성 명령

ACCOUNT = boto3.client("sts", region_name=REGION).get_caller_identity()["Account"]
BUCKET = f"bedrock-agentcore-codebuild-sources-{ACCOUNT}-{REGION}"  # 이미 있는 버킷 — 새로 만들지 않는다


def load_state() -> dict:
    return json.loads(STATE.read_text()) if STATE.exists() else {}


def save_state(**kv) -> dict:
    """state.json 에 값을 더한다(덮어쓰지 않고 합친다)."""
    state = {**load_state(), **kv}
    CONFIG_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
    STATE.write_text(json.dumps(state, indent=1))
    STATE.chmod(0o600)  # 비밀번호가 들어가므로 본인만 읽게 한다
    return state


def runtime_url(arn: str) -> str:
    """Runtime 의 MCP 호출 주소 — ARN 을 URL 인코딩해 경로에 넣는다."""
    return f"https://bedrock-agentcore.{REGION}.amazonaws.com/runtimes/{quote(arn, safe='')}/invocations?qualifier=DEFAULT"
