# 02-briefing-search — 실제 서비스 사례의 코드

글 3절과 4절에서 다룬 Briefing-Search의 서버 코드와 배포 스크립트입니다. 4절에 조각으로 보여 준 코드의 전체 원본입니다.

> 이 코드는 그대로 실행되지 않습니다. 서버가 제 브리핑 서비스의 DynamoDB 테이블을 읽기 때문입니다. 데이터를 읽는 `app/ledger.py`를 자기 데이터로 바꾸면, 배포·인증·권한·레지스트리 등록은 그대로 쓸 수 있습니다.

## 파일과 글

| 파일 | 하는 일 | 글에서 |
|---|---|---|
| `app/server.py` | MCP 서버. 도구 `search_articles` 하나와 `skills/` 폴더의 스킬을 내보낸다. Runtime에서는 `main.py`로 실행된다 | 3절, 4.1 |
| `app/search.py`, `app/ledger.py` | 검색 규칙, DynamoDB 읽기(읽기 전용, 5분 캐시) | 4.3 |
| `app/skills/article-search/` | 운영 스킬. `SKILL.md`와 한영 용어표(`keywords-ko-en.md`) | 3절, 영상 0:36·0:47 |
| `aws/build_zip.py` | 코드와 라이브러리를 arm64용 zip 하나로 묶는다 | 4.1 |
| `aws/deploy.py` | zip 업로드 → 실행 역할과 최소 권한 → Runtime 만들기·고치기 → 로그 보존 기간 | 4.1, 4.3 |
| `aws/cognito_setup.py` | 토큰을 발급하는 Cognito 사용자 풀, 앱 클라이언트, 사용자 1명 | 4.2 |
| `cc/headers_helper.py` | Claude Code의 `headersHelper`. 연결할 때마다 토큰과 세션 ID 헤더를 출력한다 | 4.2, 6절 |
| `aws/check_iam.py` | 실행 역할의 권한 9가지를 IAM 정책 시뮬레이터로 확인한다 | 4.3 |
| `aws/registry_add.py` | AWS Agent Registry에 서버 주소 레코드를 올린다 | 4.4 |
| `cc/register.py` | 승인된 레코드에서 주소를 읽어 Claude Code에 서버를 등록한다 | 4.4 |
| `cc/check_live.py` | 배포된 서버에 Claude Code와 같은 조건으로 MCP 요청 5건을 보내 확인한다 | — |
| `aws/cc_logs.py` | Runtime 로그에서 서버가 받은 요청을 시간순으로 요약한다 | 그림 4 |
| `aws/cleanup.py` | 만든 것을 모두 지운다(`--dry-run`으로 대상만 볼 수 있다) | — |
| `tests/` | 검색 규칙과 DynamoDB 읽기의 단위 테스트(AWS 불필요) | — |

## 순서

준비물은 Python 3.12, [uv](https://docs.astral.sh/uv/), boto3 1.44.15 이상, us-east-1의 AWS 자격 증명입니다. 비밀번호와 만든 자원의 ID는 저장소 밖 `~/.config/briefing-search/state.json`에만 저장됩니다.

```bash
python3 aws/cognito_setup.py     # 토큰 발급처. state.json에 ledger_user_id(읽을 원장 사용자)를 직접 넣는다
python3 aws/build_zip.py         # build/deployment_package.zip
python3 aws/deploy.py            # Runtime 만들기(다시 돌리면 고친다)
python3 aws/check_iam.py         # 권한 확인
python3 aws/registry_add.py      # AWS Agent Registry 레코드
python3 cc/register.py           # 등록할 프로젝트 폴더에서 실행 → /briefing:article-search
python3 cc/check_live.py         # 배포 확인
python3 aws/cleanup.py           # 정리
```

테스트는 AWS 없이 돌아갑니다.

```bash
uv run --no-project --python 3.12 --with pytest --with boto3 python -m pytest tests -q
```
