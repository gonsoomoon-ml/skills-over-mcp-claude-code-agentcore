"""Runtime 의 CloudWatch 로그를 읽어 서버가 받은 요청과 검색을 시간순으로 요약한다(읽기 전용).

로그 스트림 하나 = 세션 ID 하나다(스트림 이름이 runtime-logs-<세션 ID>) → 요청이 몇 개의 세션에 나뉘어 갔는지 보인다.
세션 하나는 microVM 하나를 쓰고, 최대 수명이 지나 같은 세션 ID 로 다시 오면 새 microVM 이 같은 스트림에 이어 쓴다.
서버는 요청이 **끝날 때** 한 줄을 찍는다 → 오래 열려 있는 연결(subscriptions/listen)은 닫힐 때에야 나타난다.
사용: python cc_logs.py ["HH:MM:SS"]   (오늘 UTC 기준 시작 시각. 없으면 최근 3시간)
"""
import calendar
import json
import sys
import time

import boto3

from common import REGION, load_state

state = load_state()
logs = boto3.client("logs", region_name=REGION)
group = f"/aws/bedrock-agentcore/runtimes/{state['id']}-DEFAULT"
if len(sys.argv) > 1:
    START_MS = calendar.timegm(time.strptime(time.strftime("%Y-%m-%d ", time.gmtime()) + sys.argv[1], "%Y-%m-%d %H:%M:%S")) * 1000
else:
    START_MS = int((time.time() - 3 * 3600) * 1000)

events, token = [], None
while True:
    kw = dict(logGroupName=group, startTime=START_MS, limit=10000)
    if token:
        kw["nextToken"] = token
    out = logs.filter_log_events(**kw)
    events += out["events"]
    token = out.get("nextToken")
    if not token:
        break

short: dict[str, str] = {}   # 스트림 이름 → 짧은 별칭(s1, s2 …)
counts: dict[str, int] = {}
for e in sorted(events, key=lambda x: x["timestamp"]):
    msg = e["message"].strip()
    kind = next((k for k in ("WIRE", "SEARCH-ERROR", "SEARCH") if msg.startswith(k + " ")), None)
    if not kind:
        continue
    vm = short.setdefault(e["logStreamName"], f"s{len(short) + 1}")
    counts[vm] = counts.get(vm, 0) + 1
    w = json.loads(msg[len(kind) + 1:])
    clock = time.strftime("%H:%M:%S", time.gmtime(e["timestamp"] / 1000))
    if kind == "WIRE":
        held = f"  (open {w['open_seconds']}s)" if w.get("open_seconds", 0) > 5 else ""
        print(f"{clock} {vm:<4} {w['rpc']:<22} {w.get('mcp-name') or ''}{held}")
    elif kind == "SEARCH":
        print(f"{clock} {vm:<4} SEARCH  words={w['words']} days={w['days']} scanned={w['scanned']} total={w['total']} "
              f"returned={w['returned']} {w['ms']}ms")
    else:
        print(f"{clock} {vm:<4} SEARCH-ERROR {w.get('error')} {w.get('ms')}ms")

print("\nsessions that served requests:", len(short), counts)
print("now:", time.strftime("%H:%M:%S", time.gmtime()), "UTC")
