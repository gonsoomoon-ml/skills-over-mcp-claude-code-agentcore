# Skills over MCP 배우기 – AgentCore에 올린 스킬을 Claude Code에서 쓰기까지

Skills over MCP가 공개됐다는 소식을 보고 이런 궁금증이 드셨을 것입니다.

- "MCP 서버가 스킬을 준다는 것은 정확히 무슨 뜻이고, 왜 필요할까?"
- "내 컴퓨터에 없는 스킬을 Claude Code는 언제, 어떻게 읽어 올까?"
- "실제 서비스에 쓰려면 무엇이 더 필요할까?"

Anthropic은 2026년 11월 24일 공식 블로그 글 [MCP servers can now ship skills, run tasks, and more with Claude](https://claude.com/resources/articles/skills-over-mcp-tasks-and-more)에서, MCP 서버가 도구와 함께 스킬도 내보내는 Skills over MCP를 Claude와 Claude Code에 공개 베타로 열었다고 발표했습니다. MCP(Model Context Protocol)는 AI 앱이 외부 도구와 데이터에 연결하는 공개 규격입니다.

이 글은 세 질문에 실제로 돌려 본 결과로 답합니다.

1. 내 컴퓨터에서 작은 서버를 띄워 요청이 오가는 흐름을 봅니다.
2. AgentCore Runtime에 올린 검색 서버 Briefing-Search를 영상으로 봅니다.
3. 실제 서비스로 만들 때 더한 네 가지를 정리합니다.

Claude Code를 Amazon Bedrock으로 연결해 쓰는 경우는 6절에서 따로 다룹니다.

> 시연 영상(2분 53초): [Skills over MCP 데모 — YouTube](https://youtu.be/zelDB8KWYG4)
>
> 개인 프로젝트를 정리한 글이며 Anthropic과 AWS의 공식 자료가 아닙니다.

## 1. Skills over MCP란

MCP 서버는 지금까지 주로 **도구(tool)** 를 내보냈습니다. 도구는 서버가 할 수 있는 일 하나를 이름, 설명, 입력 형식으로 알려 줍니다. 예를 들어 `search_articles(keywords)`는 키워드로 기사를 찾는 기능입니다.

**스킬(skill)** 은 그 도구를 어떤 순서로, 어떻게 쓰는지 적은 작업 지침입니다. `SKILL.md` 파일 하나와, 필요할 때 함께 읽는 보조 파일로 이루어집니다. 발표 글의 말을 빌리면, 도구의 이름과 설명은 서버가 무엇을 할 수 있는지는 알려 주지만 특정한 상황을 어떻게 처리할지는 알려 주지 않습니다.

어떻게 쓸지는 그동안 서버 지침(`instructions`)에 넣거나 스킬로 따로 설치했습니다. 그런데 서버 지침은 연결할 때 `server/discover` 응답의 한 필드로 오고 담을 수 있는 길이에 한계가 있습니다. 따로 설치한 스킬은 서버와 버전·배포가 갈라집니다. MCP 규격 변경 제안서 [SEP-2640](https://modelcontextprotocol.io/seps/2640-skills-extension)이 이 두 가지를 Skills over MCP가 필요한 이유로 꼽습니다.

Skills over MCP는 이 지침을 서버가 도구와 함께 내려 주게 합니다. 스킬은 서버와 함께 갱신되므로, 개발자는 도구와 지침을 함께 내보내고 사용자는 따로 설치할 것이 없습니다. 스킬은 도구 하나의 사용법부터 여러 도구를 묶은 작업 절차, 조직의 업무 방식까지 담을 수 있습니다.

![Claude Code가 연결할 때는 server/discover와 skills/list로 스킬의 이름과 설명만 받고, 스킬을 실행할 때 resources/read로 SKILL.md와 보조 파일을 읽은 뒤 tools/call로 도구를 부르는 순서를 보여 주는 시퀀스 그림](img/skills-flow-ko.png)

*그림 1. 스킬은 서버에서, 필요할 때만 온다. 연결할 때는 이름과 설명만 받고(①②), 실행할 때 `SKILL.md`와 보조 파일을 읽은 뒤 도구를 부른다(③④⑤).*

스킬을 나눠 주는 방법은 이제 세 가지입니다.

| 방법 | 스킬이 있는 곳 | 사용자가 할 일 | 고치면 반영되는 때 |
|---|---|---|---|
| 내 컴퓨터의 스킬 폴더 | `~/.claude/skills/` | 파일을 직접 복사한다 | 각자 파일을 바꿀 때 |
| 플러그인 | 마켓플레이스 | 플러그인을 설치한다 | 각자의 플러그인이 업데이트될 때 |
| MCP 서버(Skills over MCP) | 서버 | 서버를 한 번 등록한다 | 서버를 다시 배포한 뒤 다음 실행부터 |

*표 1. 스킬을 나눠 주는 세 가지 방법*

| 용어 | 뜻 |
|---|---|
| `SKILL.md` | 스킬의 중심 파일. 맨 위에 이름(`name`)과 설명(`description`), 아래에 지침을 적는다 |
| 보조 파일 | 스킬 폴더의 다른 파일. `SKILL.md`가 가리킬 때만 읽는다 |
| `skill://` 주소 | 스킬 파일마다 붙는 주소. 예: `skill://article-search/SKILL.md` |
| `skills/list` | 서버의 스킬 목록을 받는 요청 |
| `resources/read` | 주소로 파일 하나를 읽는 MCP 기본 요청 |
| Skills 확장 | 이 방식을 정한 MCP 확장 규격(`io.modelcontextprotocol/skills`). MCP 2026-07-28 개정판 위에서 동작한다 |

*표 2. 용어*

2026년 12월 1일 기준 Claude Code 문서가 밝힌 조건은 다음과 같습니다.

- Claude Code v2.1.331 이상의 대화형 세션(`claude -p`, Agent SDK에서는 표시되지 않음)
- Pro, Max, Ultra 요금제의 Anthropic 로그인(Team은 관리자가 켜야 함)
- Amazon Bedrock 같은 클라우드 제공자 연결은 지원하지 않음(6절)

## 2. 직접 돌려 보며 이해하기: 요청 다섯 개

기사 6건을 검색하는 작은 MCP 서버를 내 컴퓨터에서 띄우고, Claude Code가 스킬을 쓰는 동안 서버가 받는 요청을 하나씩 봅니다. 기사는 지어낸 것이고 주소는 모두 `example.com`입니다.

### 서버 만들기

[FastMCP](https://gofastmcp.com) 4.2.6으로 만든 서버 파일 하나와 스킬 폴더 하나입니다.

```
01-local-example/
├── server.py
└── skills/
    └── article-search/
        ├── SKILL.md            스킬 지침
        └── keywords-ko-en.md   보조 파일: 한영 용어표
```

핵심은 도구 하나를 등록하고 스킬 폴더를 통째로 내보내는 것입니다.

```python
mcp = FastMCP("briefing")
mcp.add_provider(SkillsDirectoryProvider(Path(__file__).parent / "skills"))  # skills/ 폴더의 스킬을 내보낸다


@mcp.tool
def search_articles(keywords: str) -> list[dict]:
    """Search delivered briefing articles, newest first. Every word in `keywords` must appear in the headline or URL."""
    words = keywords.lower().split()
    return [{"run_date": day, "headline": title, "url": url} for day, title, url in ARTICLES
            if all(w in f"{title} {url}".lower() for w in words)]
```

도구는 키워드가 모두 든 기사만 돌려주는 단순한 검색입니다. 기사 제목은 한국어와 영어가 섞여 있으므로, `SKILL.md`에 "영어로 한 번, 한국어로 한 번 찾아 합쳐라"라는 절차를 적었습니다.

```markdown
---
name: article-search
description: 데일리 AI 브리핑으로 보낸 기사를 키워드로 찾는다. "지난주 Claude Code 기사 찾아 줘"처럼 지난 브리핑 기사를 찾거나 다시 볼 때 쓴다.
---

1. 요청에서 뚜렷한 키워드를 1~3개 고른다. ...
2. 제목은 한국어와 영어가 섞여 있다. `keywords-ko-en.md`를 읽고 영어 키워드로 한 번, 한국어 키워드로 한 번 검색한다.
   두 결과를 합치고 `url`이 같은 것은 하나만 남긴다.
3. 결과는 최신순 표로 보여 준다. `url`을 건 제목과 `run_date`를 넣는다.
4. 찾지 못하면 그대로 말한다. 기사를 지어내지 않는다.
```

설명과 지침은 한국어로 썼습니다. 설명은 `/` 명령 목록에 그대로 보이기 때문입니다. 스킬 이름은 규격에 따라 영어 소문자와 하이픈으로, 도구와 필드 이름은 영어로 둡니다.

`server.py`는 요청이 올 때마다 `Mcp-Method`(요청 종류)와 `Mcp-Name`(대상) 헤더를 읽어 로그에 한 줄씩 기록합니다. MCP 2026-07-28 개정판의 클라이언트는 요청마다 이 두 헤더를 붙입니다.

### 실행하고 등록하기

준비물은 [uv](https://docs.astral.sh/uv/), Claude Code v2.1.331 이상, Pro·Max·Ultra 요금제 로그인입니다.

```bash
git clone https://github.com/gonsoomoon-ml/skills-over-mcp-claude-code-agentcore
cd skills-over-mcp-claude-code-agentcore/01-local-example
uv run server.py          # http://127.0.0.1:8000/mcp
```

다른 터미널에서 서버를 `briefing`이라는 이름으로 등록하고, 같은 폴더에서 Claude Code를 엽니다.

```bash
claude mcp add --transport http briefing http://127.0.0.1:8000/mcp
claude
```

### 연결할 때: 요청 ①②

Claude Code가 열리자마자 서버 로그에 여섯 줄이 기록됩니다.

```
11:23:14  server/discover            ①
11:23:14  subscriptions/listen
11:23:14  prompts/list
11:23:14  skills/list                ②
11:23:15  tools/list
11:23:15  resources/list
```

- **① `server/discover`**: 서버가 지원하는 기능을 알립니다. 여기에 Skills 확장이 있어야 클라이언트가 스킬 목록을 묻습니다.
- **② `skills/list`**: 스킬마다 이름, 설명, 파일 목록(크기와 SHA-256 해시)을 돌려줍니다. **`SKILL.md` 내용은 오지 않습니다.**
- 나머지 넷은 스킬과 상관없는 MCP 기본 요청입니다. `skills/list`가 보이지 않으면 1절의 조건을 확인하세요.

`/briefing`을 치면 스킬이 설명과 함께 명령 목록에 표시됩니다. 이름은 `<서버>:<스킬>` 형식입니다.

```
❯ /briefing
  ❯ /briefing:article-search      데일리 AI 브리핑으로 보낸 기사를 키워드로 찾는다. "지난주 Claude Code 기사 찾아 줘"처럼
                                  지난 브리핑 기사를 찾거나 다시 볼 때 쓴다.
```

### 실행할 때: 요청 ③④⑤

`/briefing:article-search agentcore runtime`을 입력하면 서버 로그에 네 줄이 더 기록됩니다. 직접 입력한 스킬 명령은 허락을 묻지 않지만, 권한 모드에 따라 도구 실행은 허락을 물을 수 있습니다.

```
11:23:20  resources/read             skill://article-search/SKILL.md            ③
11:23:23  resources/read             skill://article-search/keywords-ko-en.md   ④
11:23:25  tools/call                 search_articles                            ⑤
11:23:25  tools/call                 search_articles                            ⑤
```

- **③** 스킬을 실행하는 순간에야 `SKILL.md`를 읽습니다.
- **④** `SKILL.md`가 가리키므로 보조 파일을 읽습니다. 가리키지 않는 보조 파일은 읽지 않습니다.
- **⑤** 절차대로 도구를 두 번 부릅니다. `agentcore runtime`과, 한영 용어표에 따라 바꾼 `agentcore 런타임`입니다.

보조 파일인 한영 용어표에는 이 데이터에만 해당하는 규칙과 용어 목록이 있습니다.

```markdown
제품 이름은 한국어 제목에서도 영어로 쓴다(AgentCore, Claude Code). 제품 이름이 아닌 키워드만 이 표에 따라 바꿔 찾는다.

- 런타임 / runtime
- 에이전트 / agent
```

그래서 Claude는 제품 이름 `agentcore`는 그대로 두고 `runtime`만 `런타임`으로 바꿨습니다. 모델이 알 수 없는 데이터의 관습을 따로 떼어 두면 필요할 때만 읽혀 컨텍스트를 아낍니다.

Claude Code는 두 결과를 합쳐 3건을 보여 줍니다(화면을 줄여 옮기고 주소는 뺐습니다).

```
● readMcpResource(Read resource "skill://article-search/keywords-ko-en.md" from server "briefing")
  Called briefing 2 times
● agentcore runtime 관련 기사는 3건입니다. 영어("runtime")와 한국어("런타임")로 각각 검색해 합쳤으며, 중복은 없었습니다.
  ┌────────────┬──────────────────────────────────────────────┐
  │  run_date  │                     제목                     │
  ├────────────┼──────────────────────────────────────────────┤
  │ 2026-11-28 │ Deploying an MCP server to AgentCore Runtime │
  │ 2026-11-27 │ AgentCore 런타임에서 세션이 끝나는 시점      │
  │ 2026-11-25 │ AgentCore Runtime cold starts, measured      │
  └────────────┴──────────────────────────────────────────────┘
```

| 번호 | 요청 | 언제 | 모델이 받는 것 |
|---|---|---|---|
| ① | `server/discover` | 연결할 때 | 없음(Claude Code가 기능 확인에 쓴다) |
| ② | `skills/list` | 연결할 때 | 스킬 이름과 설명 |
| ③ | `resources/read` `SKILL.md` | 스킬을 실행할 때 | `SKILL.md` 내용 |
| ④ | `resources/read` 보조 파일 | `SKILL.md`가 가리킬 때 | 보조 파일 내용 |
| ⑤ | `tools/call` | `SKILL.md`의 절차대로 | 도구 결과 |

*표 3. 스킬 하나가 쓰이는 동안 서버가 받는 요청(그림 1의 ①~⑤)*

핵심은 **필요한 만큼만, 필요할 때 읽는다**는 것입니다. 연결할 때는 이름과 설명만 받으므로 스킬이 많아도 컨텍스트를 적게 씁니다. 또 Claude Code는 실행할 때마다 `SKILL.md`를 서버에서 다시 읽었습니다. 서버의 스킬을 고치면 다음 실행부터 바로 쓰이는 이유입니다.

## 3. 실제 서비스에서 보기: Briefing-Search

Briefing-Search는 제가 개인적으로 운영하는 AI 뉴스 데일리 브리핑의 발송 기록에서 기사를 찾는 MCP 서버로, AgentCore Runtime에서 돕니다. 스킬 이름과 도구 이름은 2절의 예제와 같고, `SKILL.md`는 실제 데이터에 맞춰 조금 더 깁니다(기간 지정, 결과가 없을 때 범위 넓히기 등).

이 서버의 스킬은 검색 도구 하나에 맞춰 쓴 사용법입니다. [영상 0:47](https://youtu.be/zelDB8KWYG4?t=47)에서 도구 코드와 `SKILL.md`를 나란히 놓으면, 키워드 개수, 검색 기간, 반환 필드, 결과가 0건일 때의 처리가 서로 맞물려 있습니다. 그래서 도구를 고칠 때 같은 서버의 스킬도 함께 고쳐 배포합니다. 영상 카드의 "둘이 어긋나지 않습니다"는 공식 문서의 표현이 아니라, 둘을 한 서버에서 함께 배포한다는 데서 나온 제 의견입니다.

[![시연 영상 썸네일. 왼쪽 터미널에 /briefing:article-search를 입력했고, 화살표가 오른쪽 AgentCore Runtime(MCP 서버) 안의 .md 파일을 가리킨다](https://img.youtube.com/vi/zelDB8KWYG4/maxresdefault.jpg)](https://youtu.be/zelDB8KWYG4)

*영상. Briefing-Search 시연(2분 53초, 한국어 음성과 자막). 썸네일을 누르면 YouTube에서 열린다.*

| 장면 | 영상 | 화면 | 서버가 받은 요청 |
|---|---|---|---|
| 1. 연결 | [0:15](https://youtu.be/zelDB8KWYG4?t=15) | Claude Code를 열고 `/briefing`을 치면 스킬이 설명과 함께 명령 목록에 표시된다 | ① `server/discover`, ② `skills/list` |
| 2. 명령으로 검색 | [1:03](https://youtu.be/zelDB8KWYG4?t=63) | `/briefing:article-search agentcore runtime` → 최근 30일에서 5건(영어 키워드로 4건, 한국어 키워드로 1건 더) | ③ `SKILL.md`, ④ `keywords-ko-en.md`, ⑤ `tools/call` 2번 |
| 3. 명령 없이 질문하기 | [1:24](https://youtu.be/zelDB8KWYG4?t=84) | `/clear`로 대화를 비우고 "Claude Code도 같이 다룬 AgentCore 기사가 있어?" → Claude가 설명을 보고 스킬을 골라 1건을 찾는다 | ③, ④, ⑤ |
| 4. 서버 로그 | [2:20](https://youtu.be/zelDB8KWYG4?t=140) | Runtime 로그에 위 요청이 순서대로 남아 있다 | ①②는 연결할 때 한 번, ③④⑤는 실행할 때마다 |

*표 4. 영상의 장면과 그때 서버가 받은 요청*

장면 사이의 카드는 [`SKILL.md`의 절차](https://youtu.be/zelDB8KWYG4?t=36), [도구와 스킬의 짝](https://youtu.be/zelDB8KWYG4?t=47), [시스템 구성](https://youtu.be/zelDB8KWYG4?t=99)(그림 2), [요청 순서 ①~⑤](https://youtu.be/zelDB8KWYG4?t=118)(그림 1)를 설명합니다.

![/briefing:article-search agentcore runtime을 실행한 화면. 한영 용어표를 읽고 도구를 두 번 불러, 영어 키워드로 찾은 4건과 한국어 키워드로 더 찾은 1건을 합친 5건을 표로 보여 준다](img/demo-search.png)

*그림 3. 명령으로 실행한 결과. 한영 용어표를 읽고(`readMcpResource`) 도구를 두 번 불러, 영어 키워드(`agentcore runtime`)로 4건, 한국어 키워드(`AgentCore 런타임`)로 1건을 더 찾았다. 제품 이름은 한국어 제목에도 영어로 쓰이므로, 한국어 제목 3건 중 2건은 영어 키워드로 찾았다.*

![녹화하는 동안 AgentCore Runtime의 MCP 서버가 받은 요청 로그. 연결할 때 server/discover와 skills/list, 실행할 때마다 resources/read 두 번과 tools/call이 기록되어 있다](img/demo-log.png)

*그림 4. 녹화하는 동안 AgentCore Runtime이 받은 요청. 연결할 때 ①②, 명령으로 실행할 때와 새 대화에서 명령 없이 질문했을 때 각각 ③④⑤가 기록됐다.*

3번 장면은 스킬 설명(`description`)의 역할을 보여 줍니다. `/clear`로 대화를 비운 뒤 명령 없이 물었는데도, 화면에 `Skill(briefing:article-search)`가 표시되고 그림 4의 로그에도 ③④⑤가 다시 남았습니다. Claude가 설명만 보고 스킬을 골라 실행한 것입니다.

## 4. 로컬 예제에서 실제 서비스로: 더한 것 네 가지

![Claude Code가 Amazon Cognito에서 토큰을 받아 AgentCore Runtime의 MCP 서버를 부르고, 서버 안에는 도구 search_articles와 스킬 article-search가 함께 있으며, 서버는 Amazon DynamoDB에 읽기 전용으로 접근하고, 서버 주소는 등록할 때 AWS Agent Registry에서 읽는 구성도](img/system-arch-ko.png)

*그림 2. Briefing-Search의 구성. Runtime의 MCP 서버 안에 도구(`search_articles`)와 스킬(`article-search`)이 함께 있다. ① 토큰 받기, ② MCP 요청, ③ 읽기 전용. 서버 주소는 등록할 때 AWS Agent Registry에서 한 번 읽는다(점선).*

서버 코드의 구조는 로컬 예제와 같습니다. 실제 서비스가 되려면 네 가지를 더해야 했습니다.

| 더한 것 | 왜 | 쓴 것 |
|---|---|---|
| 호스팅 | 내 컴퓨터가 꺼져 있어도 어디서든 부를 수 있어야 한다 | AgentCore Runtime |
| 인증 | 아무나 부르면 안 된다 | Amazon Cognito 토큰 + Claude Code `headersHelper` |
| 권한 | 서버가 데이터를 필요한 만큼만 읽어야 한다 | IAM 정책 조건 |
| 레지스트리 | 서버 주소를 한곳에서 관리한다 | AWS Agent Registry |

*표 5. 로컬 예제에 더한 것*

### 4.1 호스팅: AgentCore Runtime

AgentCore Runtime은 에이전트나 MCP 서버를 세션마다 격리된 microVM(가벼운 가상 머신)에서 실행하는 서버리스 환경입니다. `server.py`를 스킬 폴더와 함께 zip으로 올리고 프로토콜을 MCP로 지정합니다. **스킬은 서버와 함께 배포됩니다.**

```python
ctl.create_agent_runtime(
    agentRuntimeName="briefing_search",
    agentRuntimeArtifact={"codeConfiguration": {
        "code": {"s3": {"bucket": "<bucket>", "prefix": "briefing-search/deployment_package.zip"}},
        "runtime": "PYTHON_3_12",
        "entryPoint": ["main.py"],
    }},
    protocolConfiguration={"serverProtocol": "MCP"},
    networkConfiguration={"networkMode": "PUBLIC"},
    authorizerConfiguration={"customJWTAuthorizer": {          # 4.2 인증
        "discoveryUrl": "<Cognito discovery URL>",
        "allowedClients": ["<app client id>"],
    }},
    roleArn="<runtime role ARN>",                             # 4.3 권한
)
```

서버는 Runtime이 요청을 보내는 `0.0.0.0:8000/mcp`에서 듣고, 도구는 예제의 목록 대신 DynamoDB를 읽습니다. 또 Runtime은 세션 ID 헤더(`X-Amzn-Bedrock-AgentCore-Runtime-Session-Id`)가 없는 요청을 각각 새 세션으로 처리하므로, 4.2의 `headersHelper`가 연결마다 세션 ID를 붙입니다.

Runtime은 Skills 확장을 따로 이해하지 않습니다. 프로토콜을 MCP로 지정한 Runtime은 JWT를 검사하고 세션 ID로 microVM을 고른 뒤, 요청 본문(JSON-RPC)을 그대로 서버에 넘깁니다([공식 문서](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-mcp.html): "The payload of the InvokeAgentRuntime API is passed through directly"). `skills/list`와 `resources/read`를 처리하는 것은 microVM 안의 서버 SDK(FastMCP 4.2.6)입니다. 그림 4의 요청 이름도 Runtime이 아니라 서버의 요청 로그 미들웨어(`app/server.py`의 `RequestLog`)가 기록한 것입니다. 그래서 Skills 확장이나 2026-07-28 개정판의 `server/discover` 같은 새 요청도, Runtime의 지원을 기다릴 필요 없이 클라이언트(Claude Code)와 서버 SDK가 지원하면 동작합니다.

### 4.2 인증: Cognito 토큰과 `headersHelper`

Runtime에 JWT 인증을 걸면 Cognito가 발급한 JWT 액세스 토큰을 가진 요청만 들어옵니다. 토큰은 60분 뒤 만료되므로 설정 파일에 적어 둘 수 없습니다. Claude Code의 `headersHelper`는 연결할 때마다 지정한 명령을 실행해, 그 명령이 출력한 JSON을 요청 헤더로 씁니다.

```bash
claude mcp add-json briefing '{
  "type": "http",
  "url": "https://bedrock-agentcore.us-east-1.amazonaws.com/runtimes/<URL-encoded ARN>/invocations?qualifier=DEFAULT",
  "headersHelper": "python3 /path/to/headers_helper.py"
}'
```

`headers_helper.py`는 Cognito에서 토큰을 받아 헤더 두 개를 출력합니다. 표준 라이브러리만 써서 0.4초 안팎에 끝납니다(10초 안에 끝나야 합니다).

```json
{"Authorization": "Bearer <token>",
 "X-Amzn-Bedrock-AgentCore-Runtime-Session-Id": "briefing-search-<32자리 임의 값>"}
```

### 4.3 권한: 필요한 만큼만 읽기

서버는 DynamoDB 테이블 두 개에 읽기 전용으로 접근합니다. 실행 역할의 IAM 정책 조건으로, 발송 기록 테이블은 내 사용자 ID의 항목(item)만, 기사 테이블은 주소(`url`)와 제목(`title`) 속성(attribute)만 읽게 했습니다.

```json
[
  {"Sid": "QueryOnlyMyRows", "Effect": "Allow", "Action": "dynamodb:Query",
   "Resource": "arn:aws:dynamodb:us-east-1:<account-id>:table/<ledger-table>",
   "Condition": {"ForAllValues:StringEquals": {"dynamodb:LeadingKeys": ["<my-user-id>"]}}},
  {"Sid": "ReadUrlAndTitleOnly", "Effect": "Allow", "Action": "dynamodb:BatchGetItem",
   "Resource": "arn:aws:dynamodb:us-east-1:<account-id>:table/<article-table>",
   "Condition": {"ForAllValues:StringEquals": {"dynamodb:Attributes": ["source_id", "url", "title"]},
                 "StringEqualsIfExists": {"dynamodb:Select": "SPECIFIC_ATTRIBUTES"}}}
]
```

IAM 정책 시뮬레이터로 9가지 경우를 확인했습니다. 허용한 두 가지 외에 다른 사용자의 항목, 전체 읽기(`Scan`), 쓰기, 다른 속성, 다른 테이블은 모두 거부됩니다.

### 4.4 레지스트리: AWS Agent Registry

Runtime 주소는 길고, Runtime을 새로 만들면 바뀝니다. 그래서 주소를 AWS Agent Registry 레코드의 `remotes` 필드(MCP 서버 정의, server.json 형식)에 적고, Claude Code에 등록할 때 승인된 레코드에서 읽어 오게 했습니다.

```json
{
  "name": "briefing/briefing-search",
  "description": "Search articles delivered in the daily AI briefing by keyword. Serves the article-search skill.",
  "version": "1.0.0",
  "remotes": [{"type": "streamable-http",
               "url": "https://bedrock-agentcore.us-east-1.amazonaws.com/runtimes/<URL-encoded ARN>/invocations?qualifier=DEFAULT"}]
}
```

등록 스크립트는 레코드가 승인 상태이고 주소가 AgentCore Runtime 주소 형식인지 확인한 뒤 `claude mcp add-json`을 실행합니다. Claude Code 설정의 주소는 고정값이라 Registry는 등록할 때 한 번만 읽습니다.

## 5. 언제 쓰고 언제 쓰지 말까

| 맞는 경우 | 맞지 않는 경우 |
|---|---|
| 여러 사람이 같은 도구를 같은 절차로 써야 할 때 | 나 혼자 쓰는 지침. 내 컴퓨터의 스킬 폴더가 더 간단하다 |
| 도구 사용법이 자주 바뀔 때. 서버만 다시 배포하면 된다 | Bedrock 같은 클라우드 제공자 연결. 6절의 우회를 쓴다 |
| 도구만으로는 결과가 모자랄 때. 2절의 두 언어 검색처럼 사용 절차를 함께 준다 | `claude -p`, Agent SDK 같은 비대화형 실행 |
| 데이터의 구조와 함정을 서버 주인이 가장 잘 알 때 | 믿을 수 없는 서버. 스킬은 언제든 바뀔 수 있고 Claude에게 명령 실행을 시킬 수 있다 |

*표 6. Skills over MCP가 맞는 경우와 맞지 않는 경우*

## 6. Bedrock으로 연결한 Claude Code에서 쓰려면

Bedrock으로 연결한 Claude Code는 서버의 스킬을 받지 못합니다(1절). 서버에 연결해 도구 목록(`tools/list`)은 받지만 `skills/list`를 보내지 않으므로, 서버에 스킬이 있는 줄 모르고 `SKILL.md`도 읽지 않습니다. 그래서 2절과 같은 내용을 물으면 Claude가 스스로 고른 키워드로 도구만 한 번 불러 2건을 찾고, 한국어 제목 1건을 놓칩니다. 서버 로그에는 `resources/read` 없이 `tools/call` 한 줄만 기록됐습니다(화면을 줄여 옮김).

```
❯ 브리핑에서 agentcore runtime 기사 찾아 줘
  Called briefing
  2026-11-28  Deploying an MCP server to AgentCore Runtime
  2026-11-25  AgentCore Runtime cold starts, measured
```

대신 SessionStart 훅(세션을 열 때 실행되는 명령)으로 서버의 스킬 파일을 받아 프로젝트의 `.claude/skills/`에 써 두면, Claude Code가 일반 로컬 스킬로 씁니다.

훅이 실행하는 `pull_skills.py`는 Skills 확장의 요청을 그대로 씁니다. `skills/list`로 파일 목록을 받고, `resources/read`로 읽은 파일이 목록의 SHA-256 해시와 맞을 때만 씁니다.

```python
for skill in (await client.list_skills_mcp()).skills:              # skills/list
    for f in skill.resources or []:
        content = (await client.read_resource(f.uri))[0]             # resources/read
        raw = content.text.encode()
        if f.digest and f.digest != "sha256:" + hashlib.sha256(raw).hexdigest():
            raise SystemExit(f"digest mismatch: {f.uri}")            # 목록과 다른 파일은 쓰지 않는다
        out = folder / f.uri.removeprefix(base)                      # .claude/skills/article-search/SKILL.md
        out.write_bytes(raw)
```

설치는 파일 두 개를 내 프로젝트에 복사하고, 처음 한 번 직접 받아 두면 끝납니다. 세션 도중에 스킬이 생기면 그 세션에서는 Claude가 스킬을 쓰지 않을 수 있기 때문입니다.

```bash
mkdir -p .claude/hooks
cp 03-bedrock-workaround/pull_skills.py .claude/hooks/
cp 03-bedrock-workaround/settings.json .claude/settings.json   # 이미 있으면 hooks 부분만 합친다
echo ".claude/skills/article-search/" >> .gitignore             # 받아 온 스킬은 커밋하지 않는다
CLAUDE_PROJECT_DIR=$PWD uv run .claude/hooks/pull_skills.py http://127.0.0.1:8000/mcp   # 처음 한 번 미리 받아 둔다
```

`settings.json`의 훅은 다음과 같습니다.

```json
{"hooks": {"SessionStart": [{"hooks": [{"type": "command",
  "command": "uv run --quiet \"$CLAUDE_PROJECT_DIR/.claude/hooks/pull_skills.py\" http://127.0.0.1:8000/mcp"}]}]}}
```

훅으로 스킬을 받아 온 Bedrock 세션에서는 `/article-search agentcore runtime`으로 2절과 같은 3건을 찾았습니다. 인증이 필요한 서버에는 `--headers-command`로 4.2절의 `headers_helper.py`를 넘기면 되고, 실제 Runtime에서도 동작을 확인했습니다.

| | Skills over MCP | 훅으로 받아 오기 |
|---|---|---|
| 스킬을 받아 오는 쪽 | Claude Code | 훅 스크립트 |
| 명령 이름 | `/briefing:article-search` | `/article-search` |
| 읽는 때 | 실행할 때마다 서버에서 `SKILL.md`를 읽는다 | 세션을 열 때 파일 전부를 한 번 받는다 |
| 서버의 스킬을 고치면 | 다음 실행부터 반영된다 | 다음 세션부터 반영된다 |

*표 7. Skills over MCP와 훅 우회의 차이*

Claude Code의 기능이 아니라 규격을 이용한 우회이므로, Bedrock 연결에서 Skills over MCP가 지원되면 필요 없어집니다.

## 7. 마치며

글머리의 세 질문에 답하면 이렇습니다.

- **MCP 서버가 스킬을 준다는 것은? 왜 필요할까?** 도구를 어떤 순서로 어떻게 쓸지 적은 지침을 서버가 도구와 함께 내려 준다는 뜻입니다. 그동안 쓰던 서버 지침은 길이에 한계가 있고, 따로 설치한 스킬은 서버와 버전·배포가 갈라집니다. 이제는 스킬이 서버와 함께 갱신되므로 사용자는 설치할 것이 없습니다.
- **Claude Code는 언제, 어떻게 읽어 올까?** 연결할 때 이름과 설명만 받고(`skills/list`), 실행할 때 `SKILL.md`를, `SKILL.md`가 가리킬 때 보조 파일을 읽습니다(`resources/read`).
- **실제 서비스에는 무엇이 더 필요할까?** 이 사례에서는 호스팅(AgentCore Runtime), 인증(Cognito와 `headersHelper`), 권한(IAM 정책 조건), 레지스트리(AWS Agent Registry)를 더했습니다.

코드는 [GitHub 저장소](https://github.com/gonsoomoon-ml/skills-over-mcp-claude-code-agentcore)에 있습니다. `01-local-example/`은 2절, `02-briefing-search/`는 4절, `03-bedrock-workaround/`는 6절의 코드입니다.

2026년 12월 1일에 Claude Code v2.1.333, FastMCP 4.2.6, AWS us-east-1 리전으로 확인한 내용입니다. Skills over MCP는 공개 베타라서 동작과 지원 범위가 바뀔 수 있습니다. 개인 프로젝트를 정리한 글이며 Anthropic과 AWS의 공식 자료가 아닙니다.

## 참고 자료

- Anthropic, [MCP servers can now ship skills, run tasks, and more with Claude](https://claude.com/resources/articles/skills-over-mcp-tasks-and-more) (2026-11-24)
- MCP, [Skills 확장 개요](https://modelcontextprotocol.io/extensions/skills/overview), [Skills 확장 규격](https://github.com/modelcontextprotocol/ext-skills)
- MCP, [SEP-2640: Skills Extension](https://modelcontextprotocol.io/seps/2640-skills-extension) (Motivation 절)
- Claude Code 문서, [Connect Claude Code to tools via MCP](https://code.claude.com/docs/en/mcp)
- AWS, [Amazon Bedrock AgentCore 개발자 가이드](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/)
- [FastMCP](https://gofastmcp.com)
