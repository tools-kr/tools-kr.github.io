#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
롤 / 롤토체스(TFT) 매칭 자동 수락 엔진
=========================================

리그 오브 레전드 클라이언트(LCU)의 로컬 API 만 사용합니다.
계정 로그인, 토큰 탈취, 이미지 인식, 메모리 조작은 하지 않습니다.

v2 에서 달라진 점 (v1 이 롤토체스에서 수락하지 못한 이유)
--------------------------------------------------------
v1 은 `/lol-gameflow/v1/gameflow-phase` 문자열이 정확히 "ReadyCheck" 인
순간에만 동작했고, 1초 지연 뒤에 **다시 phase 가 ReadyCheck 인지 확인해서**
다르면 수락을 포기했습니다. 그런데 롤토체스는 큐가 lol-lobby(파티) 쪽
매치메이킹으로 흘러가서, 매치가 잡힌 사실이 ready-check 리소스에는 먼저
올라오지만 gameflow phase 는 늦게(또는 아주 짧게) "ReadyCheck" 로 바뀝니다.
그래서 v1 은 (a) 아예 트리거되지 않거나 (b) 1초 뒤 재확인 단계에서 취소되어
롤토체스 매치를 놓쳤습니다.

v2 는 두 신호를 동시에 봅니다.
  * `GET /lol-matchmaking/v1/ready-check` → state == "InProgress"
    이고 playerResponse == "None" 이면 수락 대상 (모든 큐 공통)
  * `GET /lol-gameflow/v1/gameflow-phase` == "ReadyCheck" 이면 보조 신호
어느 한쪽만 잡혀도 수락합니다. queueId 필터는 두지 않습니다(모든 큐 대응).

수락 요청은 `POST /lol-matchmaking/v1/ready-check/accept` 하나입니다.

v2.2 에서 달라진 점 (몇 초 후 수락)
---------------------------------
* 수락 지연을 고정 2버튼(1.0초 / 즉시)에서 **즉시·1·2·3·4·5초** 중에서 고를 수 있게
  바꿨습니다. 고른 값은 settings.json 에 그대로 저장됩니다.
* `normalize_delay()` 가 잘못된 값(None·문자열·NaN·범위 밖)을 0.0~5.0초 안으로
  안전하게 보정합니다. 기존 settings.json(accept_delay 0.0 / 1.0)은 그대로 읽힙니다.

v3.0 에서 달라진 점 (롤체 18.6+ 단독 클라이언트)
-----------------------------------------------
* 2026-11-04 (TFT 18.6 / LoL 26.22) 부터 롤토체스는 LCU 를 쓰지 않는
  Unreal Engine 단독 클라이언트로 실행됩니다. 그래서 v2.2 는 롤체 매칭을
  볼 수 없었습니다. v3.0 은 두 갈래로 동작합니다.
  1) LoL(소환사의 협곡·칼바람 등) : 기존 LCU API 로직 그대로 (아래 AutoAcceptEngine).
  2) 롤토체스(TFT) : `TftWatcher` 가 단독 클라이언트 창을 찾아 화면의 [수락]
     버튼을 색/위치로 감지해 대신 누릅니다. 외부 패키지 없이 표준 라이브러리와
     Windows 내장 user32/gdi32(ctypes) 만 씁니다.
     - TFT 전용 lockfile·프로세스(--app-port)가 있으면 LCU 연결을 1순위로 시도합니다.
     - lockfile 이 없으면 창 제목('전략적 팀 전투'/'Teamfight Tactics'/'TFT')과
       클래스명(UnrealWindow)으로 창을 찾습니다.
     - 수락 버튼은 (a) 창 비율 기반 자동 색상 감지, (b) [롤체 수락 위치 지정](F8)
       으로 저장한 창 상대 좌표 + 색/밝기 변화, 두 방식으로 찾습니다.
     - 클릭 뒤 마우스 커서는 즉시 원래 자리로 돌아가고, 연속 클릭을 막는
       쿨다운이 있습니다.

v3.1 에서 달라진 점 (인게임 오클릭 수정)
----------------------------------------
* v3.0 은 게임이 시작된 뒤에도 롤체 창을 계속 감시했습니다. 그래서 인게임
  증강 선택 화면의 색/밝기 변화를 수락 버튼으로 오인해 증강을 임의로
  골라 버리는 문제가 있었습니다. v3.1 은 게임 진행 중에는 마우스를
  절대 건드리지 않습니다.
  1) 인게임 판정 세 신호 (하나라도 맞으면 인게임)
     - 프로세스 : `League of Legends.exe` 실행 중
     - 창       : 클래스 `RiotWindowClass` 또는 제목 `League of Legends (TM) Client`
     - LCU 상태 : gameflow phase 가 GameStart / InProgress / Reconnect /
                  WaitingForStats / PreEndOfGame / EndOfGame
  2) 인게임이면 TftWatcher._tick() 맨 앞에서 곧바로 세션을 비우고
     "게임 진행 중 (마우스 영향 없음)" 으로 대기합니다. 커서 이동·클릭·
     자동 감지(capture)를 전혀 하지 않으며, 클릭 직전에도 한 번 더 확인합니다.
  3) 게임이 끝나 인게임 상태가 풀리면 로비 감시로 자동 복귀합니다.
  4) 캘리브레이션한 버튼 색(button_rgb)이 있으면 그 색과 비슷할 때만
     수락 버튼으로 봅니다. (밝기 변화만으로는 누르지 않음)

v3.2 에서 달라진 점 (로비 오판·인식 완화)
----------------------------------------
* v3.1 로 바꾼 뒤 실기에서 "잡힘 → 사라져 건너뜀" 이 반복되고 수락이 되지
  않는 일이 있었습니다. 두 가지가 원인이었습니다.
  1) 로비인데도 인게임으로 판정되어 감시가 멈춤
     v3.1 은 `FindWindowW(class_name, None)` 하나로 RiotWindowClass 창이
     있으면 인게임으로 봤습니다. 이 함수는 숨겨진 창도 찾고 창 1개만
     돌려주므로, 백그라운드에 숨은 RiotWindowClass 창이 있으면 로비에서도
     "게임 진행 중" 이 되어 수락을 하지 않았습니다.
     v3.2 는 `EnumWindows` 로 모든 최상위 창을 보면서
       - `IsWindowVisible(hwnd)` 가 참(숨김 창 제외)
       - 최소화 아님(`IsIconic` 거짓)
       - `GetWindowRect` 크기가 200x200 이상
     인 실제 화면 창만 인게임 창으로 봅니다.
  2) 로비에서 수락 버튼을 너무 좁게 인식
     v3.1 은 저장한 버튼 색과 비슷할 때만 수락으로 봤습니다. 그래서 버튼에
     마우스를 올린(hover) 상태나 버튼이 없는 상태에서 F8 로 위치를 저장하면
     그 뒤 매칭에서 수락을 하지 못했습니다.
     v3.2 의 detect_at_point() 는 저장한 색과 비슷하거나(기존),
       - 수락 버튼 색 계열(is_accept_button_color)
       - 평소 화면(baseline) 대비 확실한 밝기 상승 또는 색 변화
     이면 수락 버튼으로 봅니다. 인게임 오클릭은 1)의 인게임 판정이 막습니다.
  3) 내 앱 창이 롤체 화면을 덮을 때의 오탐지 제거
     자동 감지 캡처(BitBlt)에 이 앱(GUI) 창이 함께 찍히면 앱의 파랑/초록
     버튼 색을 수락 버튼으로 오인했습니다. v3.2 는 앱이 알려 준 자기 창
     영역(보이는 경우에만)과 겹치는 픽셀을 자동 감지 후보에서 제외합니다.
  4) 자동 감지 2회 연속 확인(디바운스)
     배경/UI 노이즈가 한 번만 반짝여도 곧바로 세션을 시작해 "잡힘 → 사라져
     건너뜀" 로그가 도배되었습니다. v3.2 는 자동 감지에서 **서로 다른 캡처
     2회 연속** 후보가 잡힐 때만 세션을 시작합니다. 1회만 잡히고 사라지면
     로그 없이 조용히 넘어갑니다.
  5) 가려진 창에서도 화면 읽기
     `PrintWindow(hwnd, ..., PW_RENDERFULLCONTENT)` 를 1순위로 시도해,
     다른 창(이 앱 포함)이 위에 있어도 롤체 창 내용만 읽습니다. 실패 또는
     전부 검은 화면일 때만 기존 화면 캡처(GetDC/BitBlt)로 돌아갑니다.
  6) 클릭 직전 자기 창 가림 회피
     내 앱 창이 클릭할 좌표를 덮고 있으면 그 순간만 창을 잠깐 숨기고
     (SW_HIDE) 클릭한 뒤, 포커스를 빼앗지 않게(SW_SHOWNA) 바로 되돌립니다.
