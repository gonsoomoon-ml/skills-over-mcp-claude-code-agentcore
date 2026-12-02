# /// script
# requires-python = ">=3.10"
# dependencies = ["fastmcp==4.2.6"]
# ///
"""MCP 서버의 스킬을 프로젝트의 .claude/skills/ 로 받아 온다 — Skills over MCP 를 쓸 수 없는 연결(Amazon Bedrock 등)의 우회 방법.

Skills 확장 규격의 요청을 그대로 쓴다: skills/list 로 스킬과 파일 목록(파일마다 SHA-256)을 받고,
resources/read 로 파일을 읽어 해시가 맞을 때만 쓴다. Claude Code 의 SessionStart 훅으로 돌리면 세션을 열 때마다 서버의 최신 스킬을 받는다.

사용: uv run pull_skills.py <server_url> [--headers-command "<명령>"]
  --headers-command  요청 헤더를 JSON 으로 찍는 명령(Claude Code 의 headersHelper 와 같은 것). 인증이 필요한 서버에 쓴다.
쓰는 곳: $CLAUDE_PROJECT_DIR/.claude/skills/<스킬 이름>/ (훅 밖에서 실행하면 현재 폴더 기준)
"""
import argparse
import asyncio
import base64
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport
from fastmcp.skills import SkillsClientExtension


async def pull(url: str, headers: dict, root: Path) -> None:
    transport = StreamableHttpTransport(url, headers=headers)
    async with Client(transport, extensions=[SkillsClientExtension()], timeout=10) as client:
        for skill in (await client.list_skills_mcp()).skills:
            folder = (root / skill.frontmatter.name).resolve()
            base = skill.uri.rsplit("/", 1)[0] + "/"  # skill://article-search/
            for f in skill.resources or []:
                content = (await client.read_resource(f.uri))[0]
                text = getattr(content, "text", None)
                raw = text.encode() if text is not None else base64.b64decode(content.blob)
                if f.digest and f.digest != "sha256:" + hashlib.sha256(raw).hexdigest():
                    raise SystemExit(f"digest mismatch: {f.uri}")
                out = (folder / f.uri.removeprefix(base)).resolve()
                if folder != root.resolve() / folder.name or folder not in out.parents:  # 서버가 준 경로가 스킬 폴더 밖을 가리키면 쓰지 않는다
                    raise SystemExit(f"unsafe path: {f.uri}")
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(raw)
            print(f"pulled skill {skill.frontmatter.name}: {len(skill.resources or [])} files", file=sys.stderr)


def main() -> None:
    parser = argparse.ArgumentParser(description="Pull skills from an MCP server into .claude/skills/")
    parser.add_argument("url")
    parser.add_argument("--headers-command", help="command that prints request headers as JSON")
    args = parser.parse_args()
    headers = {}
    if args.headers_command:
        headers = json.loads(subprocess.run(args.headers_command, shell=True, check=True, capture_output=True, text=True).stdout)
    asyncio.run(pull(args.url, headers, Path(os.environ.get("CLAUDE_PROJECT_DIR", ".")) / ".claude" / "skills"))


if __name__ == "__main__":
    main()