"""

import base64
import http.client
import json
import math
import os
import queue
import re
import ssl
import subprocess
import sys
import threading
import time

# ---------------------------------------------------------------------------
# 버전
# ---------------------------------------------------------------------------
# app.pyw 의 APP_VERSION 과 함께 표기한다. (자동 업데이트가 engine.py 도 바꾸므로
# 두 파일의 버전이 어긋나면 업데이트를 취소한다)
ENGINE_VERSION = "3.6.1"

# ---------------------------------------------------------------------------
# 설정값
# ---------------------------------------------------------------------------
POLL_INTERVAL = 0.2           # 매칭 감시 주기 (초)
IDLE_POLL_INTERVAL = 1.0      # 자동 수락이 꺼져 있을 때 연결 확인 주기 (초)
ACCEPT_DELAY = 1.0            # 매칭이 잡힌 뒤 수락까지 기다리는 시간 (기본값, 초)
DELAY_MIN = 0.0               # 고를 수 있는 가장 짧은 지연 (즉시)
DELAY_MAX = 5.0               # 고를 수 있는 가장 긴 지연 (초)
DELAY_OPTIONS = (0.0, 1.0, 2.0, 3.0, 4.0, 5.0)   # 화면의 빠른 선택 버튼
RECONNECT_INTERVAL = 2.0      # 클라이언트 재연결 시도 주기 (초)
PROC_CHECK_INTERVAL = 10.0    # 프로세스 목록 조회 최소 간격 (초)
HTTP_TIMEOUT = 2.5            # LCU 요청 타임아웃 (초)
PROC_TIMEOUT = 10.0           # PowerShell / wmic 명령 타임아웃 (초)
CREATE_NO_WINDOW = 0x08000000 # 하위 프로세스 콘솔 창 숨김

GAMEFLOW_PHASE_PATH = "/lol-gameflow/v1/gameflow-phase"
GAMEFLOW_SESSION_PATH = "/lol-gameflow/v1/session"
READY_CHECK_PATH = "/lol-matchmaking/v1/ready-check"
READY_CHECK_ACCEPT_PATH = "/lol-matchmaking/v1/ready-check/accept"

LOCKFILE_ENV = "LOL_AUTO_ACCEPT_LOCKFILE"

# 화면 상태 (level 은 UI 색상 선택에 쓴다)
LEVEL_IDLE = "idle"      # 회색 : 클라이언트 없음 / 꺼짐
LEVEL_OK = "ok"          # 파랑 : 대기·탐색
LEVEL_FOUND = "found"    # 골드 : 매칭 잡힘
LEVEL_DONE = "done"      # 초록 : 수락 완료
LEVEL_WARN = "warn"      # 빨강 : 취소·거절

# queueId → 화면에 보여줄 모드 이름
QUEUE_NAMES = {
    400: "일반 (드래프트)",
    420: "솔로 랭크",
    430: "일반 (블라인드)",
    440: "자유 랭크",
    450: "칼바람 나락",
    490: "빠른 대전",
    700: "격전",
    720: "칼바람 나락 (격전)",
    900: "우르프",
    1020: "원 포 올",
    1300: "넥서스 파괴",
    1400: "궁극기 주문서",
    1700: "아레나",
    1710: "아레나",
    1750: "아레나",
    1900: "우르프 (2024)",
    # 롤토체스(TFT)
    1090: "롤토체스 (일반)",
    1100: "롤토체스 (랭크)",
    1110: "롤토체스 (튜토리얼)",
    1130: "롤토체스 (하이퍼 롤)",
    1150: "롤토체스 (일반)",
    1160: "롤토체스 (더블 업)",
    1210: "롤토체스 (일반)",
    1220: "롤토체스 (발명가의 시련)",
}

TFT_QUEUE_IDS = (1090, 1100, 1110, 1130, 1150, 1160, 1210, 1220)


def normalize_delay(value, default=ACCEPT_DELAY):
    """수락 지연 값을 0.0~5.0초(소수점 1자리)로 안전하게 보정한다.

    * 숫자로 읽을 수 없으면 default (기본 1.0초)
    * NaN / 무한대 → default
    * 범위 밖 → 가장 가까운 경계 (음수 → 0.0, 5.0 초과 → 5.0)
    """
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        return float(default)
    if math.isnan(seconds) or math.isinf(seconds):
        return float(default)
    if seconds <= DELAY_MIN:
        return DELAY_MIN
    if seconds >= DELAY_MAX:
        return DELAY_MAX
    return round(seconds, 1)


def delay_text(seconds):
    """'3.0' → '3초', '1.5' → '1.5초', '0' → '즉시' (화면·로그용)."""
    seconds = normalize_delay(seconds)
    if seconds <= 0:
        return "즉시"
    if abs(seconds - round(seconds)) < 1e-9:
        return "{}초".format(int(round(seconds)))
    return "{:.1f}초".format(seconds)


def remaining_text(seconds):
    """남은 지연 표사: 2.96 → '3초', 0.84 → '0.8초', 0.01 → '0.1초'."""
    try:
        seconds = float(seconds)
    except (TypeError, ValueError):
        return "0.1초"
    if math.isnan(seconds) or math.isinf(seconds) or seconds <= 0.05:
        return "0.1초"
    return delay_text(min(seconds, DELAY_MAX))


def queue_label(queue_id):
    """queueId → 화면용 모드 이름. 모르는 큐는 '기타 모드'."""
    try:
        return QUEUE_NAMES.get(int(queue_id), "기타 모드")
    except (TypeError, ValueError):
        return "기타 모드"


def is_tft_queue(queue_id):
    try:
        return int(queue_id) in TFT_QUEUE_IDS
    except (TypeError, ValueError):
        return False


# ---------------------------------------------------------------------------
# 예외
# ---------------------------------------------------------------------------
class LcuError(Exception):
    """LCU 가 응답했지만 결과가 정상이 아닐 때."""

    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


class SessionExpired(LcuError):
    """인증 정보(포트/비밀번호)가 더 이상 유효하지 않을 때."""


class NotConnected(LcuError):
    """클라이언트에 아예 연결할 수 없을 때."""


class NotFound(LcuError):
    """해당 리소스가 지금은 없을 때. (예: 매칭 중이 아님 → 404)"""


# ---------------------------------------------------------------------------
# lockfile 탐색
# ---------------------------------------------------------------------------
def parse_lockfile(path):
    """lockfile 형식: name:pid:port:password:protocol"""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fp:
            content = fp.read().strip()
    except OSError:
        return None

    parts = content.split(":")
    if len(parts) < 5:
        return None

    name, pid, port, password, protocol = parts[0], parts[1], parts[2], parts[3], parts[4]
    try:
        port_number = int(port)
    except (TypeError, ValueError):
        return None
    if not password or not (0 < port_number < 65536):
        return None

    return {
        "port": port_number,
        "password": password,
        "protocol": protocol or "https",
        "pid": pid,
        "name": name,
        "path": path,
    }


def parse_lockfile_text(text, source="lockfile"):
    """lockfile 내용 문자열을 직접 파싱한다. (테스트/직접 지정용)"""
    parts = (text or "").strip().split(":")
    if len(parts) < 5:
        return None
    try:
        port_number = int(parts[2])
    except (TypeError, ValueError):
        return None
    if not parts[3] or not (0 < port_number < 65536):
        return None
    return {
        "port": port_number,
        "password": parts[3],
        "protocol": parts[4] or "https",
        "pid": parts[1],
        "name": parts[0],
        "path": source,
    }


def registry_install_dirs():
    """레지스트리에 기록된 롤 설치 경로. Windows 가 아니거나 실패하면 빈 목록."""
    if os.name != "nt":
        return []
    found = []
    try:
        import winreg
    except ImportError:
        return []

    keys = [
        (winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Uninstall\Riot Game league_of_legends.live"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\Riot Game league_of_legends.live"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Riot Game league_of_legends.live"),
    ]
    for root, subkey in keys:
        try:
            with winreg.OpenKey(root, subkey) as key:
                for value_name in ("InstallLocation", "DisplayIcon", "UninstallString"):
                    try:
                        value, _ = winreg.QueryValueEx(key, value_name)
                    except OSError:
                        continue
                    if not isinstance(value, str) or not value:
                        continue
                    value = value.strip('"')
                    if value.lower().endswith(".exe"):
                        value = os.path.dirname(value)
                    if value and value not in found:
                        found.append(value)
        except OSError:
            continue
    return found


def tft_lockfile_candidates(drives=None):
    """롤토체스(TFT) 단독 클라이언트가 남기는 lockfile 후보 경로.

    v3.0: TFT 가 LCU 를 쓰는 빌드라면 이 lockfile 로 1순위 연결한다.
    실제로 없는 경로가 대부분이라 순서만 중요하다.
    """
    found = []
    seen = set()

    def add(path):
        if not path:
            return
        key = os.path.normcase(os.path.normpath(path))
        if key in seen:
            return
        seen.add(key)
        found.append(path)

    local_appdata = os.environ.get("LOCALAPPDATA") or ""
    program_data = os.environ.get("PROGRAMDATA") or ""
    user_profile = os.environ.get("USERPROFILE") or ""

    # 1) 사용자 폴더 아래 (라이엇 런처가 실제로 쓰는 자리)
    for base, parts in (
        (local_appdata, ("Riot Games", "Teamfight Tactics")),
        (local_appdata, ("Riot Games", "TFT")),
        (local_appdata, ("Riot Games", "League of Legends", "TFT")),
        (program_data, ("Riot Games", "Teamfight Tactics")),
        (user_profile, ("Riot Games", "Teamfight Tactics")),
    ):
        if base:
            folder = os.path.join(base, *parts)
            add(os.path.join(folder, "lockfile"))
            add(os.path.join(folder, "Game", "lockfile"))

    # 2) 드라이브별 설치 경로
    if drives is None:
        drives = []
        if os.name == "nt":
            for letter in "CDEFGHIJKLMNOPQRSTUVWXYZ":
                if os.path.exists(letter + ":\\"):
                    drives.append(letter + ":")
        else:
            drives = ["C:", "D:", "E:"]
    relative_paths = (
        r"\Riot Games\Teamfight Tactics\lockfile",
        r"\Riot Games\Teamfight Tactics\Game\lockfile",
        r"\Program Files\Riot Games\Teamfight Tactics\lockfile",
        r"\Program Files (x86)\Riot Games\Teamfight Tactics\lockfile",
        r"\Riot Games\TFT\lockfile",
        r"\Games\Riot Games\Teamfight Tactics\lockfile",
    )
    for drive in drives:
        for relative in relative_paths:
            add(drive + relative)
    return found


def lockfile_candidates(extra_path=None):
    """lockfile 이 있을 만한 경로들을 우선순위대로 돌려준다."""
    candidates = []
    seen = set()

    def add(path):
        if not path:
            return
        key = os.path.normcase(os.path.normpath(path))
        if key in seen:
            return
        seen.add(key)
        candidates.append(path)

    # 0) 직접 지정한 경로 / 환경 변수
    if extra_path:
        add(extra_path)
    env_path = os.environ.get(LOCKFILE_ENV)
    if env_path:
        add(env_path)

    # 1) 주요 드라이브의 기본 설치 경로
    drives = []
    if os.name == "nt":
        for letter in "CDEFGHIJKLMNOPQRSTUVWXYZ":
            if os.path.exists(letter + ":\\"):
                drives.append(letter + ":")
    else:
        drives = ["C:", "D:", "E:"]

    # v3.0: 롤체(TFT) 단독 클라이언트의 lockfile 이 있으면 1순위로 본다.
    for path in tft_lockfile_candidates(drives):
        add(path)

    relative_paths = (
        r"\Riot Games\League of Legends\lockfile",
        r"\Program Files\Riot Games\League of Legends\lockfile",
        r"\Program Files (x86)\Riot Games\League of Legends\lockfile",
        r"\Games\Riot Games\League of Legends\lockfile",
        r"\Riot Games\League of Legends\Game\lockfile",
    )
    for drive in drives:
        for relative in relative_paths:
            add(drive + relative)

    # 2) 레지스트리 설치 경로
    for install_dir in registry_install_dirs():
        add(os.path.join(install_dir, "lockfile"))

    return candidates


def first_lockfile_from(paths):
    """경로 목록을 순서대로 보며 처음으로 읽히는 lockfile 을 돌려준다."""
    for path in paths or []:
        info = parse_lockfile(path)
        if info:
            return info
    return None


def find_lockfile(extra_path=None):
    return first_lockfile_from(lockfile_candidates(extra_path))


# ---------------------------------------------------------------------------
# 프로세스 실행 인자에서 접속 정보 찾기 (lockfile 이 없을 때)
# ---------------------------------------------------------------------------
def run_hidden(command, timeout=PROC_TIMEOUT):
    kwargs = {"stdout": subprocess.PIPE, "stderr": subprocess.PIPE, "timeout": timeout}
    if os.name == "nt":
        kwargs["creationflags"] = CREATE_NO_WINDOW
    try:
        completed = subprocess.run(command, **kwargs)
    except (OSError, subprocess.SubprocessError):
        return ""

    chunks = []
    for raw in (completed.stdout, completed.stderr):
        if not raw:
            continue
        chunks.append(raw.decode("utf-8", "replace") if isinstance(raw, bytes) else raw)
    return "\n".join(chunks)


def extract_from_command_line(text):
    """LeagueClientUx.exe 실행 인자에서 app-port / remoting-auth-token 을 뽑는다."""
    if not text:
        return None
    port_match = re.search(r"--app-port=(\d+)", text)
    token_match = re.search(r"--remoting-auth-token=([\w\-]+)", text)
    if not port_match or not token_match:
        return None
    try:
        port_number = int(port_match.group(1))
    except ValueError:
        return None
    if not (0 < port_number < 65536):
        return None
    return {
        "port": port_number,
        "password": token_match.group(1),
        "protocol": "https",
        "path": "LeagueClientUx.exe 프로세스 인자",
    }


def process_query_commands():
    """클라이언트 실행 인자를 읽을 명령 목록.

    v3.0: 롤체(TFT) 단독 클라이언트가 --app-port 를 쓰는 경우가 있어
    LeagueClientUx.exe 뿐 아니라 TFT*/Teamfight* 프로세스도 함께 본다.
    (앞쪽 명령이 우선)
    """
    ps_lol = (
        "Get-CimInstance Win32_Process -Filter \"Name='LeagueClientUx.exe'\" "
        "| Select-Object -ExpandProperty CommandLine"
    )
    ps_tft = (
        "Get-CimInstance Win32_Process "
        "| Where-Object { $_.Name -like 'TFT*' -or $_.Name -like '*Teamfight*' "
        "-or $_.Name -like '*Riot*Tactics*' } "
        "| Select-Object -ExpandProperty CommandLine"
    )
    return [
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_tft],
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_lol],
        ["wmic", "PROCESS", "WHERE", "name like 'TFT%'", "GET", "CommandLine", "/FORMAT:LIST"],
        ["wmic", "PROCESS", "WHERE", "name='LeagueClientUx.exe'", "GET", "CommandLine", "/FORMAT:LIST"],
    ]


def find_lockfile_from_process():
    """TFT 프로세스 → LeagueClientUx 순으로 실행 인자를 읽는다."""
    if os.name != "nt":
        return None

    for command in process_query_commands():
        info = extract_from_command_line(run_hidden(command))
        if info:
            return info
    return None


# ---------------------------------------------------------------------------
# LCU 연결
# ---------------------------------------------------------------------------
class LcuConnection:
    """롤 클라이언트 로컬 API 와 통신하는 최소 클라이언트 (표준 라이브러리만 사용)."""

    def __init__(self, lockfile_override=None, timeout=HTTP_TIMEOUT, discover=None):
        self.lockfile_override = lockfile_override
        self.timeout = timeout
        self.port = None
        self.password = None
        self.source = None
        self._discover = discover
        self._last_proc_check = None
        self._conn = None
        self.ssl_context = self._make_ssl_context()

    # -- 접속 정보 ---------------------------------------------------------
    @staticmethod
    def _make_ssl_context():
        # LCU 는 자체 서명 인증서를 쓴다. (로컬 127.0.0.1 전용)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        return ctx

    def reset(self):
        self.port = None
        self.password = None
        self.source = None
        self._close()

    def _close(self):
        if self._conn is not None:
            try:
                self._conn.close()
            except Exception:
                pass
            self._conn = None

    def discover(self):
        """lockfile → 프로세스 인자 순으로 접속 정보를 찾는다. 찾으면 True."""
        if self._discover is not None:
            info = self._discover()
        else:
            info = find_lockfile(self.lockfile_override)
        if not info:
            now = time.monotonic()
            if self._last_proc_check is not None and (now - self._last_proc_check) < PROC_CHECK_INTERVAL:
                return False
            self._last_proc_check = now
            info = find_lockfile_from_process() if self._discover is None else None
        if not info:
            return False
        self.port = info["port"]
        self.password = info["password"]
        self.source = info["path"]
        self._close()
        return True

    # 테스트에서 접속 정보를 직접 넣을 때
    def use(self, port, password, source="직접 지정"):
        self.port = port
        self.password = password
        self.source = source
        self._close()

    # -- HTTP -------------------------------------------------------------
    def _auth_header(self):
        token = base64.b64encode(("riot:" + str(self.password)).encode("utf-8")).decode("ascii")
        return "Basic " + token

    @property
    def connected(self):
        return bool(self.port and self.password)

    def request(self, method, path, body=None):
        """요청 후 (status, body bytes) 반환. 실패는 예외로 구분한다."""
        if not self.connected:
            raise NotConnected("접속 정보가 없습니다.")

        payload = b""
        if body is not None:
            payload = json.dumps(body).encode("utf-8") if not isinstance(body, (bytes, bytearray)) else bytes(body)

        try:
            return self._send(method, path, payload)
        except (NotConnected, SessionExpired, NotFound, LcuError):
            raise
        except Exception:
            # keep-alive 연결이 끊긴 경우 한 번만 새 연결로 재시도
            self._close()
            return self._send(method, path, payload)

    def _send(self, method, path, payload):
        if self._conn is None:
            self._conn = http.client.HTTPSConnection(
                "127.0.0.1", self.port, timeout=self.timeout, context=self.ssl_context
            )
        headers = {"Authorization": self._auth_header(), "Accept": "application/json"}
        if method in ("POST", "PUT", "PATCH"):
            headers["Content-Type"] = "application/json"
        try:
            self._conn.request(method, path, body=payload, headers=headers)
            response = self._conn.getresponse()
            data = response.read()
            status = response.status
            if response.will_close:
                self._close()
        except ssl.SSLError as exc:
            self._close()
            raise NotConnected("보안 연결에 실패했습니다. ({})".format(exc))
        except (ConnectionError, http.client.HTTPException, OSError) as exc:
            self._close()
            raise NotConnected("롤 클라이언트에 연결할 수 없습니다. ({})".format(exc))

        if status in (401, 403):
            raise SessionExpired("인증 정보가 만료되었습니다. (HTTP {})".format(status), status=status)
        if status == 404:
            raise NotFound("요청한 정보가 없습니다. ({})".format(path), status=404)
        if not (200 <= status < 300):
            raise LcuError("HTTP {} {}".format(status, path), status=status)
        return status, data

    # -- 편의 함수 ---------------------------------------------------------
    def get_json(self, path):
        _, body = self.request("GET", path)
        if not body:
            return None
        try:
            return json.loads(body.decode("utf-8", "replace"))
        except ValueError:
            raise LcuError("응답을 해석할 수 없습니다. ({})".format(path))

    def get_text(self, path):
        _, body = self.request("GET", path)
        try:
            return json.loads(body.decode("utf-8", "replace"))
        except ValueError:
            return body.decode("utf-8", "replace")

    def get_phase(self):
        phase = self.get_json(GAMEFLOW_PHASE_PATH)
        if not isinstance(phase, str):
            raise LcuError("게임 상태 응답 형식이 예상과 다릅니다.")
        return phase

    def get_ready_check(self):
        """ready-check 리소스. 없으면 None(404). dict 또는 None."""
        try:
            data = self.get_json(READY_CHECK_PATH)
        except NotFound:
            return None
        return data if isinstance(data, dict) else None

    def get_queue_id(self):
        """현재 큐 id (모르면 None). lobby → session 순으로 시도."""
        for path, pick in (
            ("/lol-lobby/v2/lobby", lambda d: (d.get("gameConfig") or {}).get("queueId")),
            (GAMEFLOW_SESSION_PATH, lambda d: ((d.get("gameData") or {}).get("queue") or {}).get("id")),
        ):
            try:
                data = self.get_json(path)
            except (NotFound, LcuError, NotConnected, SessionExpired):
                continue
            if isinstance(data, dict):
                value = pick(data)
                if value:
                    return value
        return None

    def accept_ready_check(self):
        """POST /lol-matchmaking/v1/ready-check/accept"""
        try:
            status, _ = self.request("POST", READY_CHECK_ACCEPT_PATH, body={})
        except NotFound:
            return False
        except LcuError as exc:
            if exc.status == 409:      # 이미 응답했거나 매칭이 사라짐
                return False
            raise
        return 200 <= status < 300


# ---------------------------------------------------------------------------
# 엔진
# ---------------------------------------------------------------------------
class Status:
    """화면에 그대로 쓸 수 있는 상태 한 벌."""

    __slots__ = ("title", "detail", "level", "queue")

    def __init__(self, title, detail="", level=LEVEL_IDLE, queue=None):
        self.title = title
        self.detail = detail
        self.level = level
        self.queue = queue

    def as_dict(self):
        return {"title": self.title, "detail": self.detail, "level": self.level, "queue": self.queue}

    def __eq__(self, other):
        return isinstance(other, Status) and self.as_dict() == other.as_dict()

    def __repr__(self):
        return "Status({!r}, {!r}, {!r}, {!r})".format(self.title, self.detail, self.level, self.queue)


class AutoAcceptEngine:
    """매칭을 감시하고 수락하는 상태 머신.

    tick() 한 번이 "0.2초짜리 한 순간"이다. 네트워크·시계를 밖에서 넣을 수 있어
    단위 테스트에서 시간을 마음대로 흘려보낼 수 있다.
    """

    def __init__(self, connection=None, accept_delay=ACCEPT_DELAY, on_event=None,
                 clock=time.monotonic):
        self.conn = connection if connection is not None else LcuConnection()
        self.accept_delay = normalize_delay(accept_delay)
        self.enabled = False
        self.accept_count = 0
        self.status = Status("자동 수락 꺼짐", "스위치를 켜면 매칭을 감시합니다.", LEVEL_IDLE)
        self.queue_id = None
        self._on_event = on_event
        self._clock = clock
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._commands = queue.Queue()

        # 매칭 1건(세션) 단위 상태
        self._in_session = False
        self._deadline = None
        self._answered = False
        self._last_phase = None
        self.phase = None            # v3.1: 롤체 감시가 참조하는 현재 gameflow phase
        self._last_conn_error = None
        self._queue_looked_up = False

    # -- 바깥에서 쓰는 설정 -------------------------------------------------
    def set_enabled(self, enabled):
        enabled = bool(enabled)
        if enabled == self.enabled:
            return
        self.enabled = enabled
        if enabled:
            self._emit_log("자동 수락을 켰습니다. ({} 지연)".format(self.delay_label()))
            self._reset_session()
            self._set_status(self._status_for_phase(self._last_phase))
        else:
            self._reset_session()
            self._set_status(Status("자동 수락 꺼짐", "매칭을 지켜보지 않습니다.", LEVEL_IDLE))
            self._emit_log("자동 수락을 껐습니다.")

    def set_delay(self, seconds):
        self.accept_delay = normalize_delay(seconds)
        self._emit_log("수락 지연: {}".format(self.delay_label()))

    def delay_label(self):
        if self.accept_delay <= 0:
            return "즉시 수락"
        return "{} 지연".format(delay_text(self.accept_delay))

    def stop(self):
        self._stop.set()
        self._wake.set()

    # -- UI 스레드 → 감시 스레드 명령 ---------------------------------------
    def submit(self, name, value=None):
        """스위치/지연 변경을 감시 스레드에 맡긴다. (스레드 경합 방지)"""
        self._commands.put((name, value))
        self._wake.set()

    def apply_commands(self):
        while True:
            try:
                name, value = self._commands.get_nowait()
            except queue.Empty:
                return
            if name == "enabled":
                self.set_enabled(value)
            elif name == "delay":
                self.set_delay(value)

    # -- 이벤트 -------------------------------------------------------------
    def _emit_log(self, message):
        if self._on_event:
            self._on_event("log", message)

    def _set_status(self, status):
        if status != self.status:
            self.status = status
            if self._on_event:
                self._on_event("status", status.as_dict())

    def _emit(self, kind, payload):
        if self._on_event:
            self._on_event(kind, payload)

    # -- 세션 ---------------------------------------------------------------
    def _reset_session(self):
        self._in_session = False
        self._deadline = None
        self._answered = False

    # -- 상태 문구 ----------------------------------------------------------
    def _status_for_phase(self, phase, queue=None):
        if not self.enabled:
            return Status("자동 수락 꺼짐", "스위치를 켜면 매칭을 감시합니다.", LEVEL_IDLE)
        if phase is None:
            return Status("클라이언트 연결됨", "로비에서 매칭을 시작하세요.", LEVEL_OK, queue)
        if phase == "Lobby" or phase == "None":
            return Status("클라이언트 연결됨", "로비에서 매칭을 시작하세요.", LEVEL_OK, queue)
        if phase == "Matchmaking":
            return Status("매칭 탐색 중", "매칭이 잡히면 자동으로 수락합니다.", LEVEL_OK, queue)
        if phase == "ChampSelect":
            return Status("챔피언 선택 중", "게임 준비 화면입니다.", LEVEL_OK, queue)
        if phase in ("GameStart", "InProgress", "Reconnect"):
            return Status("게임 진행 중", "게임이 끝나면 다시 감시합니다.", LEVEL_OK, queue)
        if phase in ("WaitingForStats", "PreEndOfGame", "EndOfGame", "Terminated"):
            return Status("게임 종료", "결과 화면입니다.", LEVEL_OK, queue)
        return Status("대기 중", phase, LEVEL_OK, queue)

    # -- 한 번의 감시 -------------------------------------------------------
    def tick(self):
        """한 번 감시하고 현재 상태를 돌려준다. 예외를 밖으로 던지지 않는다."""
        if not self.conn.connected and not self.conn.discover():
            self._reset_session()
            self._last_phase = None
            self.phase = None            # v3.1: 인게임 판정에 쓰는 phase
            self._set_status(Status("클라이언트 대기 중", "롤 클라이언트를 실행하면 자동으로 연결됩니다.", LEVEL_IDLE))
            return self.status

        try:
            self._tick_connected()
        except SessionExpired:
            # 클라이언트 재시작 등으로 포트/토큰이 바뀐 경우
            self.conn.reset()
            self._reset_session()
            self.phase = None
            self._set_status(Status("클라이언트 대기 중", "클라이언트에 다시 연결하는 중입니다.", LEVEL_IDLE))
        except NotConnected:
            self.conn.reset()
            self._reset_session()
            self._last_phase = None
            self.phase = None            # v3.1: 연결이 끈기면 인게임 판정도 비운다
            self._set_status(Status("클라이언트 대기 중", "롤 클라이언트를 실행하면 자동으로 연결됩니다.", LEVEL_IDLE))
        except LcuError:
            # gameflow 준비 전(404 등) : 잠시 뒤 다시 본다
            pass
        return self.status

    def _tick_connected(self):
        phase = None
        phase_error = False
        try:
            phase = self.conn.get_phase()
        except NotFound:
            phase = None
        except (SessionExpired, NotConnected):
            raise
        except LcuError:
            phase_error = True

        # v3.1: 롤체 감시(TftWatcher)가 이 phase 를 보고 인게임을 판정한다
        self.phase = phase if isinstance(phase, str) else None

        if phase is not None and phase != self._last_phase:
            self._last_phase = phase
            self._queue_looked_up = False

        # 큐(모드) 이름은 상태가 바뀔 때만 확인한다 (요청 최소화)
        if self.enabled and not self._queue_looked_up:
            self._queue_looked_up = True
            try:
                self.queue_id = self.conn.get_queue_id()
            except (LcuError, SessionExpired, NotConnected):
                self.queue_id = None
        queue = queue_label(self.queue_id) if self.queue_id else None

        if not self.enabled:
            self._reset_session()
            self._set_status(Status("자동 수락 꺼짐", "스위치를 켜면 매칭을 감시합니다.",
                                    LEVEL_IDLE, queue))
            return

        # 1) ready-check 리소스 (모든 큐 공통 신호)
        ready = None
        try:
            ready = self.conn.get_ready_check()
        except NotFound:
            ready = None
        except (SessionExpired, NotConnected):
            raise
        except LcuError:
            ready = None

        state = (ready or {}).get("state")
        response = (ready or {}).get("playerResponse") or "None"
        rc_active = (state == "InProgress")
        needs_answer = rc_active and response == "None"
        already_answered = rc_active and response in ("Accepted", "Declined", "Exception")

        # 2) gameflow phase (보조 신호) - ready-check 가 안 잡혀도 놓치지 않는다
        phase_ready = (phase == "ReadyCheck")
        active = needs_answer or (phase_ready and not rc_active)

        # 매칭이 이미 처리된 상태
        if already_answered:
            if not self._answered:
                self._answered = True
                self._in_session = False
                if response == "Accepted":
                    self._emit_log("이미 수락된 매칭입니다.")
                    self._set_status(Status("수락 완료!", "다음 매칭을 기다립니다.", LEVEL_DONE, queue))
                else:
                    self._emit_log("매칭이 취소되었습니다. ({})".format(response))
                    self._set_status(Status("매칭 취소됨", "다른 사람이 수락하지 않았습니다.", LEVEL_WARN, queue))
            return

        if not active:
            if self._in_session and not self._answered:
                # 지연 대기 중에 매칭이 사라졌다
                self._emit_log("매칭이 사라져 수락을 건너뜁니다.")
            self._reset_session()
            self._set_status(self._status_for_phase(phase, queue))
            return

        # 3) 매칭 발견
        now = self._clock()
        if not self._in_session:
            self._in_session = True
            self._answered = False
            self._deadline = now + self.accept_delay
            self._emit("found", {"queue": queue, "delay": self.accept_delay})
            if self.accept_delay > 0:
                self._emit_log("매칭 잡힘! {} 뒤 수락합니다.".format(delay_text(self.accept_delay)))
            else:
                self._emit_log("매칭 잡힘! 바로 수락합니다.")
            detail = ("{} 후 자동 수락".format(delay_text(self.accept_delay))
                      if self.accept_delay > 0 else "지금 바로 수락합니다")
            self._set_status(Status("매칭 잡힘!", detail, LEVEL_FOUND, queue))

        # 4) 지연 대기
        remaining = self._deadline - now
        if remaining > 0:
            self._set_status(Status("매칭 잡힘!", "{} 후 자동 수락".format(remaining_text(remaining)),
                                    LEVEL_FOUND, queue))
            return

        if self._answered:
            return

        # 5) 수락 직전 한 번 더 확인 (취소됐으면 요청하지 않는다)
        still_active = True
        try:
            confirm = self.conn.get_ready_check()
            if confirm is not None:
                c_state = confirm.get("state")
                c_response = confirm.get("playerResponse") or "None"
                if c_state == "InProgress" and c_response == "Accepted":
                    self._answered = True
                    self._emit_log("이미 수락된 매칭입니다.")
                    self._set_status(Status("수락 완료!", "다음 매칭을 기다립니다.", LEVEL_DONE, queue))
                    return
                if c_state not in ("InProgress", None) or c_response == "Declined":
                    still_active = False
        except NotFound:
            pass  # 리소스가 사라짐 → phase 로만 판단
        except (SessionExpired, NotConnected):
            self._reset_session()
            raise
        except LcuError:
            pass

        if not still_active:
            self._answered = True
            self._emit_log("매칭이 사라져 수락하지 않습니다.")
            self._set_status(Status("매칭 취소됨", "수락할 매칭이 없습니다.", LEVEL_WARN, queue))
            self._reset_session()
            return

        # 6) 수락
        try:
            ok = self.conn.accept_ready_check()
        except SessionExpired:
            self._reset_session()
            raise
        except NotConnected:
            self._reset_session()
            raise
        except LcuError as exc:
            self._answered = True
            self._emit_log("수락 요청이 실패했습니다. ({})".format(exc))
            return

        self._answered = True
        if ok:
            self.accept_count += 1
            self._emit("accepted", self.accept_count)
            self._emit_log("수락 완료! (누적 {}회)".format(self.accept_count))
            self._set_status(Status("수락 완료!", "다음 매칭을 기다립니다.", LEVEL_DONE, queue))
        else:
            self._emit_log("수락할 매칭이 이미 사라졌습니다.")
            self._set_status(Status("매칭 취소됨", "수락할 매칭이 없습니다.", LEVEL_WARN, queue))
        # 다음 매칭을 위해 세션은 남겨 두고, phase 가 벗어나면 초기화된다.

    # -- 무한 루프 ----------------------------------------------------------
    def wait_seconds(self):
        """다음 tick 까지 기다릴 시간. 지연 대기 중이면 그 시간에 맞춘다."""
        if not self.enabled:
            return IDLE_POLL_INTERVAL
        if self._in_session and self._deadline is not None:
            return max(0.02, min(POLL_INTERVAL, self._deadline - self._clock()))
        return POLL_INTERVAL

    def run_forever(self, stop_event=None):
        """GUI 스레드에서 도는 감시 루프."""
        stop = stop_event or self._stop
        while not stop.is_set():
            self.apply_commands()
            try:
                self.tick()
            except Exception as exc:  # 어떤 경우에도 앱은 살아 있어야 한다
                self._emit_log("알 수 없는 오류: {}".format(exc))
            self._wake.wait(self.wait_seconds())
            self._wake.clear()


# ===========================================================================
# v3.0 : 롤토체스(TFT) 18.6+ 단독(Unreal Engine) 클라이언트 대응
# ===========================================================================
#
# 2026-11-04 (TFT 18.6 / LoL 26.22) 부터 롤토체스(TFT)는 LeagueClientUx 의
# LCU API 를 쓰지 않는 Unreal Engine 기반 단독 클라이언트로 실행됩니다.
# 그 클라이언트는 매치메이킹 상태를 로컬 API 로 알려 주지 않으므로,
# 화면에 뜬 [수락] 버튼을 색과 위치로 찾아 대신 눌러 줍니다.
#
# 원칙
#   * 외부 패키지(pip) 없이 파이썬 표준 라이브러리 + Windows 내장
#     user32 / gdi32 (ctypes) 만 사용합니다.
#   * 계정 정보·메모리·게임 프로세스는 건드리지 않습니다.
#     화면을 읽고, 마우스를 한 번 눌렀다가 원래 자리로 돌려놓는 것이 전부입니다.
#   * 화면을 읽지 못하는 환경(원격 데스크톱·보호된 전체 화면 등)에서는
#     아무 것도 누르지 않고 "읽기 실패" 로만 알립니다.
#
# 두 가지 감지 방식
#   1) 자동 감지  : 창 비율 기준 기본 영역(하단 중앙~중앙부)에서
#                   파랑/청록/금색 수락 버튼 덩어리를 찾습니다.
#   2) 위치 지정  : 사용자가 [롤체 수락 위치 지정] 을 누르거나 F8 을 눌러
#                   마우스를 한 번 찍으면 창 상대 좌표(rx, ry)와 그 색을
#                   settings.json 에 저장하고, 그 점의 색/밝기 변화를 봅니다.

TFT_TITLE_KEYWORDS = ("전략적 팀 전투", "teamfight tactics", "롤토체스", "tft")
TFT_CLASS_HINTS = ("unrealwindow",)

TFT_MIN_WINDOW_W = 400        # 이보다 작은 창은 게임 창으로 보지 않는다
TFT_MIN_WINDOW_H = 300

# 창 비율 기준 기본 감지 영역 (rx0, ry0, rx1, ry1)
TFT_DEFAULT_REGION = (0.38, 0.60, 0.62, 0.73)

TFT_POLL_INTERVAL = 0.15          # 수락 버튼 감시 주기 (초)
TFT_IDLE_POLL_INTERVAL = 1.0      # 꺼져 있을 때 확인 주기 (초)
TFT_WINDOW_SCAN_INTERVAL = 1.0    # 창 목록 다시 훑는 주기 (초)
TFT_AUTO_SCAN_INTERVAL = 0.15     # 자동 감지 영역 훑는 주기 (초)
TFT_AUTO_CONFIRM_TICKS = 2        # 자동 감지 확정에 필요한 연속 확인 횟수 (v3.2)
TFT_CLICK_COOLDOWN = 4.0          # 클릭 후 다시 누르지 않는 시간 (초)
TFT_COLOR_TOLERANCE = 48          # 저장한 버튼 색과 '같다'고 보는 채널 차이
TFT_BRIGHT_JUMP = 55              # 밝기 점프로 판단하는 차이
TFT_COLOR_JUMP = 55               # baseline 대비 '확실한 색 변화'로 보는 채널 차이 (v3.2)
TFT_CALIBRATION_COUNTDOWN = 3.0   # [위치 지정] 을 누른 뒤 저장까지 (초)
TFT_MIN_HITS = 12                 # 버튼으로 인정할 최소 표본 픽셀 수
TFT_MIN_DENSITY = 0.05            # 버튼 후보 영역 안의 색 비율

# v3.1 : 인게임(게임 진행) 보호 — 게임 중에는 마우스를 절대 건드리지 않는다
IN_GAME_PHASES = ("GameStart", "InProgress", "Reconnect",
                  "WaitingForStats", "PreEndOfGame", "EndOfGame")
LEAGUE_GAME_PROCESS = "League of Legends.exe"
LEAGUE_GAME_WINDOW_CLASS = "RiotWindowClass"
LEAGUE_GAME_WINDOW_TITLE = "League of Legends (TM) Client"
INGAME_CHECK_INTERVAL = 0.3       # 인게임 판정을 다시 하는 주기 (초)
TFT_INGAME_POLL_INTERVAL = 0.5    # 인게임 중 감시 주기 (초)
IN_GAME_STATUS_TITLE = "게임 진행 중 (마우스 영향 없음)"

# v3.2 : 인게임 창은 '실제 화면에 보이는' 창만 인정한다 (숨김·소형 창 제외)
GAME_WINDOW_MIN_WIDTH = 200
GAME_WINDOW_MIN_HEIGHT = 200

TFT_DEFAULT_SETTINGS = {
    "enabled": False,
    "delay": ACCEPT_DELAY,
    "rx": None,
    "ry": None,
    "button_rgb": None,
    "auto_detect": True,
    "cooldown": TFT_CLICK_COOLDOWN,
    "window_size": None,
    "saved_at": "",
}


# ---------------------------------------------------------------------------
# 설정값 보정 / settings.json (기존 키를 지우지 않고 합쳐 쓴다)
# ---------------------------------------------------------------------------
def normalize_cooldown(value, default=TFT_CLICK_COOLDOWN):
    """클릭 쿨다운을 1.0~15.0초로 보정한다."""
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        return float(default)
    if math.isnan(seconds) or math.isinf(seconds):
        return float(default)
    return round(min(15.0, max(1.0, seconds)), 1)


def normalize_relative(value):
    """창 상대 좌표(0.0~1.0). 숫자가 아니면 None."""
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(number) or math.isinf(number):
        return None
    return round(min(1.0, max(0.0, number)), 4)


def normalize_rgb(value):
    """(r, g, b) / [r, g, b] / '#RRGGBB' → (r, g, b). 아니면 None."""
    if value is None:
        return None
    if isinstance(value, str):
        text = value.strip().lstrip("#")
        if len(text) != 6:
            return None
        try:
            return (int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16))
        except ValueError:
            return None
    if isinstance(value, (list, tuple)) and len(value) >= 3:
        try:
            channels = [int(round(float(value[index]))) for index in range(3)]
        except (TypeError, ValueError):
            return None
        return tuple(min(255, max(0, channel)) for channel in channels)
    return None


def normalize_tft_settings(data):
    """settings.json 의 'tft' 부분을 항상 같은 모양으로 만든다."""
    data = data if isinstance(data, dict) else {}
    result = dict(TFT_DEFAULT_SETTINGS)
    result["enabled"] = bool(data.get("enabled", False))
    result["delay"] = normalize_delay(data.get("delay", ACCEPT_DELAY))
    result["auto_detect"] = bool(data.get("auto_detect", True))
    result["cooldown"] = normalize_cooldown(data.get("cooldown", TFT_CLICK_COOLDOWN))
    result["rx"] = normalize_relative(data.get("rx"))
    result["ry"] = normalize_relative(data.get("ry"))
    if result["rx"] is None or result["ry"] is None:
        result["rx"] = None
        result["ry"] = None
    result["button_rgb"] = normalize_rgb(data.get("button_rgb"))
    size = data.get("window_size")
    if isinstance(size, (list, tuple)) and len(size) >= 2:
        try:
            result["window_size"] = [max(0, int(size[0])), max(0, int(size[1]))]
        except (TypeError, ValueError):
            result["window_size"] = None
    result["saved_at"] = str(data.get("saved_at") or "")
    return result


def load_settings(path):
    """settings.json 전체를 읽는다. 없거나 깨졌으면 빈 dict."""
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError, TypeError):
        return {}
    return data if isinstance(data, dict) else {}


def save_settings(values, path):
    """기존 파일의 다른 설정(예: tft)을 지우지 않고 values 만 덮어쓴다."""
    merged = load_settings(path)
    merged.update(values or {})
    tmp_path = str(path) + ".tmp"
    try:
        with open(tmp_path, "w", encoding="utf-8") as handle:
            json.dump(merged, handle, ensure_ascii=False, indent=2)
        os.replace(tmp_path, path)
    except OSError:
        try:
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(merged, handle, ensure_ascii=False, indent=2)
        except OSError:
            pass
    return merged


def load_tft_settings(path):
    """settings.json 의 'tft' 설정. 없으면 기본값."""
    return normalize_tft_settings(load_settings(path).get("tft"))


def save_tft_settings(values, path):
    """'tft' 설정만 합쳐서 저장한다. (delay 등 다른 키는 그대로)"""
    merged = normalize_tft_settings(dict(load_tft_settings(path), **(values or {})))
    save_settings({"tft": merged}, path)
    return merged


# ---------------------------------------------------------------------------
# 창 좌표 / 색 계산 (순수 함수 - 단위 테스트 대상)
# ---------------------------------------------------------------------------
def clamp01(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    if number != number:            # NaN
        return 0.0
    return 0.0 if number < 0.0 else (1.0 if number > 1.0 else number)


def normalize_rect(rect):
    """(left, top, right, bottom) 를 순서가 맞는 정수 튜플로."""
    left, top, right, bottom = [int(round(float(value))) for value in tuple(rect)[:4]]
    if right < left:
        left, right = right, left
    if bottom < top:
        top, bottom = bottom, top
    return left, top, right, bottom


def normalize_optional_rect(rect):
    """(left, top, right, bottom) 또는 None. 비었거나 이상하면 None."""
    if rect is None:
        return None
    try:
        left, top, right, bottom = [int(round(float(value))) for value in tuple(rect)[:4]]
    except (TypeError, ValueError):
        return None
    if right <= left or bottom <= top:
        return None
    return left, top, right, bottom


def rect_size(rect):
    left, top, right, bottom = normalize_rect(rect)
    return max(0, right - left), max(0, bottom - top)


def relative_point(rect, rx, ry):
    """창 상대 좌표(0~1) → 화면 좌표. 창 밖으로는 나가지 않는다."""
    left, top, right, bottom = normalize_rect(rect)
    width = max(1, right - left)
    height = max(1, bottom - top)
    x = left + int(clamp01(rx) * width)
    y = top + int(clamp01(ry) * height)
    return min(x, right - 1), min(y, bottom - 1)


def screen_point_to_relative(rect, x, y):
    """화면 좌표 → 창 상대 좌표(0~1, 소수 4자리). 창 밖 좌표는 0/1 로 자른다."""
    left, top, right, bottom = normalize_rect(rect)
    width = max(1, right - left)
    height = max(1, bottom - top)
    return (round(clamp01((float(x) - left) / width), 4),
            round(clamp01((float(y) - top) / height), 4))


def is_inside_rect(rect, x, y):
    left, top, right, bottom = normalize_rect(rect)
    return left <= float(x) < right and top <= float(y) < bottom


def color_distance(first, second):
    """두 색의 채널별 최대 차이(0~255)."""
    first = normalize_rgb(first) or (0, 0, 0)
    second = normalize_rgb(second) or (0, 0, 0)
    return max(abs(first[index] - second[index]) for index in range(3))


def is_similar_color(first, second, tolerance=TFT_COLOR_TOLERANCE):
    if first is None or second is None:
        return False
    return color_distance(first, second) <= tolerance


def luminance(rgb):
    """사람 눈에 보이는 밝기(0~255)."""
    rgb = normalize_rgb(rgb) or (0, 0, 0)
    return 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]


def image_is_blank(image):
    """캡처 결과가 전부 검은 화면인지 (PrintWindow 실패 판정용)."""
    if not image:
        return True
    try:
        return max(image) == 0
    except (TypeError, ValueError):
        return True


def is_accept_button_color(rgb):
    """수락 버튼으로 볼 만한 색인가 — 파랑/청록/금색 계열만.

    회색 UI, 흰 글자, 빨강(거절) 은 버튼으로 보지 않는다.
    """
    rgb = normalize_rgb(rgb)
    if rgb is None:
        return False
    red, green, blue = rgb
    if max(rgb) < 85:
        return False
    # 청록/하늘색 : 롤체·롤의 확인 버튼 색 (보라색 R≈G 배경은 제외하고, 밝은 하늘색 버튼 내부/테두리 포함)
    if blue >= 135 and green - red >= 12 and blue - red >= 25:
        return True
    if blue >= 95 and green >= 75 and green - red >= 25 and blue - red >= 40:
        return True
    if green >= 125 and green - red >= 30 and blue >= 95:
        return True
    # 금색 : 테두리·강조 버튼
    if red >= 145 and green >= 115 and blue <= 150 and red - blue >= 50 and abs(red - green) <= 80:
        return True
    return False


def detect_at_point(rgb, saved_rgb, baseline_rgb=None, tolerance=TFT_COLOR_TOLERANCE,
                    bright_jump=TFT_BRIGHT_JUMP, color_jump=TFT_COLOR_JUMP):
    """지정한 한 점에 수락 버튼이 떠 있는지 판단한다 (v3.2).

    인게임 오클릭은 InGameDetector 가 막으므로, 로비에서는 인식을 넓힌다.
    아래 중 하나라도 맞으면 수락 버튼으로 본다.
      1) 저장해 둔 버튼 색(button_rgb)과 비슷하다      (v3.1 과 동일)
      2) 지금 색이 수락 버튼 색 계열이다 (파랑/청록/금색)
         → hover·버튼 부재 상태에서 F8 로 저장해도 다음 매칭에서 잡힌다
      3) 평소 화면(baseline)보다 확실히 밝아졌거나 색이 확실히 바뀌었다
    """
    if rgb is None:
        return False
    if saved_rgb is not None and is_similar_color(rgb, saved_rgb, tolerance):
        return True
    if is_accept_button_color(rgb):
        return True
    if baseline_rgb is None:
        return False
    if (luminance(rgb) - luminance(baseline_rgb)) >= bright_jump:
        return True
    return color_distance(rgb, baseline_rgb) >= color_jump



def has_match_circle_popup(image, width, height, channels=4, min_ratio=0.18):
    """수락 버튼 바로 위 중앙(0.40~0.60, 0.38~0.58)에 보라/남색 매칭 원이 떠 있는지 확인한다.
    인게임(결투장·상점·증강)에서 파란 UI를 매칭 버튼으로 오인하는 것을 100% 차단한다.
    """
    if not image or width <= 0 or height <= 0:
        return False
    needed = width * height * channels
    if len(image) < needed:
        return False
    step = max(3, min(width, height) // 35)
    hits = 0
    total = 0
    for y in range(0, height, step):
        row = y * width
        for x in range(0, width, step):
            total += 1
            idx = (row + x) * channels
            blue = image[idx]
            green = image[idx + 1]
            red = image[idx + 2]
            if blue >= 75 and (blue - red) >= 20 and (blue - green) >= 18:
                hits += 1
    if total == 0:
        return False
    return (hits / float(total)) >= min_ratio


def find_accept_button(image, width, height, region=None, step=None,
                       channels=4, min_hits=TFT_MIN_HITS,
                       min_density=TFT_MIN_DENSITY, exclude_rects=None):
    """화면 픽셀에서 수락 버튼 덩어리를 찾는다.

    image : 32bpp BGRA(또는 channels=3 BGR) 바이트열, 위→아래 순서
    region: (rx0, ry0, rx1, ry1) 창 비율. 기본값은 하단 중앙~중앙부
    exclude_rects: 이 이미지(캡처 영역) 기준 좌표로, 무시할 사각형 목록.
            v3.2: 내 앱(GUI) 창이 덮은 부분을 수락 버튼으로 오인하지 않게 한다.
    반환  : {"x","y","rgb","count","density","rect"} — 영역 좌상단 기준 좌표
            못 찾으면 None
    """
    if not image or width <= 0 or height <= 0:
        return None
    channels = 4 if channels not in (3, 4) else channels
    needed = width * height * channels
    if len(image) < needed:
        return None

    region = region or TFT_DEFAULT_REGION
    left = max(0, int(clamp01(region[0]) * width))
    right = min(width - 1, int(clamp01(region[2]) * width))
    top = max(0, int(clamp01(region[1]) * height))
    bottom = min(height - 1, int(clamp01(region[3]) * height))
    if right <= left or bottom <= top:
        return None

    step = step or max(2, min(width, height) // 180)

    excluded = []
    for item in exclude_rects or []:
        try:
            excluded.append(normalize_rect(item))
        except (TypeError, ValueError):
            continue

    def blocked(px, py):
        for ex_left, ex_top, ex_right, ex_bottom in excluded:
            if ex_left <= px < ex_right and ex_top <= py < ex_bottom:
                return True
        return False

    hits = []
    for y in range(top, bottom + 1, step):
        row = y * width
        for x in range(left, right + 1, step):
            if blocked(x, y):
                continue
            index = (row + x) * channels
            blue = image[index]
            green = image[index + 1]
            red = image[index + 2]
            if is_accept_button_color((red, green, blue)):
                hits.append((x, y, red, green, blue))

    if len(hits) < max(1, min_hits):
        return None

    # 비슷한 자리에 모인 픽셀끼리 묶는다 (28px 격자 + 이웃 격자)
    cell = 28
    counts = {}
    for x, y, _r, _g, _b in hits:
        key = (x // cell, y // cell)
        counts[key] = counts.get(key, 0) + 1
    best_key = max(counts, key=counts.get)
    near = [hit for hit in hits
            if abs(hit[0] // cell - best_key[0]) <= 2
            and abs(hit[1] // cell - best_key[1]) <= 2]
    cluster_count = len(near)
    if cluster_count < max(1, min_hits):
        return None

    # 넓은 버튼도 끝까지 포함해서 중심을 정확히 잡는다
    near_left = min(hit[0] for hit in near)
    near_right = max(hit[0] for hit in near)
    near_top = min(hit[1] for hit in near)
    near_bottom = max(hit[1] for hit in near)
    cluster = [hit for hit in hits
               if near_left - 2 <= hit[0] <= near_right + 2
               and near_top - 2 <= hit[1] <= near_bottom + 2]
    cluster_count = len(cluster)

    xs = [hit[0] for hit in cluster]
    ys = [hit[1] for hit in cluster]
    box_left, box_right = min(xs), max(xs)
    box_top, box_bottom = min(ys), max(ys)
    box_width = box_right - box_left
    box_height = box_bottom - box_top
    if box_width < 30 or box_height < 8:      # 너무 작거나 얇으면 글자·테두리선
        return None
    aspect = box_width / float(max(1, box_height))
    if aspect < 1.0 or aspect > 14.0:          # 버튼은 가로로 긴 직사각형
        return None

    sampled = ((box_width // step) + 1) * ((box_height // step) + 1)
    density = cluster_count / float(max(1, sampled))
    if density < min_density:
        return None

    red = sum(hit[2] for hit in cluster) // cluster_count
    green = sum(hit[3] for hit in cluster) // cluster_count
    blue = sum(hit[4] for hit in cluster) // cluster_count
    return {
        "x": (box_left + box_right) // 2,
        "y": (box_top + box_bottom) // 2,
        "rgb": (red, green, blue),
        "count": cluster_count,
        "density": round(density, 3),
        "rect": (box_left, box_top, box_right, box_bottom),
    }


# ---------------------------------------------------------------------------
# 창 찾기 (순수 함수)
# ---------------------------------------------------------------------------
def window_title_matches(title, class_name=""):
    """제목/클래스명이 롤토체스 단독 클라이언트 창인지.

    * 제목에 '전략적 팀 전투' / 'Teamfight Tactics' / 'TFT' / '롤토체스'
    * 또는 UnrealWindow 클래스 + Riot 표기 (새 클라이언트의 창 클래스)
    """
    text = str(title or "").lower()
    for keyword in TFT_TITLE_KEYWORDS:
        if keyword in text:
            return True
    klass = str(class_name or "").lower()
    for hint in TFT_CLASS_HINTS:
        if hint in klass and "riot" in text:
            return True
    return False


SW_HIDE = 0
SW_SHOWNA = 8                     # 보이기만 하고 포커스는 빼앗지 않음
CLICK_AVOID_DELAY = 0.03          # 내 창을 숨기고 클릭까지 기다리는 시간 (초)


def click_with_window_avoidance(x, y, avoid_rect, is_visible, hide, show, click,
                                sleep=None):
    """내 창이 클릭 지점을 덮고 있으면 잠깐 숨겼다가 클릭하고 되돌린다 (v3.2).

    is_visible()/hide()/show()/click() 은 실제 창·마우스 동작을 하는 콜백이다.
    (테스트에서는 호출 순서를 기록하는 함수를 넣어 검증한다)
    반환값은 click() 의 결과. 창이 가리지 않으면 곧바로 클릭한다.
    """
    rect = normalize_optional_rect(avoid_rect)
    covering = bool(rect) and is_inside_rect(rect, x, y)
    if not covering:
        return click()
    try:
        visible = bool(is_visible())
    except Exception:
        visible = False
    if not visible:
        return click()
    hide()
    try:
        if sleep is not None:
            sleep(CLICK_AVOID_DELAY)
        return click()
    finally:
        show()


def pick_tft_window(windows):
    """창 목록에서 롤체 클라이언트 창 하나를 고른다. 없으면 None.

    * 보이는 창, 최소화 아님, 게임 창다운 크기(400x300 이상)만
    * 제목이 확실한 창(Teamfight Tactics/전략적 팀 전투)을 가장 우선
    * 그다음 UnrealWindow 클래스, 그다음 큰 창
    """
    best = None
    best_score = None
    for window in windows or []:
        if not isinstance(window, dict):
            continue
        if not window.get("visible", True) or window.get("minimized"):
            continue
        rect = window.get("rect")
        if not rect:
            continue
        width, height = rect_size(rect)
        if width < TFT_MIN_WINDOW_W or height < TFT_MIN_WINDOW_H:
            continue
        title = window.get("title") or ""
        class_name = window.get("class_name") or ""
        if "자동 수락" in title or "자동수락" in title:
            continue
        if not window_title_matches(title, class_name):
            continue
        score = float(width * height)
        lowered = title.lower()
        if "teamfight tactics" in lowered or "전략적 팀 전투" in title or "롤토체스" in title:
            score += 1e12
        if "tft" in lowered:
            score += 1e9
        if "unrealwindow" in class_name.lower():
            score += 1e13
        if best_score is None or score > best_score:
            best = window
            best_score = score
    return best


# ---------------------------------------------------------------------------
# Windows 화면 읽기/클릭 (ctypes — 이 컴퓨터에서만, 화면만)
# ---------------------------------------------------------------------------
class TftBackend:
    """화면·마우스를 다루는 최소 인터페이스. (테스트에서는 가짜로 바꿔 쓴다)"""

    name = "none"
    available = False

    def list_windows(self):
        return []

    def pixel(self, x, y):
        return None

    def capture_region(self, rect):
        return None

    def capture_window(self, hwnd, rect=None):
        """그 창만 찍는다 (v3.2 PrintWindow). 기본 구현은 지원하지 않음."""
        return None

    def cursor_pos(self):
        return None

    def click(self, x, y):
        return False

    def click_avoiding(self, x, y, avoid_rect=None, avoid_hwnd=None):
        """내 창이 클릭 지점을 덮으면 잠깐 숨기고 클릭한다 (v3.2).

        기본 구현은 피하지 않고 그냥 클릭한다. (테스트용 백엔드)
        """
        return self.click(x, y)


class WindowsTftBackend(TftBackend):
    """user32 / gdi32 만 쓰는 구현. Windows 가 아니면 만들어지지 않는다."""

    name = "windows"
    available = True

    SRCCOPY = 0x00CC0020
    MOUSEEVENTF_LEFTDOWN = 0x0002
    MOUSEEVENTF_LEFTUP = 0x0004
    CLR_INVALID = 0xFFFFFFFF
    PW_RENDERFULLCONTENT = 0x00000002   # PrintWindow 에서 DirectX 화면까지 찍기

    def __init__(self):
        import ctypes
        from ctypes import wintypes

        self.ctypes = ctypes
        self.wintypes = wintypes
        self.user32 = ctypes.windll.user32
        self.gdi32 = ctypes.windll.gdi32

        wndproc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        self._wndproc_type = wndproc
        self.user32.EnumWindows.argtypes = [wndproc, wintypes.LPARAM]
        self.user32.EnumWindows.restype = wintypes.BOOL
        self.user32.IsWindowVisible.restype = wintypes.BOOL
        self.user32.IsIconic.restype = wintypes.BOOL
        self.user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        self.user32.GetWindowRect.restype = wintypes.BOOL
        self.user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        self.user32.ShowWindow.restype = wintypes.BOOL
        try:
            self.user32.PrintWindow.argtypes = [wintypes.HWND, wintypes.HDC, wintypes.UINT]
            self.user32.PrintWindow.restype = wintypes.BOOL
            self.print_window_available = True
        except Exception:
            self.print_window_available = False
        self.user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
        self.user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        self.user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        self.user32.IsWindowVisible.argtypes = [wintypes.HWND]
        self.user32.IsIconic.argtypes = [wintypes.HWND]
        self.user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        self.user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
        self.user32.GetDC.argtypes = [wintypes.HWND]
        self.user32.GetDC.restype = wintypes.HDC
        self.user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
        self.user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
        self.user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
        self.user32.mouse_event.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
                                            wintypes.DWORD, ctypes.c_void_p]
        self.gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
        self.gdi32.CreateCompatibleDC.restype = wintypes.HDC
        self.gdi32.CreateCompatibleBitmap.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
        self.gdi32.CreateCompatibleBitmap.restype = wintypes.HBITMAP
        self.gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
        self.gdi32.SelectObject.restype = wintypes.HGDIOBJ
        self.gdi32.BitBlt.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                      ctypes.c_int, wintypes.HDC, ctypes.c_int, ctypes.c_int,
                                      wintypes.DWORD]
        self.gdi32.GetPixel.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
        self.gdi32.GetPixel.restype = wintypes.DWORD
        # 화면을 메모리로 복사할 때는 DIB 섹션을 쓴다.
        # (GetDIBits 는 비트맵이 DC 에 선택되어 있으면 실패한다)
        self.gdi32.CreateDIBSection.argtypes = [
            wintypes.HDC, ctypes.c_void_p, wintypes.UINT,
            ctypes.POINTER(ctypes.c_void_p), wintypes.HANDLE, wintypes.DWORD]
        self.gdi32.CreateDIBSection.restype = wintypes.HBITMAP
        self.gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
        self.gdi32.DeleteDC.argtypes = [wintypes.HDC]

    # -- 창 -----------------------------------------------------------------
    def list_windows(self):
        ctypes = self.ctypes
        wintypes = self.wintypes
        found = []

        def callback(hwnd, _lparam):
            try:
                if not self.user32.IsWindowVisible(hwnd):
                    return True
                length = self.user32.GetWindowTextLengthW(hwnd)
                title_buffer = ctypes.create_unicode_buffer(length + 2)
                self.user32.GetWindowTextW(hwnd, title_buffer, length + 2)
                title = title_buffer.value
                class_buffer = ctypes.create_unicode_buffer(256)
                self.user32.GetClassNameW(hwnd, class_buffer, 256)
                rect = self._client_rect(hwnd)
                if rect is None:
                    return True
                width, height = rect_size(rect)
                if width <= 0 or height <= 0:
                    return True
                found.append({
                    "hwnd": int(hwnd),
                    "title": title,
                    "class_name": class_buffer.value,
                    "rect": rect,
                    "visible": True,
                    "minimized": bool(self.user32.IsIconic(hwnd)),
                })
            except Exception:
                return True
            return True

        try:
            self.user32.EnumWindows(self._wndproc_type(callback), 0)
        except Exception:
            return found
        return found

    def _client_rect(self, hwnd):
        wintypes = self.wintypes
        rect = wintypes.RECT()
        if not self.user32.GetClientRect(hwnd, self.ctypes.byref(rect)):
            return None
        point = wintypes.POINT(0, 0)
        if not self.user32.ClientToScreen(hwnd, self.ctypes.byref(point)):
            return None
        return (point.x, point.y, point.x + rect.right, point.y + rect.bottom)

    # -- 화면 ---------------------------------------------------------------
    def pixel(self, x, y):
        ctypes = self.ctypes
        hdc = self.user32.GetDC(0)
        if not hdc:
            return None
        try:
            color = int(self.gdi32.GetPixel(hdc, int(x), int(y)))
        finally:
            self.user32.ReleaseDC(0, hdc)
        if color == self.CLR_INVALID or color < 0:
            return None
        return (color & 0xFF, (color >> 8) & 0xFF, (color >> 16) & 0xFF)

    # -- 캡처 도우미 -------------------------------------------------------
    def _make_dib(self, width, height):
        """32bpp 위→아래 DIB + 그것을 선택한 메모리 DC. 실패하면 None."""
        ctypes = self.ctypes
        wintypes = self.wintypes
        width = int(width)
        height = int(height)
        if width <= 0 or height <= 0:
            return None

        class BITMAPINFOHEADER(ctypes.Structure):
            _fields_ = [
                ("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG),
                ("biHeight", wintypes.LONG), ("biPlanes", wintypes.WORD),
                ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
                ("biClrImportant", wintypes.DWORD),
            ]

        header = BITMAPINFOHEADER()
        header.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        header.biWidth = width
        header.biHeight = -height              # 위→아래 순서
        header.biPlanes = 1
        header.biBitCount = 32
        header.biCompression = 0               # BI_RGB

        bits = ctypes.c_void_p()
        screen = self.user32.GetDC(0)
        if not screen:
            return None
        try:
            bitmap = self.gdi32.CreateDIBSection(screen, ctypes.byref(header), 0,
                                                 ctypes.byref(bits), None, 0)
            memory = self.gdi32.CreateCompatibleDC(screen) if bitmap else None
        finally:
            self.user32.ReleaseDC(0, screen)
        if not bitmap or not memory or not bits:
            if memory:
                self.gdi32.DeleteDC(memory)
            if bitmap:
                self.gdi32.DeleteObject(bitmap)
            return None
        old_object = self.gdi32.SelectObject(memory, bitmap)
        return bitmap, memory, bits, old_object

    def _free_dib(self, made):
        """_make_dib() 결과를 정리한다."""
        if not made:
            return
        bitmap, memory, _bits, old_object = made
        try:
            if old_object:
                self.gdi32.SelectObject(memory, old_object)
        except Exception:
            pass
        try:
            self.gdi32.DeleteObject(bitmap)
        except Exception:
            pass
        try:
            self.gdi32.DeleteDC(memory)
        except Exception:
            pass

    def capture_region(self, rect):
        """화면(GetDC(0)/BitBlt)에서 그 사각형을 찍는다. (가려진 부분은 그대로)"""
        ctypes = self.ctypes
        left, top, right, bottom = normalize_rect(rect)
        width = right - left
        height = bottom - top
        if width <= 0 or height <= 0:
            return None
        made = self._make_dib(width, height)
        if made is None:
            return None
        bitmap, memory, bits, _old = made
        screen = self.user32.GetDC(0)
        if not screen:
            self._free_dib(made)
            return None
        try:
            if not self.gdi32.BitBlt(memory, 0, 0, width, height, screen, left, top,
                                     self.SRCCOPY):
                return None
            return ctypes.string_at(bits, width * height * 4), width, height
        except Exception:
            return None
        finally:
            self.user32.ReleaseDC(0, screen)
            self._free_dib(made)

    def capture_window(self, hwnd, rect=None):
        """PrintWindow 로 그 창만 찍는다 (v3.2). 가려져 있어도 내용이 나온다.

        rect : 화면 좌표에서 잘라 낼 영역(보통 그 창의 클라이언트 영역).
               None 이면 창 전체.
        실패하거나 기능이 없으면 None. (호출한 쪽이 화면 캡처로 폴백한다)
        """
        ctypes = self.ctypes
        wintypes = self.wintypes
        if not hwnd or not getattr(self, "print_window_available", False):
            return None

        window_rect = wintypes.RECT()
        if not self.user32.GetWindowRect(int(hwnd), ctypes.byref(window_rect)):
            return None
        win_left = int(window_rect.left)
        win_top = int(window_rect.top)
        win_width = int(window_rect.right) - win_left
        win_height = int(window_rect.bottom) - win_top
        if win_width <= 0 or win_height <= 0:
            return None

        full = self._make_dib(win_width, win_height)
        if full is None:
            return None
        full_bitmap, full_memory, full_bits, _old = full
        part = None
        try:
            if not self.user32.PrintWindow(int(hwnd), full_memory,
                                           self.PW_RENDERFULLCONTENT):
                return None
            if rect is None:
                return ctypes.string_at(full_bits, win_width * win_height * 4), win_width, win_height

            # PrintWindow 는 '창 전체'를 창 좌완상에 그리므로, 클라이언트 영역을
            # 화면 좌표에서 잘라 내려면 창 좌상단과의 차이만큼 오프셋을 준다.
            crop = normalize_rect(rect)
            left = max(0, crop[0] - win_left)
            top = max(0, crop[1] - win_top)
            width = min(win_width - left, crop[2] - crop[0])
            height = min(win_height - top, crop[3] - crop[1])
            if width <= 0 or height <= 0:
                return None
            if left == 0 and top == 0 and width == win_width and height == win_height:
                return ctypes.string_at(full_bits, win_width * win_height * 4), win_width, win_height

            part = self._make_dib(width, height)
            if part is None:
                return None
            part_bitmap, part_memory, part_bits, _part_old = part
            if not self.gdi32.BitBlt(part_memory, 0, 0, width, height,
                                     full_memory, left, top, self.SRCCOPY):
                return None
            return ctypes.string_at(part_bits, width * height * 4), width, height
        except Exception:
            return None
        finally:
            if part is not None:
                self._free_dib(part)
            self._free_dib(full)

    # -- 마우스 -------------------------------------------------------------
    def cursor_pos(self):
        wintypes = self.wintypes
        point = wintypes.POINT()
        if not self.user32.GetCursorPos(self.ctypes.byref(point)):
            return None
        return int(point.x), int(point.y)

    def click_avoiding(self, x, y, avoid_rect=None, avoid_hwnd=None):
        """내 앱 창이 클릭 지점을 덮고 있으면 잠깐 숟기고 클릭한다 (v3.2)."""
        if not avoid_hwnd:
            return self.click(x, y)
        hwnd = int(avoid_hwnd)

        def visible():
            return bool(self.user32.IsWindowVisible(hwnd))

        def hide():
            self.user32.ShowWindow(hwnd, SW_HIDE)

        def show():
            # 포커스를 빼앗지 않고 다시 보이기만 한다
            self.user32.ShowWindow(hwnd, SW_SHOWNA)

        return click_with_window_avoidance(x, y, avoid_rect, visible, hide, show,
                                           lambda: self.click(x, y), time.sleep)

    def focus_window(self, hwnd):
        if not hwnd:
            return
        try:
            self.user32.SetForegroundWindow(hwnd)
            time.sleep(0.04)
        except Exception:
            pass

    def click(self, x, y):
        """한 번 클릭하고 커서를 원래 자리로 즉시 돌려놓는다."""
        original = self.cursor_pos()
        try:
            self.user32.SetCursorPos(int(x), int(y))
            time.sleep(0.08)
            self.user32.mouse_event(self.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, None)
            time.sleep(0.07)
            self.user32.mouse_event(self.MOUSEEVENTF_LEFTUP, 0, 0, 0, None)
            time.sleep(0.05)
            return True
        except Exception:
            return False
        finally:
            if original:
                try:
                    self.user32.SetCursorPos(original[0], original[1])
                except Exception:
                    pass


def create_tft_backend():
    """이 컴퓨터에서 쓸 수 있는 화면 백엔드. Windows 가 아니면 '없음'."""
    if os.name != "nt":
        return TftBackend()
    try:
        return WindowsTftBackend()
    except Exception:
        return TftBackend()


# ===========================================================================
# v3.1 : 인게임(게임 진행) 판정
# ===========================================================================
#
# 게임이 시작된 뒤에는 롤체 감시가 마우스를 절대 건드리지 않아야 합니다.
# (v3.0 은 인게임 증강 선택 화면을 수락 버튼으로 오인해 증강을 임의로
#  골랐습니다.) 세 신호 중 하나라도 맞으면 인게임으로 봅니다.
#   1) 프로세스 : League of Legends.exe 실행 중     (CreateToolhelp32Snapshot)
#   2) 창       : RiotWindowClass / 'League of Legends (TM) Client'
#                 이면서 보이는(IsWindowVisible) + 200x200 이상 + 최소화 아님
#                 (v3.2: EnumWindows 로 모든 최상위 창을 검사)
#   3) LCU 상태 : gameflow phase 가 IN_GAME_PHASES 중 하나
#
# 비Windows·테스트 환경에서는 InGameDetector 에 함수를 직접 넣어(mocking)
# 같은 판정을 그대로 검증할 수 있습니다.

TH32CS_SNAPPROCESS = 0x00000002
MAX_PATH_CHARS = 260


def phase_is_in_game(phase):
    """LCU gameflow phase 가 '게임 진행 중' 인지."""
    return isinstance(phase, str) and phase in IN_GAME_PHASES


def windows_process_names():
    """실행 중인 프로세스 이름 목록 (Windows, 표준 ctypes). 실패하면 빈 목록."""
    if os.name != "nt":
        return []
    try:
        import ctypes
        from ctypes import wintypes
    except ImportError:
        return []

    names = []
    snapshot = None
    try:
        class PROCESSENTRY32W(ctypes.Structure):
            _fields_ = [
                ("dwSize", wintypes.DWORD),
                ("cntUsage", wintypes.DWORD),
                ("th32ProcessID", wintypes.DWORD),
                ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)),
                ("th32ModuleID", wintypes.DWORD),
                ("cntThreads", wintypes.DWORD),
                ("th32ParentProcessID", wintypes.DWORD),
                ("pcPriClassBase", ctypes.c_long),
                ("dwFlags", wintypes.DWORD),
                ("szExeFile", wintypes.WCHAR * MAX_PATH_CHARS),
            ]

        kernel32 = ctypes.windll.kernel32
        kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
        kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
        kernel32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
        kernel32.Process32FirstW.restype = wintypes.BOOL
        kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
        kernel32.Process32NextW.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

        snapshot = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
        try:
            handle_value = int(snapshot or 0)
        except (TypeError, ValueError):
            handle_value = 0
        if handle_value in (0, -1) or handle_value == ctypes.c_void_p(-1).value:
            return []
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        if not kernel32.Process32FirstW(snapshot, ctypes.byref(entry)):
            return []
        while True:
            names.append(entry.szExeFile)
            if not kernel32.Process32NextW(snapshot, ctypes.byref(entry)):
                break
    except Exception:
        return names
    finally:
        if snapshot:
            try:
                ctypes.windll.kernel32.CloseHandle(snapshot)
            except Exception:
                pass
    return names


def league_game_process_running(process_names=None, process_name=LEAGUE_GAME_PROCESS):
    """League of Legends.exe(게임 본체)가 실행 중인지. (인게임 판정)"""
    if process_names is None:
        process_names = windows_process_names()
    target = str(process_name or "").strip().lower()
    if not target:
        return False
    for name in process_names or []:
        if str(name).strip().lower() == target:
            return True
    return False


def window_class_is_game(class_name, target=LEAGUE_GAME_WINDOW_CLASS):
    """창 클래스명이 게임 본체 창(RiotWindowClass)인지."""
    return str(class_name or "").strip().lower() == str(target or "").strip().lower()


def window_title_is_game(title, target=LEAGUE_GAME_WINDOW_TITLE):
    """창 제목이 게임 본체 창('League of Legends (TM) Client')인지."""
    wanted = str(target or "").strip().lower()
    if not wanted:
        return False
    return wanted in str(title or "").strip().lower()


def game_window_rect_ok(rect, min_width=GAME_WINDOW_MIN_WIDTH,
                        min_height=GAME_WINDOW_MIN_HEIGHT):
    """GetWindowRect 크기가 '실제로 보이는 게임 창'으로 볼 만한지 (200x200 이상)."""
    if not rect:
        return False
    try:
        width, height = rect_size(rect)
    except (TypeError, ValueError):
        return False
    return width >= int(min_width) and height >= int(min_height)


def is_live_game_window(title, class_name, rect, visible=True, minimized=False,
                        class_name_target=LEAGUE_GAME_WINDOW_CLASS,
                        title_target=LEAGUE_GAME_WINDOW_TITLE,
                        min_width=GAME_WINDOW_MIN_WIDTH,
                        min_height=GAME_WINDOW_MIN_HEIGHT):
    """지금 화면에 떠 있는 게임 본체 창인지 (v3.2).

    * 숨김(IsWindowVisible 거짓) 창 → 아님
    * 최소화(IsIconic 참) 창        → 아님
    * GetWindowRect 가 200x200 미만 → 아님
    * 클래스 RiotWindowClass 또는 제목 'League of Legends (TM) Client' → 맞음

    v3.1 처럼 FindWindowW 결과만으로 판정하지 않는다. (FindWindowW 는 숨겨진
    창도 찾고 1개만 돌려주므로, 로비에서 숨은 창 때문에 인게임으로 오판했다)
    """
    if not visible or minimized:
        return False
    if not game_window_rect_ok(rect, min_width, min_height):
        return False
    if window_class_is_game(class_name, class_name_target):
        return True
    return window_title_is_game(title, title_target)


def _enumerate_top_level_windows():
    """모든 최상위 창의 (제목/클래스/사각형/보임/최소화). Windows 전용.

    비Windows 이거나 실패하면 빈 목록. (EnumWindows 는 숨김 창도 포함한다)
    """
    if os.name != "nt":
        return []
    try:
        import ctypes
        from ctypes import wintypes
    except ImportError:
        return []

    found = []
    try:
        user32 = ctypes.windll.user32
        wndenumproc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        user32.EnumWindows.argtypes = [wndenumproc, wintypes.LPARAM]
        user32.EnumWindows.restype = wintypes.BOOL
        user32.IsWindowVisible.argtypes = [wintypes.HWND]
        user32.IsWindowVisible.restype = wintypes.BOOL
        user32.IsIconic.argtypes = [wintypes.HWND]
        user32.IsIconic.restype = wintypes.BOOL
        user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        user32.GetWindowRect.restype = wintypes.BOOL
        user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
        user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]

        def callback(hwnd, _lparam):
            try:
                length = int(user32.GetWindowTextLengthW(hwnd) or 0)
                buffer = ctypes.create_unicode_buffer(max(length, 0) + 2)
                user32.GetWindowTextW(hwnd, buffer, len(buffer))
                class_buffer = ctypes.create_unicode_buffer(256)
                user32.GetClassNameW(hwnd, class_buffer, 256)
                rect = wintypes.RECT()
                if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
                    return True
                found.append({
                    "hwnd": int(hwnd),
                    "title": buffer.value or "",
                    "class_name": class_buffer.value or "",
                    "rect": (int(rect.left), int(rect.top),
                             int(rect.right), int(rect.bottom)),
                    "visible": bool(user32.IsWindowVisible(hwnd)),
                    "minimized": bool(user32.IsIconic(hwnd)),
                })
            except Exception:
                return True
            return True

        user32.EnumWindows(wndenumproc(callback), 0)
    except Exception:
        return found
    return found


def windows_in_game_window_present(windows=None,
                                   class_name=LEAGUE_GAME_WINDOW_CLASS,
                                   title=LEAGUE_GAME_WINDOW_TITLE,
                                   min_width=GAME_WINDOW_MIN_WIDTH,
                                   min_height=GAME_WINDOW_MIN_HEIGHT):
    """화면에 실제로 떠 있는 게임 본체 창이 있는지 확인한다 (v3.2).

    windows 를 넘기면 그 목록만으로 판정한다(테스트·진단용).
    각 항목: {"title", "class_name", "rect", "visible", "minimized"}
    """
    if windows is None:
        windows = _enumerate_top_level_windows()
    for window in windows or []:
        if not isinstance(window, dict):
            continue
        if is_live_game_window(window.get("title"), window.get("class_name"),
                               window.get("rect"),
                               bool(window.get("visible", True)),
                               bool(window.get("minimized")),
                               class_name, title, min_width, min_height):
            return True
    return False


class InGameDetector:
    """지금 '게임 진행 중(인게임)' 인지 세 신호로 판정한다 (v3.1).

    * process_running() → True/False
    * window_present()  → True/False
    * phase_getter()    → 'InProgress' 같은 LCU gameflow phase 문자열
    테스트에서는 세 함수를 직접 넣어 Windows 없이도 검증한다.
    """

    def __init__(self, process_running=None, window_present=None, phase_getter=None):
        self._process_running = (process_running if process_running is not None
                                 else league_game_process_running)
        self._window_present = (window_present if window_present is not None
                                else windows_in_game_window_present)
        self._phase_getter = phase_getter

    def set_phase_getter(self, getter):
        self._phase_getter = getter
        return self

    def current_phase(self):
        if self._phase_getter is None:
            return None
        try:
            phase = self._phase_getter()
        except Exception:
            return None
        return phase if isinstance(phase, str) else None

    def check(self, phase=None):
        """(인게임 여부, 이유) 를 돌려준다. 이유는 화면에 보여 줄 짧은 문구."""
        if phase is None:
            phase = self.current_phase()
        if phase_is_in_game(phase):
            return True, "LCU 게임 상태({})".format(phase)
        try:
            if self._process_running():
                return True, "인게임 프로세스({}) 실행 중".format(LEAGUE_GAME_PROCESS)
        except Exception:
            pass
        try:
            if self._window_present():
                return True, "인게임 창({} / {}) 감지".format(
                    LEAGUE_GAME_WINDOW_CLASS, LEAGUE_GAME_WINDOW_TITLE)
        except Exception:
            pass
        return False, None


def create_in_game_detector(phase_getter=None):
    """이 컴퓨터에 맞는 인게임 판정기. (Windows 가 아니면 항상 '아니오')"""
    return InGameDetector(phase_getter=phase_getter)


# ---------------------------------------------------------------------------
# F8 전역 단축키 (롤체 창이 앞에 있어도 누를 수 있게)
# ---------------------------------------------------------------------------
VK_F8 = 0x77


class GlobalHotkey:
    """RegisterHotKey 로 F8 을 잡아 콜백을 부른다 (Windows 전용)."""

    def __init__(self, virtual_key=VK_F8, on_press=None, name="tft-f8"):
        self.virtual_key = int(virtual_key)
        self.on_press = on_press
        self.name = name
        self.registered = False
        self._stop = threading.Event()
        self._thread = None
        self.error = ""

    def start(self, register=None):
        """register() 를 넘기면 테스트에서 등록을 흉내 낼 수 있다."""
        if os.name != "nt" and register is None:
            return False
        self._register = register or self._register_windows_hotkey
        self._thread = threading.Thread(target=self._run, name=self.name, daemon=True)
        self._thread.start()
        return True

    def _register_windows_hotkey(self):
        import ctypes
        if not ctypes.windll.user32.RegisterHotKey(None, 1, 0, self.virtual_key):
            raise OSError("RegisterHotKey failed (다른 프로그램이 F8 을 쓰고 있을 수 있습니다)")
        return True

    def _run(self):
        import ctypes
        from ctypes import wintypes

        class MSG(ctypes.Structure):
            _fields_ = [("hWnd", wintypes.HWND), ("message", wintypes.UINT),
                        ("wParam", wintypes.WPARAM), ("lParam", wintypes.LPARAM),
                        ("time", wintypes.DWORD), ("pt", wintypes.POINT)]

        user32 = ctypes.windll.user32
        try:
            user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int,
                                              wintypes.UINT, wintypes.UINT]
            user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
            user32.PeekMessageW.argtypes = [ctypes.POINTER(MSG), wintypes.HWND, wintypes.UINT,
                                            wintypes.UINT, wintypes.UINT]
        except Exception:
            pass

        try:
            self.registered = bool(self._register())
        except Exception as error:
            self.error = str(error)
            return
        if not self.registered:
            return

        message = MSG()
        try:
            while not self._stop.is_set():
                while ctypes.windll.user32.PeekMessageW(ctypes.byref(message), None, 0, 0, 1):
                    if message.message == 0x0312:      # WM_HOTKEY
                        try:
                            if self.on_press:
                                self.on_press()
                        except Exception:
                            pass
                    ctypes.windll.user32.TranslateMessage(ctypes.byref(message))
                    ctypes.windll.user32.DispatchMessageW(ctypes.byref(message))
                time.sleep(0.05)
        finally:
            try:
                ctypes.windll.user32.UnregisterHotKey(None, 1)
            except Exception:
                pass
            self.registered = False

    def stop(self):
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=0.4)


# ---------------------------------------------------------------------------
# 롤체 감시 엔진 (LCU 와 별개로 돈다)
# ---------------------------------------------------------------------------
class TftWatcher:
    """롤체 단독 클라이언트 창을 보다가 수락 버튼이 뜨면 대신 눌러 준다.

    tick() 한 번이 한 순간이다. 시계·화면(backend)을 밖에서 넣을 수 있어
    단위 테스트에서 시간을 마음대로 흘려 보낼 수 있다.
    """

    def __init__(self, tft_settings=None, on_event=None, clock=time.monotonic,
                 backend=None, in_game_detector=None, phase_getter=None,
                 own_window_rect=None, own_window_hwnd=None):
        self.settings = normalize_tft_settings(tft_settings)
        self.enabled = self.settings["enabled"]
        self.accept_delay = self.settings["delay"]
        self.cooldown = self.settings["cooldown"]
        self.rx = self.settings["rx"]
        self.ry = self.settings["ry"]
        self.button_rgb = self.settings["button_rgb"]
        self.auto_detect = self.settings["auto_detect"]

        self.backend = backend if backend is not None else create_tft_backend()

        # v3.1: 인게임(게임 진행) 판정. 게임 중에는 마우스를 건드리지 않는다.
        self.detector = (in_game_detector if in_game_detector is not None
                         else create_in_game_detector(phase_getter=phase_getter))
        if phase_getter is not None and hasattr(self.detector, "set_phase_getter"):
            self.detector.set_phase_getter(phase_getter)
        self.in_game = False
        self.in_game_reason = None
        self._in_game_at = -999.0

        self.click_count = 0
        self.status = Status("롤체 자동 수락 꺼짐", "켜면 롤체 수락 버튼을 대신 눌러 줍니다.", LEVEL_IDLE)

        self._on_event = on_event
        self._clock = clock
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._commands = queue.Queue()

        self._window = None
        self._window_at = -999.0
        self._last_auto_scan = -999.0
        self._candidate = None
        self._armed = False
        self._deadline = None
        self._cooldown_until = -999.0
        self._baseline = None
        self._calibration_deadline = None
        self._calibration_countdown = TFT_CALIBRATION_COUNTDOWN
        self._capture_failures = 0

        # v3.2: 내 앱(GUI) 창 — 자동 감지 후보에서 빼고, 클릭 직전에 잠깐 숨긴다
        self._own_window_rect_source = own_window_rect
        self._own_window_rect_value = (None if callable(own_window_rect)
                                       else normalize_optional_rect(own_window_rect))
        self._own_window_hwnd_source = own_window_hwnd
        self._own_window_hwnd_value = None
        self._capture_excluded = False
        if own_window_hwnd is not None and not callable(own_window_hwnd):
            try:
                self._own_window_hwnd_value = int(own_window_hwnd) or None
            except (TypeError, ValueError):
                self._own_window_hwnd_value = None

        # v3.2: 자동 감지 디바운스 — 서로 다른 캡처 2회 연속 확인
        self._auto_streak = 0
        self._auto_streak_scan = 0
        self._auto_scan_id = 0

    # -- 바깥에서 쓰는 설정 -------------------------------------------------
    @property
    def calibrated(self):
        return self.rx is not None and self.ry is not None

    def snapshot(self):
        """settings.json 의 'tft' 에 저장할 값."""
        return {
            "enabled": bool(self.enabled),
            "delay": normalize_delay(self.accept_delay),
            "rx": self.rx,
            "ry": self.ry,
            "button_rgb": list(self.button_rgb) if self.button_rgb else None,
            "auto_detect": bool(self.auto_detect),
            "cooldown": normalize_cooldown(self.cooldown),
            "window_size": self.settings.get("window_size"),
            "saved_at": self.settings.get("saved_at") or "",
        }

    # -- 내 앱 창 (v3.2) ----------------------------------------------------
    def own_window_rect(self):
        """롤체 화면 읽기·클릭에서 피해야 할 내 앱 창 영역(화면 좌표).

        보이지 않거나(숨김·최소화) 모르면 None. app.pyw 가 자기 창을 옮길 때마다
        submit("own_rect", rect) 로 알려 준다.
        """
        source = self._own_window_rect_source
        if source is None:
            return self._own_window_rect_value
        try:
            value = source() if callable(source) else source
        except Exception:
            return None
        return normalize_optional_rect(value)

    def set_capture_excluded(self, excluded=True):
        self._capture_excluded = bool(excluded)

    def own_window_hwnd(self):
        """내 앱 창 핸들(Windows). 모르면 None."""
        source = self._own_window_hwnd_source
        if source is None:
            return self._own_window_hwnd_value
        try:
            value = source() if callable(source) else source
        except Exception:
            return None
        try:
            return int(value) or None if value else None
        except (TypeError, ValueError):
            return None

    def _exclusion_rects_for(self, window_rect):
        """내 창과 롤체 창이 겹치는 부분을 '캡처 이미지 기준' 좌표로 돌려준다."""
        own = self.own_window_rect()
        if own is None:
            return []
        window = normalize_rect(window_rect)
        left = max(window[0], own[0])
        top = max(window[1], own[1])
        right = min(window[2], own[2])
        bottom = min(window[3], own[3])
        if right - left < 2 or bottom - top < 2:
            return []
        return [(left - window[0], top - window[1],
                 right - window[0], bottom - window[1])]

    def set_enabled(self, enabled):
        enabled = bool(enabled)
        if enabled == self.enabled:
            return
        self.enabled = enabled
        self._reset_session()
        self._baseline = None
        if enabled:
            self._log("롤체 자동 수락을 켰습니다. ({} 지연{})".format(
                delay_text(self.accept_delay),
                ", 위치 지정됨" if self.calibrated else ", 자동 감지"))
            self._set_status(Status("롤체 감시 시작", "롤토체스(TFT) 창을 찾습니다.", LEVEL_OK))
        else:
            self._log("롤체 자동 수락을 껐습니다.")
            self._set_status(Status("롤체 자동 수락 꺼짐", "켜면 롤체 수락 버튼을 대신 눌러 줍니다.",
                                    LEVEL_IDLE))
        self._emit("changed", self.snapshot())

    def set_delay(self, seconds):
        self.accept_delay = normalize_delay(seconds)
        self._emit("changed", self.snapshot())

    def set_auto_detect(self, on):
        self.auto_detect = bool(on)
        self._reset_session()
        self._emit("changed", self.snapshot())

    def set_cooldown(self, seconds):
        self.cooldown = normalize_cooldown(seconds)
        self._emit("changed", self.snapshot())

    def clear_calibration(self):
        self.rx = self.ry = None
        self.button_rgb = None
        self._reset_session()
        self._emit("changed", self.snapshot())
        self._log("롤체 수락 위치 지정을 지웠습니다. 자동 감지로 동작합니다.")

    # -- 인게임 판정 (v3.1) -----------------------------------------------
    def set_phase_source(self, source=None):
        """AutoAcceptEngine(또는 phase 를 돌려주는 함수)을 인게임 판정에 연결한다.

        source 가 None 이면 연결을 끊는다(프로세스·창 신호만 사용).
        """
        if source is None:
            getter = None
        elif callable(source) and not hasattr(source, "phase"):
            getter = source
        else:
            getter = lambda: getattr(source, "phase", None)
        if self.detector is None:
            self.detector = create_in_game_detector(phase_getter=getter)
        else:
            self.detector.set_phase_getter(getter)
        return getter

    def current_phase(self):
        """인게임 판정에 쓰는 현재 LCU gameflow phase (모르면 None)."""
        if self.detector is None:
            return None
        return self.detector.current_phase()

    def _check_in_game(self, now, force=False):
        """인게임 여부를 확인한다. 값은 잠시 캐시해 매 tick 비용을 줄인다."""
        if not force and (now - self._in_game_at) < INGAME_CHECK_INTERVAL:
            return self.in_game, self.in_game_reason
        self._in_game_at = now
        detected, reason = False, None
        if self.detector is not None:
            try:
                detected, reason = self.detector.check()
            except Exception:
                detected, reason = False, None
        changed = bool(detected) != bool(self.in_game)
        self.in_game = bool(detected)
        self.in_game_reason = reason if detected else None
        if changed:
            if detected:
                self._log("인게임으로 판정되어 롤체 감시와 마우스 동작을 멈춥니다. ({})".format(
                    reason or "게임 진행 중"))
            else:
                self._log("인게임이 끝나 로비 감시로 돌아왔습니다.")
        return self.in_game, self.in_game_reason

    def _hold_for_in_game(self):
        """인게임 중: 세션을 비우고 마우스를 건드리지 않는 대기 상태로 만든다."""
        self._reset_session()
        self._calibration_deadline = None
        self._candidate = None
        self._set_status(Status(
            IN_GAME_STATUS_TITLE,
            "{} · 게임이 끝나면 로비 감시로 자동 복귀합니다.".format(
                self.in_game_reason or "게임 진행 중"),
            LEVEL_OK))

    def stop(self):
        self._stop.set()
        self._wake.set()

    # -- UI 스레드 → 감시 스레드 명령 ---------------------------------------
    def submit(self, name, value=None):
        self._commands.put((name, value))
        self._wake.set()

    def apply_commands(self):
        while True:
            try:
                name, value = self._commands.get_nowait()
            except queue.Empty:
                return
            if name == "enabled":
                self.set_enabled(value)
            elif name == "delay":
                self.set_delay(value)
            elif name == "auto_detect":
                self.set_auto_detect(value)
            elif name == "calibrate":
                # F8 / 지금 바로 찍기
                self._calibration_deadline = None
                if self._check_in_game(self._clock(), force=True)[0]:
                    self._log("게임 진행 중에는 롤체 수락 위치를 저장하지 않습니다.")
                    self._hold_for_in_game()
                    continue
                self.calibrate_now()
            elif name == "begin_calibration":
                if self._check_in_game(self._clock(), force=True)[0]:
                    self._log("게임 진행 중에는 롤체 수락 위치를 지정할 수 없습니다.")
                    self._hold_for_in_game()
                    continue
                self.begin_calibration(value)
            elif name == "own_rect":
                self._own_window_rect_value = normalize_optional_rect(value)
            elif name == "own_hwnd":
                try:
                    self._own_window_hwnd_value = int(value) or None if value else None
                except (TypeError, ValueError):
                    self._own_window_hwnd_value = None
            elif name == "clear_position":
                self.clear_calibration()
            elif name == "cancel_calibration":
                self._calibration_deadline = None
                self._set_status(Status("위치 지정 취소됨", "다시 [롤체 수락 위치 지정]을 눌러 주세요.",
                                        LEVEL_OK))

    # -- 이벤트 -------------------------------------------------------------
    def _emit(self, kind, payload=None):
        if self._on_event:
            self._on_event(kind, payload)

    def _log(self, message):
        self._emit("log", message)

    def _set_status(self, status):
        if status != self.status:
            self.status = status
            self._emit("status", status.as_dict())

    # -- 창 찾기 -----------------------------------------------------------
    def _current_window(self, now, force=False):
        if not force and (now - self._window_at) < TFT_WINDOW_SCAN_INTERVAL:
            return self._window
        self._window_at = now
        try:
            windows = self.backend.list_windows()
        except Exception:
            windows = []
        own_hwnd = self.own_window_hwnd()
        if own_hwnd:
            windows = [w for w in (windows or []) if w.get("hwnd") != own_hwnd]
        self._window = pick_tft_window(windows)
        if self._window is None:
            self._capture_failures = 0
        return self._window

    # -- 위치 지정(캘리브레이션) -------------------------------------------
    def begin_calibration(self, countdown=None):
        """[롤체 수락 위치 지정] — 몇 초 뒤 현재 마우스 위치를 저장한다."""
        seconds = TFT_CALIBRATION_COUNTDOWN if countdown is None else float(countdown)
        seconds = max(0.0, min(10.0, seconds))
        self._calibration_countdown = seconds
        self._reset_session()
        if seconds <= 0:
            self._calibration_deadline = None
            return self.calibrate_now()
        self._calibration_deadline = self._clock() + seconds
        self._log("{}초 뒤 마우스 위치를 롤체 수락 버튼 위치로 저장합니다. 그 위에 마우스를 두세요.".format(
            int(round(seconds))))
        self._set_status(Status("롤체 수락 위치 지정",
                                "{}초 뒤 마우스 위치를 저장합니다".format(int(round(seconds))),
                                LEVEL_FOUND))
        return None

    def calibrate_now(self):
        """지금 마우스 위치를 창 상대 좌표 + 버튼 색으로 저장한다."""
        window = self._current_window(self._clock(), force=True)
        if not window:
            self._log("롤체 창을 찾지 못해 위치를 저장하지 못했습니다.")
            self._set_status(Status("롤체 창 없음",
                                    "롤토체스를 켠 뒤 [롤체 수락 위치 지정]을 다시 눌러 주세요.",
                                    LEVEL_WARN))
            return None
        position = self.backend.cursor_pos()
        if not position:
            self._log("마우스 위치를 읽지 못해 저장하지 못했습니다.")
            return None
        x, y = position
        rect = normalize_rect(window["rect"])
        if not is_inside_rect(rect, x, y):
            self._log("마우스가 롤체 창 안에 없어 위치를 저장하지 않았습니다. (마우스 {}, {})".format(x, y))
            self._set_status(Status("위치 지정 실패",
                                    "마우스를 롤체 수락 버튼 위에 두고 다시 눌러 주세요.",
                                    LEVEL_WARN))
            return None
        rx, ry = screen_point_to_relative(rect, x, y)
        rgb = self.backend.pixel(x, y)
        self.rx, self.ry = rx, ry
        self.button_rgb = rgb
        self._baseline = None
        self._reset_session()
        width, height = rect_size(rect)
        self.settings["window_size"] = [width, height]
        self.settings["saved_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
        snapshot = self.snapshot()
        self._log("롤체 수락 위치를 저장했습니다. (창 기준 {:.1%}, {:.1%} / 색상 {})".format(
            rx, ry, "{}".format(tuple(rgb)) if rgb else "읽지 못함"))
        if rgb and not is_accept_button_color(rgb):
            self._log("주의: 저장한 색이 수락 버튼 색과 달라 보입니다. 버튼 위에서 다시 지정하면 더 정확합니다.")
        self._set_status(Status("롤체 수락 위치 저장됨",
                                "이제 이 위치의 색 변화를 보고 수락합니다.",
                                LEVEL_OK))
        self._emit("calibrated", snapshot)
        return snapshot

    def cancel_calibration(self):
        self._calibration_deadline = None
        self.submit("cancel_calibration")

    # -- 화면 읽기 ---------------------------------------------------------
    def _auto_candidate(self, window, now, force=False):
        if not force and (now - self._last_auto_scan) < TFT_AUTO_SCAN_INTERVAL:
            return self._candidate
        self._last_auto_scan = now
        self._auto_scan_id += 1
        rect = normalize_rect(window["rect"])

        # 수락 버튼이 뜨는 중앙 하단 작은 영역(전체의 ~3%)만 초고속 캡처
        w_width = max(1, rect[2] - rect[0])
        w_height = max(1, rect[3] - rect[1])
        scan_rect = (
            rect[0] + int(w_width * TFT_DEFAULT_REGION[0]),
            rect[1] + int(w_height * TFT_DEFAULT_REGION[1]),
            rect[0] + int(w_width * TFT_DEFAULT_REGION[2]),
            rect[1] + int(w_height * TFT_DEFAULT_REGION[3]),
        )
        exclusions = self._exclusion_rects_for(scan_rect)
        covered_by_own = bool(exclusions)
        captured = None
        from_pw = False
        if covered_by_own and window.get("hwnd"):
            try:
                pw_cap = self.backend.capture_window(window["hwnd"], scan_rect)
                if pw_cap and not image_is_blank(pw_cap[0]):
                    captured = pw_cap
                    from_pw = True
            except Exception:
                pass
        if captured is None:
            try:
                captured = self.backend.capture_region(scan_rect)
            except Exception:
                captured = None
        if captured and image_is_blank(captured[0]):
            captured = None
        if captured is None and not from_pw and window.get("hwnd"):
            try:
                pw_cap = self.backend.capture_window(window["hwnd"], scan_rect)
                if pw_cap and not image_is_blank(pw_cap[0]):
                    captured = pw_cap
                    from_pw = True
            except Exception:
                pass

        if not captured:
            self._capture_failures += 1
            if self._capture_failures == 1:
                self._log("롤체 화면 캡처 실패 (창: {}x{}, 제목: {})".format(
                    w_width, w_height, window.get("title", "")[:24]))
            if self._capture_failures >= 3:
                self._window = None
            self._candidate = None
            return None
        if not getattr(self, "_logged_scan_once", False):
            self._logged_scan_once = True
            self._log("롤체 감시 시작: {} ({}x{}, pos={},{}, pw={}, excl={})".format(
                window.get("title", "")[:20], w_width, w_height, rect[0], rect[1], int(from_pw), int(self._capture_excluded)))
        self._capture_failures = 0
        image, width, height = captured

        active_exclusions = [] if (from_pw or self._capture_excluded) else exclusions
        found = find_accept_button(image, width, height, region=(0.0, 0.0, 1.0, 1.0), exclude_rects=active_exclusions)
        if not found or found.get("count", 0) < 40 or (found["rect"][2] - found["rect"][0]) < 60:
            self._candidate = None
            return None
        # v3.6.1 인게임 오클릭 완전 차단: 바로 위 정중앙(0.40~0.60, 0.38~0.58)에 보라색 매칭 원이 있는지 2중 확인
        circle_rect = (
            rect[0] + int(w_width * 0.40),
            rect[1] + int(w_height * 0.36),
            rect[0] + int(w_width * 0.60),
            rect[1] + int(w_height * 0.58),
        )
        circle_cap = None
        try:
            if from_pw and window.get("hwnd"):
                circle_cap = self.backend.capture_window(window["hwnd"], circle_rect)
            else:
                circle_cap = self.backend.capture_region(circle_rect)
        except Exception:
            circle_cap = None
        if not circle_cap or not has_match_circle_popup(circle_cap[0], circle_cap[1], circle_cap[2]):
            self._candidate = None
            return None
        x = scan_rect[0] + found["x"]
        y = scan_rect[1] + found["y"]
        if not (from_pw or self._capture_excluded):
            own = self.own_window_rect()
            if own is not None and is_inside_rect(own, x, y):
                self._candidate = None
                return None
        self._candidate = {
            "x": x,
            "y": y,
            "rgb": found["rgb"],
            "density": found["density"],
        }
        return self._candidate

    # -- 세션 -------------------------------------------------------------
    def _reset_session(self):
        self._armed = False
        self._deadline = None
        self._candidate = None
        self._auto_streak = 0
        self._auto_streak_scan = 0

    def _begin_session(self, now, mode):
        self._armed = True
        self._deadline = now + self.accept_delay
        if self.accept_delay > 0:
            self._log("롤체 매칭이 잡혔습니다! {} 뒤 수락합니다. ({})".format(
                delay_text(self.accept_delay), mode))
        else:
            self._log("롤체 매칭이 잡혔습니다! 바로 수락합니다. ({})".format(mode))
        detail = ("{} 후 자동 수락".format(delay_text(self.accept_delay))
                  if self.accept_delay > 0 else "지금 바로 수락합니다")
        self._set_status(Status("롤체 매칭 잡힘!", detail, LEVEL_FOUND))

    def _click(self, x, y, mode):
        # v3.1: 클릭 직전에 인게임을 다시 확인한다 (거의 100% 차단)
        if self._check_in_game(self._clock(), force=True)[0]:
            self._hold_for_in_game()
            self._log("인게임 중이라 롤체 수락 클릭을 보내지 않았습니다.")
            return
        # v3.2: 내 앱 창이 클릭 지점을 덮고 있으면 잠깐 숨겼다가 누른다
        try:
            if hasattr(self.backend, "focus_window") and self._window and self._window.get("hwnd"):
                self.backend.focus_window(self._window["hwnd"])
            ok = self.backend.click_avoiding(x, y, self.own_window_rect(),
                                             self.own_window_hwnd())
        except Exception:
            ok = False
        self._reset_session()
        self._cooldown_until = self._clock() + self.cooldown
        if ok:
            self.click_count += 1
            self._emit("accepted", self.click_count)
            self._log("롤체 수락 버튼을 눌렀습니다. 커서는 원래 자리로 돌려놓았습니다. (누적 {}회, {})".format(
                self.click_count, mode))
            self._set_status(Status("수락 완료!", "다음 매칭을 기다립니다.", LEVEL_DONE))
        else:
            self._log("롤체 수락 클릭을 보내지 못했습니다. (Windows 입력 권한을 확인해 주세요)")
            self._set_status(Status("수락 실패", "화면 클릭을 보내지 못했습니다.", LEVEL_WARN))

    # -- 한 번의 감시 ------------------------------------------------------
    def tick(self):
        try:
            self._tick()
        except Exception as exc:      # 어떤 경우에도 앱은 살아 있어야 한다
            self._log("롤체 감시 오류: {}".format(exc))
        return self.status

    def _tick(self):
        self.apply_commands()
        now = self._clock()

        # 0) v3.1 인게임 보호 — 게임 진행 중에는 감시·클릭·자동 감지를 전혀 하지 않는다.
        #    (감시·클릭 전 맨 앞에서 막고, 세션을 비우고 대기 상태로만 둔다)
        if self._check_in_game(now)[0]:
            self._hold_for_in_game()
            return

        # 1) 위치 지정 카운트다운
        if self._calibration_deadline is not None:
            remaining = self._calibration_deadline - now
            if remaining > 0.05:
                self._set_status(Status(
                    "롤체 수락 위치 지정",
                    "{}초 뒤 마우스 위치를 저장합니다".format(max(1, int(math.ceil(remaining)))),
                    LEVEL_FOUND))
                return
            self._calibration_deadline = None
            self.calibrate_now()
            return

        if not self.enabled:
            self._set_status(Status("롤체 자동 수락 꺼짐",
                                    "켜면 롤체 수락 버튼을 대신 눌러 줍니다.", LEVEL_IDLE))
            return

        if not self.backend.available:
            self._set_status(Status("롤체 감시 준비 안 됨",
                                    "롤체 화면 감시는 Windows 에서만 동작합니다.", LEVEL_WARN))
            return

        window = self._current_window(now)
        if not window:
            self._reset_session()
            self._set_status(Status("롤체 창 대기 중",
                                    "롤토체스(TFT) 클라이언트를 켜면 자동으로 찾습니다.",
                                    LEVEL_IDLE))
            return

        if now < self._cooldown_until:
            self._set_status(Status("수락 완료!", "잠시 뒤 다시 감시합니다.", LEVEL_DONE))
            return

        if self.calibrated:
            self._tick_calibrated(window, now)
        elif self.auto_detect:
            self._tick_auto(window, now)
        else:
            self._set_status(Status("수락 위치 미지정",
                                    "[롤체 수락 위치 지정]을 눌러 버튼 위치를 알려 주세요.",
                                    LEVEL_WARN))

    def _tick_calibrated(self, window, now):
        rect = normalize_rect(window["rect"])
        x, y = relative_point(rect, self.rx, self.ry)
        # v3.2: 내 앱 창이 이 점을 덮고 있으면 그 픽셀은 근거로 쓰지 않는다
        own = self.own_window_rect()
        covered = own is not None and is_inside_rect(own, x, y)
        rgb = None
        if not covered:
            rgb = self.backend.pixel(x, y)
            if rgb is None:
                self._set_status(Status("롤체 화면 읽기 실패",
                                        "창은 찾았지만 화면을 읽지 못했습니다. (보호된 전체 화면일 수 있어요)",
                                        LEVEL_WARN))
                return
        hit = False if covered else detect_at_point(rgb, self.button_rgb, self._baseline)

        if self._armed:
            remaining = self._deadline - now
            if remaining > 0:
                self._set_status(Status("롤체 매칭 잡힘!",
                                        "{} 후 자동 수락".format(remaining_text(remaining)),
                                        LEVEL_FOUND))
                if not hit and not covered:
                    self._reset_session()
                    self._log("롤체 수락 버튼이 사라져 건너뜁니다.")
                    self._set_status(Status("롤체 매칭 사라짐", "수락 버튼이 사라졌습니다.",
                                            LEVEL_WARN))
                return
            if not hit and not covered:
                self._reset_session()
                self._log("롤체 수락 버튼이 사라져 건너뜁니다.")
                self._set_status(Status("롤체 매칭 사라짐", "수락 버튼이 사라졌습니다.", LEVEL_WARN))
                return
            if covered:
                self._log("내 앱 창이 수락 버튼 자리를 덮고 있어 잠깐 숨기고 누릅니다.")
            self._click(x, y, "지정 위치")
            return

        if covered:
            self._set_status(Status("롤체 화면 가려짐",
                                    "이 앱 창이 수락 버튼 자리를 덮고 있습니다. 창을 옆으로 옮겨 주세요.",
                                    LEVEL_WARN))
            return

        if hit:
            self._begin_session(now, "지정 위치")
            if self.accept_delay <= 0:
                self._click(x, y, "지정 위치")
            return

        # 평소(빈 화면) 색을 천천히 기억해 두면 밝기 변화도 잡을 수 있다
        if self._baseline is None:
            self._baseline = rgb
        else:
            self._baseline = tuple(
                int(round(self._baseline[index] * 0.85 + rgb[index] * 0.15)) for index in range(3))
        self._set_status(Status("롤체 대기 중", "지정한 위치의 수락 버튼을 기다립니다.", LEVEL_OK))

    def _tick_auto(self, window, now):
        if self._armed:
            remaining = self._deadline - now
            if remaining > 0:
                self._set_status(Status("롤체 매칭 잡힘!",
                                        "{} 후 자동 수락".format(remaining_text(remaining)),
                                        LEVEL_FOUND))
                return
            # 누를 시점: 마지막으로 잡힌 좌표(last_found)를 보존해 두고 최신 스캔 시도
            last_found = self._candidate
            found = self._auto_candidate(window, now, force=True)
            target = found or last_found
            if not target:
                self._reset_session()
                self._log("롤체 수락 버튼이 사라져 건너뜁니다.")
                self._set_status(Status("롤체 매칭 사라짐", "수락 버튼이 사라졌습니다.", LEVEL_WARN))
                return
            self._click(target["x"], target["y"], "자동 감지")
            return

        found = self._auto_candidate(window, now)
        if not found:
            # 1틱만 보였다가 사라진 오탐지 — 로그·세션 없이 조용히 넘어간다
            self._auto_streak = 0
            self._auto_streak_scan = 0
            self._set_status(Status("롤체 대기 중", "수락 버튼을 자동으로 찾는 중입니다.", LEVEL_OK))
            return

        # v3.2: 서로 다른 캡처에서 2회 연속 잡혀야 매칭으로 인정한다.
        #       (같은 캡처 결과를 두 번 센 것이면 횟수로 치지 않는다)
        if self._auto_streak <= 0:
            self._auto_streak = 1
            self._auto_streak_scan = self._auto_scan_id
            self._set_status(Status("롤체 수락 확인 중",
                                    "수락 버튼을 확인하고 있습니다. (1/{})".format(
                                        TFT_AUTO_CONFIRM_TICKS),
                                    LEVEL_OK))
            return
        if self._auto_scan_id == self._auto_streak_scan:
            return
        self._auto_streak += 1
        self._auto_streak_scan = self._auto_scan_id
        if self._auto_streak < TFT_AUTO_CONFIRM_TICKS:
            self._set_status(Status("롤체 수락 확인 중",
                                    "수락 버튼을 확인하고 있습니다. ({}/{})".format(
                                        self._auto_streak, TFT_AUTO_CONFIRM_TICKS),
                                    LEVEL_OK))
            return

        self._auto_streak = 0
        self._auto_streak_scan = 0
        self._begin_session(now, "자동 감지")
        if self.accept_delay <= 0:
            self._click(found["x"], found["y"], "자동 감지")
        return

    # -- 무한 루프 ----------------------------------------------------------
    def wait_seconds(self):
        if self.in_game:
            return TFT_INGAME_POLL_INTERVAL
        if self._calibration_deadline is not None:
            return 0.1
        if not self.enabled:
            return TFT_IDLE_POLL_INTERVAL
        if self._armed and self._deadline is not None:
            return max(0.02, min(TFT_POLL_INTERVAL, self._deadline - self._clock()))
        return TFT_POLL_INTERVAL

    def run_forever(self, stop_event=None):
        stop = stop_event or self._stop
        while not stop.is_set():
            try:
                self.tick()
            except Exception as exc:
                self._log("롤체 감시 오류: {}".format(exc))
            self._wake.wait(self.wait_seconds())
            self._wake.clear()


# ---------------------------------------------------------------------------
# 진단 (diagnose.bat 이 부른다) : python engine.py --diagnose
# ---------------------------------------------------------------------------
DIAGNOSE_FILENAME = "diagnose_report.txt"


def _related_process_rows():
    """실행 중인 롤/롤체 관련 프로세스 (League*, TFT*, Riot*)."""
    if os.name != "nt":
        return []
    command = (
        "[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
        "Get-Process | Where-Object { $_.ProcessName -like 'League*' "
        "-or $_.ProcessName -like 'TFT*' -or $_.ProcessName -like 'Riot*' "
        "-or $_.ProcessName -like '*Tactics*' -or $_.ProcessName -like '*LoL*' } "
        "| Select-Object ProcessName,Id,MainWindowTitle "
        "| Format-Table -AutoSize | Out-String -Width 200"
    )
    text = run_hidden(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                       "-Command", command], timeout=20)
    return [line.rstrip() for line in text.splitlines() if line.strip()]


def _visible_window_rows(limit=60):
    """열려 있는 창 제목 목록 (제목이 있는 창만)."""
    backend = create_tft_backend()
    try:
        windows = backend.list_windows()
    except Exception:
        windows = []
    rows = [window for window in windows if (window.get("title") or "").strip()]
    rows.sort(key=lambda window: (window.get("title") or "").lower())
    return rows[:limit]


def _game_window_rows():
    """인게임 창 후보(RiotWindowClass / 'League of Legends (TM) Client') 목록.

    숨김·소형 창이 로비에서 인게임으로 오판되던 문제(v3.1)를 확인할 수 있게
    보임·최소화·크기와 v3.2 판정 결과를 함께 보여 준다.
    """
    rows = []
    for window in _enumerate_top_level_windows():
        if not (window_class_is_game(window.get("class_name"))
                or window_title_is_game(window.get("title"))):
            continue
        width, height = rect_size(window.get("rect") or (0, 0, 0, 0))
        counted = is_live_game_window(window.get("title"), window.get("class_name"),
                                      window.get("rect"), bool(window.get("visible")),
                                      bool(window.get("minimized")))
        rows.append(
            "  제목: {!r} / 클래스: {!r} / {}x{} / 보임: {} / 최소화: {} / 인게임 판정: {}".format(
                window.get("title"), window.get("class_name"), width, height,
                bool(window.get("visible")), bool(window.get("minimized")),
                "예" if counted else "아니오"))
    return rows


def build_diagnose_report():
    """진단 결과를 사람이 읽는 글로 만든다 (한글 그대로, 파일 저장용)."""
    lines = []
    lines.append("롤 · 롤토체스 자동 수락 v3.2 진단 결과")
    lines.append("=" * 60)
    lines.append("시각: {}".format(time.strftime("%Y-%m-%d %H:%M:%S")))
    lines.append("운영체제: {} ({})".format(sys.platform, os.name))
    lines.append("파이썬: {}".format(sys.version.replace("\n", " ")))
    lines.append("")

    lines.append("[1] 롤/롤체 관련 프로세스 (League*, TFT*, Riot*)")
    rows = _related_process_rows()
    if os.name != "nt":
        lines.append("  (Windows 가 아니라 확인할 수 없습니다)")
    elif not rows:
        lines.append("  (찾지 못했습니다. 롤/롤체가 실행 중인지 확인해 주세요)")
    else:
        lines.extend("  " + row for row in rows)
    lines.append("")

    lines.append("[2] 열려 있는 창 제목 목록 (보이는 창만)")
    windows = _visible_window_rows()
    if not windows:
        lines.append("  (제목이 있는 창을 찾지 못했습니다)")
    else:
        for window in windows:
            lines.append("  제목: {!r} / 클래스: {!r} / 위치: {} / 최소화: {}".format(
                window.get("title"), window.get("class_name"),
                window.get("rect"), bool(window.get("minimized"))))
    lines.append("")

    lines.append("[3] 롤체(TFT) 단독 클라이언트 감지")
    chosen = pick_tft_window(windows)
    if chosen:
        width, height = rect_size(chosen["rect"])
        lines.append("  감지됨: {!r} ({}x{}, 클래스 {!r})".format(
            chosen.get("title"), width, height, chosen.get("class_name")))
    else:
        lines.append("  감지되지 않음 — 롤체 클라이언트를 실행하고 매칭 화면에서 다시 확인해 주세요.")
    lines.append("")

    lines.append("[4] LCU lockfile 후보")
    found_lockfile = None
    for path in lockfile_candidates():
        info = parse_lockfile(path)
        if info:
            found_lockfile = info
            lines.append("  사용: {} (포트 {})".format(path, info["port"]))
            break
    if not found_lockfile:
        lines.append("  lockfile 을 찾지 못했습니다. (롤 클라이언트가 꺼져 있을 수 있습니다)")
    lines.append("")

    lines.append("[5] settings.json")
    settings_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "settings.json")
    settings = load_settings(settings_path)
    if not settings:
        lines.append("  아직 없습니다. (앱을 한 번 실행하면 만들어집니다)")
    else:
        lines.append("  {}".format(settings))
        tft = normalize_tft_settings(settings.get("tft"))
        lines.append("  롤체 설정: 켜짐={} / 자동감지={} / 위치={} / 지연={}초".format(
            tft["enabled"], tft["auto_detect"],
            "지정됨" if tft["rx"] is not None else "미지정", tft["delay"]))
    lines.append("")
    lines.append("[6] 인게임(게임 진행) 감지 — 게임 중에는 마우스를 건드리지 않음")
    lines.append("  판정 기준: 보이는(IsWindowVisible) + 최소화 아님 + 200x200 이상 게임 창")
    lines.append("             / League of Legends.exe 실행 중 / LCU phase 6종 중 하나")
    detector = create_in_game_detector()
    try:
        in_game, reason = detector.check()
    except Exception as error:
        in_game, reason = False, None
        lines.append("  (확인 중 오류: {})".format(error))
    if os.name != "nt":
        lines.append("  (Windows 가 아니라 확인할 수 없습니다)")
    else:
        game_rows = _game_window_rows()
        if game_rows:
            lines.append("  게임 창 후보:")
            lines.extend(game_rows)
        else:
            lines.append("  게임 창 후보 없음 (숨김·소형 창은 인게임으로 보지 않습니다)")
        if in_game:
            lines.append("  지금 인게임으로 판정됩니다. 이유: {}".format(reason))
            lines.append("  → 롤체 감시는 마우스를 건드리지 않고 대기합니다.")
        else:
            lines.append("  인게임 아님 (게임 창·프로세스·LCU 상태 모두 정상)")
    lines.append("")
    lines.append("※ 이 파일은 이 컴퓨터에만 저장됩니다. 필요한 부분만 복사해 보내 주세요.")
    return "\n".join(lines)


def console_encoding():
    """Windows 콘솔의 현재 코드 페이지 이름. (한글 제목이 깨지지 않게)"""
    if os.name != "nt":
        return None
    try:
        import ctypes
        code_page = int(ctypes.windll.kernel32.GetConsoleOutputCP())
        if code_page:
            return "cp{}".format(code_page)
    except Exception:
        pass
    return None


def diagnose_main():
    """진단 결과를 콘솔에 그대로 출력하고 diagnose_report.txt 로도 저장한다."""
    encoding = console_encoding()
    if encoding:
        try:
            sys.stdout.reconfigure(encoding=encoding, errors="replace")
        except Exception:
            pass

    report = build_diagnose_report()
    target = os.path.join(os.path.dirname(os.path.abspath(__file__)), DIAGNOSE_FILENAME)
    saved = ""
    try:
        with open(target, "w", encoding="utf-8-sig") as handle:
            handle.write(report)
        saved = target
    except OSError:
        saved = ""

    print(report)
    print("")
    if saved:
        print("전체 결과를 {} 파일에도 저장했습니다.".format(DIAGNOSE_FILENAME))
    else:
        print("{} 파일을 쓰지 못했습니다.".format(DIAGNOSE_FILENAME))
    return 0


if __name__ == "__main__":
    if "--diagnose" in sys.argv:
        sys.exit(diagnose_main())
    print("engine.py 는 앱(app.pyw)이 사용합니다. 진단은 diagnose.bat 또는 "
          "python engine.py --diagnose 로 실행하세요.")
