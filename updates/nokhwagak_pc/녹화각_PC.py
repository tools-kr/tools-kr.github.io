# -*- coding: utf-8 -*-
"""
녹화각_PC  —  무설치 초경량 PC 사각 영역 녹화기
================================================
바탕화면 위에 투명 사각 프레임을 띄우고, 프레임 안쪽만 정확히 잘라 MP4(H.264 / yuv420p)로
저장한다. 프레임 테두리·컨트롤 바·판서 툴바는 녹화 영역 바깥에 있어 영상에 찍히지 않는다.

주요 기능
  · Always-on-Top 투명 프레임 + 안쪽 클릭스루(프레임 안은 그대로 클릭·조작 가능)
  · 프리셋 16:9(1920x1080 / 1280x720), 9:16(1080x1920, 화면에 맞춰 자동 축소), 1:1(1080x1080), 자유 조절
  · 컴팩트 다크 컨트롤 바 : 녹화/정지/일시정지, 타이머, 상태, 오디오 선택, 커서 토글, 저장 폴더
  · 단축키 : F9 시작/정지, F10 일시정지/재개, Ctrl+D 그리기, Ctrl+Z 실행취소, ESC 그리기 종료
  · 판서(화면 그리기) : 형광펜 / 펜 / 체크 / 화살표 / 사각 / 원 / 지우개 / 전체 지우기 / 실행취소
    그린 내용은 화면에 남아 녹화 영상에도 그대로 찍힌다.

v1.2.0 추가
  · 실행 직후 백그라운드 자동 업데이트(version.json → SHA-256 + ast.parse 검증 → .bak 백업 →
    교체 → 무콘솔 자동 재시작). 오프라인이면 현재 버전 그대로 정상 실행.
  · 전용 아이콘(창·작업표시줄·바로가기) + AppUserModelID, 폴더 내 .lnk 자동 생성
  · 검은 CMD 창 없는 실행(pythonw + .vbs 무콘솔 런처)
  · 컨트롤 바 오른쪽 끝 [✕ 종료] — 녹화 중이면 안전하게 정지·저장한 뒤 완전 종료

실행
    python 녹화각_PC.py
    (일반 실행은 녹화각_PC_실행.vbs — 콘솔 창이 뜨지 않는다)

의존성
    PySide6, mss, imageio-ffmpeg(ffmpeg 바이너리 동봉), Pillow  (requirements.txt)

플랫폼
    Windows 10/11 : 전체 기능(클릭스루, 글로벌 핫키, dshow 오디오, DPI 대응)
    Linux/macOS   : UI·녹화·판서 동작, Windows 전용 API는 자동으로 건너뛴다(자세한 내용 README 참고)
"""

from __future__ import annotations

import ctypes
import math
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from typing import Callable, List, Optional, Tuple


# ──────────────────────────────────────────────────────────────────────────────
# 최초 의존성 설치 부트스트랩
#   PySide6 를 불러오기 전에 처리해야 하므로 import 블록보다 위에 둔다.
#   `녹화각_PC_실행.vbs` 가 의존성 미설치를 감지하면 이 경로(--setup)를 콘솔 1회로 실행한다.
# ──────────────────────────────────────────────────────────────────────────────
def run_setup() -> int:
    """`.venv` 생성 + requirements 설치. 콘솔에 진행 상황을 보여주는 유일한 경로."""
    base = os.path.dirname(os.path.abspath(__file__))
    venv_dir = os.path.join(base, ".venv")
    venv_py = os.path.join(venv_dir, "Scripts", "python.exe")
    print("=" * 54)
    print("  녹화각_PC 최초 준비 - 필요한 라이브러리를 설치합니다")
    print("=" * 54)
    try:
        if not os.path.exists(venv_py):
            print("[1/2] 전용 환경(.venv)을 만듭니다. 1~2분 걸립니다...")
            subprocess.check_call([sys.executable, "-m", "venv", venv_dir])
        print("[2/2] 라이브러리를 설치합니다. PySide6 포함 약 200MB...")
        subprocess.check_call([venv_py, "-m", "pip", "install", "--upgrade", "pip"],
                              stdout=subprocess.DEVNULL)
        subprocess.check_call([venv_py, "-m", "pip", "install", "-r",
                               os.path.join(base, "requirements.txt")])
    except Exception as exc:                     # pragma: no cover - 설치 환경 의존
        print("[오류] 설치에 실패했습니다: %s" % exc)
        print("       인터넷 연결을 확인한 뒤 다시 실행해 주세요.")
        return 1
    print()
    print("준비가 끝났습니다. 이 창은 곧 닫힙니다.")
    return 0


if "--setup" in sys.argv[1:]:
    sys.exit(run_setup())

from PySide6.QtCore import QObject, QPoint, QPointF, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (QColor, QCursor, QGuiApplication, QIcon, QKeySequence, QPainter,
                           QPen, QPolygonF, QShortcut)
from PySide6.QtWidgets import (QApplication, QComboBox, QFrame, QHBoxLayout, QLabel, QPushButton,
                               QToolButton, QVBoxLayout, QWidget)

try:                                    # 업데이트 엔진(없어도 앱은 그대로 실행된다)
    import updater as _updater
    import shortcut as _shortcut
    _UPDATE_ERROR = ""
    _SHORTCUT_ERROR = ""
except Exception as _e:                 # pragma: no cover - 패키지가 온전하면 발생하지 않는다
    _updater = None
    _shortcut = None
    _UPDATE_ERROR = f"업데이트 모듈을 불러오지 못했습니다: {_e}"
    _SHORTCUT_ERROR = _UPDATE_ERROR

APP_NAME = "녹화각_PC"
APP_VERSION = "1.2.0"
UPDATE_VERSION_URL = "https://tools-kr.github.io/updates/nokhwagak_pc/version.json"
APP_USER_MODEL_ID = "pickle.nokhwagak_pc.app"
IS_WIN = sys.platform == "win32"
IS_FROZEN = bool(getattr(sys, "frozen", False))
UPDATE_CHECK_DELAY_MS = 700             # 창이 뜬 뒤 백그라운드 확인까지의 지연
UPDATE_STATUS_IDLE = ""                 # 버전 옆 상태 문구 초기값

# ──────────────────────────────────────────────────────────────────────────────
# 0. 색 / 공통 상수
# ──────────────────────────────────────────────────────────────────────────────
C_IDLE = "#22d3ee"      # 대기 : 시안
C_REC = "#f43f5e"       # 녹화 : 레드
C_PAUSE = "#fbbf24"     # 일시정지 : 앰버
BORDER = 5              # 프레임 테두리 두께(px). 이 두께는 캡처 영역 밖이다.
HANDLE = 14             # 모서리/변 리사이즈 핸들 크기(px)

PEN_COLORS = [("#ef4444", "빨강"), ("#facc15", "노랑"), ("#3b82f6", "파랑"), ("#22c55e", "초록")]
HILITE_COLORS = [("#fde047", "노랑"), ("#a3e635", "연두")]
WIDTHS = [(3, "얇게"), (6, "보통"), (11, "굵게")]

TOOLS = [
    ("highlighter", "형광펜", "🖍"),
    ("pen",         "펜",     "✏"),
    ("check",       "체크",    "✔"),
    ("arrow",       "화살표",  "➜"),
    ("rect",        "사각",    "▭"),
    ("ellipse",     "원",     "◯"),
    ("eraser",      "지우개",  "⌫"),
]


# ──────────────────────────────────────────────────────────────────────────────
# 1. 플랫폼 유틸 (Windows API는 win32에서만 호출)
# ──────────────────────────────────────────────────────────────────────────────
def enable_dpi_awareness() -> None:
    """Windows DPI 스케일링 대응. QApplication 생성 전에 호출해야 좌표가 physical 픽셀과 맞는다."""
    if not IS_WIN:
        return
    try:
        # Windows 10 1703+ : Per-Monitor V2
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        return
    except Exception:
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)   # PROCESS_PER_MONITOR_DPI_AWARE
        return
    except Exception:
        pass
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


# ── Win32 확장 스타일(EXSTYLE) 상수 ──────────────────────────────────────────
GWL_EXSTYLE = -20
WS_EX_TRANSPARENT = 0x00000020      # 마우스 입력을 뒤 창으로 통과시킨다
WS_EX_LAYERED = 0x00080000          # 창 단위 알파 합성(WA_TranslucentBackground 에 필요)
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020


def _win32_sig(fn, restype, argtypes) -> None:
    """ctypes 함수 서명 지정. 테스트용 대체 객체(bound method)에는 서명이 없으므로 조용히 건너뛴다."""
    try:
        fn.restype = restype
        fn.argtypes = argtypes
    except (AttributeError, TypeError):
        pass


def _win32_long_fns(user32):
    """GWL_EXSTYLE 읽기/쓰기 함수를 고른다.

    64-bit Python 에서 hwnd/LONG_PTR 이 32-bit 로 잘리지 않도록 `GetWindowLongPtrW` /
    `SetWindowLongPtrW` 를 우선 쓰고, 32-bit Windows 처럼 export 가 없는 경우에만
    `GetWindowLongW` / `SetWindowLongW` 로 넘어간다. 두 경우 모두 argtypes/restype 를
    명시해 64-bit 핸들이 잘리지 않게 한다.
    """
    try:
        get_fn, set_fn = user32.GetWindowLongPtrW, user32.SetWindowLongPtrW
        long_t = ctypes.c_ssize_t                     # LONG_PTR
        _win32_sig(get_fn, long_t, [ctypes.c_void_p, ctypes.c_int])
        _win32_sig(set_fn, long_t, [ctypes.c_void_p, ctypes.c_int, long_t])
        return get_fn, set_fn
    except AttributeError:
        pass
    get_fn, set_fn = user32.GetWindowLongW, user32.SetWindowLongW
    _win32_sig(get_fn, ctypes.c_long, [ctypes.c_void_p, ctypes.c_int])
    _win32_sig(set_fn, ctypes.c_long, [ctypes.c_void_p, ctypes.c_int, ctypes.c_long])
    return get_fn, set_fn


def win32_set_click_through(hwnd: int, on: bool, user32=None) -> bool:
    """Windows EXSTYLE 의 WS_EX_TRANSPARENT 를 직접 켜고 끈다(성공 시 True).

    Qt 플래그(WindowTransparentForInput)만 쓰면 창을 다시 표시하는 타이밍에 따라
    스타일이 되돌아가거나 판서 모드에서 클릭이 뒤 창으로 새는 경우가 있다. 그래서
    창 핸들에 확장 스타일을 직접 써서 확정하고, SetWindowPos 로 즉시 반영시킨다.
    WS_EX_LAYERED 는 투명(알파) 창에 필요하므로 끄지 않고 항상 켜 둔다.
    """
    if user32 is None:
        if not IS_WIN:
            return False
        try:
            user32 = ctypes.windll.user32
        except Exception:
            return False
    hwnd = int(hwnd or 0)
    if not hwnd:
        return False
    try:
        get_fn, set_fn = _win32_long_fns(user32)
        ex = int(get_fn(ctypes.c_void_p(hwnd), GWL_EXSTYLE)) & 0xFFFFFFFF
        new_ex = ex | WS_EX_LAYERED
        new_ex = (new_ex | WS_EX_TRANSPARENT) if on else (new_ex & ~WS_EX_TRANSPARENT)
        if new_ex != ex:
            set_fn(ctypes.c_void_p(hwnd), GWL_EXSTYLE, new_ex)
        _win32_sig(user32.SetWindowPos, ctypes.c_int,
                   [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
                    ctypes.c_int, ctypes.c_int, ctypes.c_uint])
        # 위치·크기·z-order 는 그대로 두고 스타일만 반영
        user32.SetWindowPos(ctypes.c_void_p(hwnd), ctypes.c_void_p(0), 0, 0, 0, 0,
                            SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE
                            | SWP_FRAMECHANGED)
        return True
    except Exception:
        return False


def set_click_through(widget: QWidget, on: bool) -> None:
    """마우스 입력을 통과시킨다(프레임 안쪽을 클릭해 바탕화면을 조작할 수 있게).

    Qt 의 WindowTransparentForInput 플래그가 Windows 에서 WS_EX_TRANSPARENT 를 세팅하고,
    리눅스 X11 에서는 XShape 입력 영역을 비운다. 플래그 변경은 창을 다시 만들어야 하므로
    winId 재생성을 피하려고 setWindowFlag + show() 로 처리한다. Windows 에서는 그 위에
    win32_set_click_through() 로 EXSTYLE 을 직접 확정한다(플래그 반영이 미덥지 않을 때 대비).
    창이 재생성되면 위치가 초기화될 수 있어 이전 geometry 를 복원한다.
    """
    was_visible = widget.isVisible()
    geom = widget.geometry()
    widget.setWindowFlag(Qt.WindowTransparentForInput, on)
    if was_visible:
        widget.show()          # 플래그 반영을 위해 재표시(위치는 유지된다)
        if widget.isWindow() and geom.isValid():
            widget.setGeometry(geom)
    if IS_WIN:
        try:
            win32_set_click_through(int(widget.winId()), on)
        except Exception:
            pass


def cursor_position() -> QPoint:
    """현재 마우스 커서의 화면 좌표(physical)."""
    if IS_WIN:
        try:
            from ctypes import wintypes
            p = wintypes.POINT()
            if ctypes.windll.user32.GetCursorPos(ctypes.byref(p)):
                return QPoint(p.x, p.y)
        except Exception:
            pass
    try:
        return QCursor.pos()
    except Exception:
        return QPoint(0, 0)


def find_ffmpeg() -> Optional[str]:
    """ffmpeg 실행 파일 경로. 1) 동봉(imageio-ffmpeg) 2) PATH 3) exe 옆 폴더."""
    try:
        import imageio_ffmpeg
        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and os.path.exists(exe):
            return exe
    except Exception:
        pass
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    base = os.path.dirname(os.path.abspath(sys.argv[0] if getattr(sys, "frozen", False) else __file__))
    for name in ("ffmpeg.exe", "ffmpeg"):
        p = os.path.join(base, name)
        if os.path.exists(p):
            return p
    return None


def even(n: int) -> int:
    """yuv420p 는 짝수 해상도가 필요하다."""
    n = int(round(n))
    return n - (n % 2)


def output_dir() -> str:
    for cand in (os.path.join(os.path.expanduser("~"), "Videos"), os.path.join(os.path.expanduser("~"), "동영상")):
        if os.path.isdir(cand):
            return os.path.join(cand, APP_NAME)
    return os.path.join(os.path.expanduser("~"), APP_NAME)


def app_dir() -> str:
    """프로그램 폴더(스크립트 위치, exe 로 빌드했으면 exe 위치)."""
    if IS_FROZEN:
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def asset_candidates(name: str):
    """assets/icon.ico 등을 찾을 후보 경로들(패키지 폴더 → exe 임시 폴더)."""
    base = app_dir()
    dirs = [os.path.join(base, "assets"), base]
    mei = getattr(sys, "_MEIPASS", "")
    if mei:
        dirs += [os.path.join(mei, "assets"), mei]
    for d in dirs:
        yield os.path.join(d, name)


def asset_path(name: str) -> str:
    """실제로 존재하는 자산 경로(없으면 기본 위치를 돌려준다)."""
    for path in asset_candidates(name):
        if os.path.exists(path):
            return path
    return os.path.join(app_dir(), "assets", name)


def app_icon() -> QIcon:
    """전용 아이콘(.ico 우선, 없으면 .png). 없으면 빈 아이콘."""
    for name in ("icon.ico", "icon.png"):
        path = asset_path(name)
        if os.path.exists(path):
            try:
                icon = QIcon(path)
                if not icon.isNull():
                    return icon
            except Exception:
                pass
    return QIcon()


def set_app_user_model_id() -> None:
    """작업표시줄이 pythonw/exe 가 아니라 녹화각 전용 아이콘으로 묶이게 한다."""
    if not IS_WIN:
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
    except Exception:
        pass


def update_disabled_by_request() -> bool:
    """자동 업데이트를 끄는 스위치(테스트·오프라인 점검용)."""
    env = os.environ.get("NOKHWAGAK_NO_AUTOUPDATE", "").strip().lower()
    if env not in ("", "0", "false", "no", "off"):
        return True
    return any(a in ("--no-update", "/noupdate", "--offline") for a in sys.argv[1:])


def ensure_shortcut_file() -> Optional[str]:
    """Windows 에서 폴더 내 `녹화각_PC.lnk`(전용 아이콘 + 무콘솔 실행)를 자동 생성/갱신."""
    if not IS_WIN or _shortcut is None:
        return None
    try:
        return _shortcut.ensure_shortcut(app_dir(), icon_path=asset_path("icon.ico"))
    except Exception:
        return None


# ──────────────────────────────────────────────────────────────────────────────
# 2. 오디오 장치 (Windows dshow)
# ──────────────────────────────────────────────────────────────────────────────
SYS_AUDIO_HINTS = ("virtual-audio-capturer", "stereo mix", "스테레오 믹스", "cable output",
                   "what u hear", "loopback", "믹서", "mix")


@dataclass
class AudioDevices:
    mics: List[str] = field(default_factory=list)
    systems: List[str] = field(default_factory=list)
    error: str = ""

    @classmethod
    def detect(cls, ffmpeg: Optional[str]) -> "AudioDevices":
        d = cls()
        if not IS_WIN:
            d.error = "Windows 전용 기능입니다 (dshow 오디오 장치 감지)"
            return d
        if not ffmpeg:
            d.error = "ffmpeg 를 찾을 수 없습니다"
            return d
        try:
            cp = subprocess.run([ffmpeg, "-hide_banner", "-list_devices", "true", "-f", "dshow", "-i", "dummy"],
                                capture_output=True, text=True, timeout=8,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            text = (cp.stderr or "") + (cp.stdout or "")
        except Exception as e:  # pragma: no cover - Windows only
            d.error = f"장치 목록 실패: {e}"
            return d
        for line in text.splitlines():
            m = re.search(r'"([^"]+)"\s*\((audio|video)\)', line)
            if not m:
                continue
            name, kind = m.group(1), m.group(2)
            if kind != "audio":
                continue
            low = name.lower()
            if any(h in low for h in SYS_AUDIO_HINTS):
                d.systems.append(name)
            else:
                d.mics.append(name)
        return d


# ──────────────────────────────────────────────────────────────────────────────
# 3. 화면 캡처 백엔드
# ──────────────────────────────────────────────────────────────────────────────
class MssBackend:
    """실사용 기본 백엔드. mss 로 화면 영역을 BGRA 바이트로 가져온다."""

    name = "mss"

    def __init__(self) -> None:
        import mss  # 지연 임포트(미설치 시 백엔드 교체 가능)
        self._sct = mss.mss()

    def grab(self, rect: QRect) -> bytes:
        shot = self._sct.grab({"left": rect.x(), "top": rect.y(),
                               "width": rect.width(), "height": rect.height()})
        return shot.bgra  # type: ignore[attr-defined]


class CursorPainter:
    """커서 표시 옵션 : 화면 캡처에는 커서가 없으므로 프레임에 화살표를 직접 그려 넣는다.

    (사용자가 쓰는 실제 커서 모양이 아니라 표준 화살표 근사치다 — README 참고)
    """

    def __init__(self) -> None:
        from PIL import Image, ImageDraw
        self._Image, self._ImageDraw = Image, ImageDraw

    def draw(self, bgra: bytes, w: int, h: int, rect: QRect) -> bytes:
        cp = cursor_position()
        x, y = cp.x() - rect.x(), cp.y() - rect.y()
        if not (0 <= x < w and 0 <= y < h):
            return bgra
        img = self._Image.frombytes("RGBA", (w, h), bgra)
        d = self._ImageDraw.Draw(img, "RGBA")
        s = 20
        pts = [(x, y), (x, y + s), (x + 5, y + s - 6), (x + 9, y + s - 1),
               (x + 12, y + s - 3), (x + 8, y + s - 8), (x + 14, y + s - 8)]
        d.polygon(pts, fill=(255, 255, 255, 255), outline=(20, 20, 20, 255))
        return img.tobytes("raw", "RGBA")


# ──────────────────────────────────────────────────────────────────────────────
# 4. 녹화 엔진 (ffmpeg 파이프)
# ──────────────────────────────────────────────────────────────────────────────
class Recorder(QObject):
    """mss/커스텀 백엔드 → ffmpeg stdin(rawvideo bgra) → H.264 MP4.

    pause 동안에는 프레임을 쓰지 않으므로 영상 길이 = 실제 녹화된 길이.
    """

    tick = Signal(float)          # 녹화 경과(초)
    error = Signal(str)
    finished = Signal(str)        # 저장된 파일 경로("" 이면 실패)

    def __init__(self, ffmpeg: str, backend, out_dir: str, fps: int = 30, parent=None) -> None:
        super().__init__(parent)
        self.ffmpeg = ffmpeg
        self.backend = backend
        self.out_dir = out_dir
        self.fps = fps
        self.audio_mode = "none"          # none | mic | system | both
        self.mic_name = ""
        self.system_name = ""
        self.draw_cursor = True
        self._cursor = CursorPainter()
        self._proc: Optional[subprocess.Popen] = None
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self._paused = threading.Event()
        self._lock = threading.Lock()
        self._path = ""
        self._stderr: List[str] = []
        self._t0 = 0.0
        self._accum = 0.0
        self._w = 0
        self._h = 0
        self.recording = False
        self.paused = False

    # ── 명령 구성 ────────────────────────────────────────────────────────
    def build_cmd(self, w: int, h: int, audio: Optional[Tuple[List[str], List[str]]] = None) -> List[str]:
        cmd = [self.ffmpeg, "-hide_banner", "-loglevel", "warning", "-nostdin", "-y",
               "-f", "rawvideo", "-pix_fmt", "bgra", "-s", f"{w}x{h}", "-r", str(self.fps),
               "-thread_queue_size", "1024", "-i", "pipe:0"]
        maps = ["-map", "0:v:0"]
        if audio:
            inputs, filters = audio
            idx = 1
            for dev in inputs:
                cmd += ["-f", "dshow", "-thread_queue_size", "512", "-i", f"audio={dev}"]
                idx += 1
            if len(inputs) == 1:
                maps += ["-map", "1:a:0"]
                cmd += ["-c:a", "aac", "-b:a", "192k"]
            else:
                cmd += ["-filter_complex", f"[1:a][2:a]amix=inputs=2:duration=longest:dropout_transition=0[aout]",
                        "-map", "[aout]", "-c:a", "aac", "-b:a", "192k"]
        else:
            cmd += ["-an"]
        cmd += maps
        cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                "-pix_fmt", "yuv420p", "-g", str(self.fps * 2),
                "-movflags", "+faststart", self._path]
        return cmd

    def _audio_spec(self) -> Optional[Tuple[List[str], List[str]]]:
        if self.audio_mode == "mic" and self.mic_name:
            return ([self.mic_name], [])
        if self.audio_mode == "system" and self.system_name:
            return ([self.system_name], [])
        if self.audio_mode == "both" and self.mic_name and self.system_name:
            return ([self.system_name, self.mic_name], [])
        if self.audio_mode == "both" and self.mic_name:
            return ([self.mic_name], [])
        if self.audio_mode == "both" and self.system_name:
            return ([self.system_name], [])
        return None

    # ── 시작 / 정지 ──────────────────────────────────────────────────────
    def start(self, rect: QRect) -> bool:
        if self.recording:
            return False
        w, h = even(rect.width()), even(rect.height())
        if w < 16 or h < 16:
            self.error.emit("녹화 영역이 너무 작습니다 (최소 16x16)")
            return False
        os.makedirs(self.out_dir, exist_ok=True)
        self._path = os.path.join(self.out_dir, f"{APP_NAME}_{time.strftime('%Y%m%d_%H%M%S')}.mp4")
        self._w, self._h = w, h
        self._rect = QRect(rect)
        self._stop.clear()
        self._paused.clear()
        self.recording, self.paused = True, False
        self._accum = 0.0
        self._t0 = time.monotonic()
        self._stderr = []
        cmd = self.build_cmd(w, h, self._audio_spec())
        log_dir = self.out_dir
        try:
            self._proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                          stderr=subprocess.PIPE, bufsize=0,
                                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except Exception as e:
            self.recording = False
            self.error.emit(f"ffmpeg 실행 실패: {e}")
            return False

        def _read_err():
            try:
                for line in iter(self._proc.stderr.readline, b""):
                    self._stderr.append(line.decode("utf-8", "ignore").strip())
            except Exception:
                pass

        threading.Thread(target=_read_err, daemon=True).start()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        return True

    def _loop(self) -> None:
        interval = 1.0 / self.fps
        next_t = time.monotonic()
        last_emit = 0.0
        while not self._stop.is_set():
            now = time.monotonic()
            if not self._paused.is_set():
                try:
                    data = self.backend.grab(self._rect)
                    if data is None:
                        raise RuntimeError("빈 프레임")
                    if len(data) != self._w * self._h * 4:
                        raise RuntimeError(f"프레임 크기 불일치 {len(data)} != {self._w*self._h*4}")
                    if self.draw_cursor:
                        try:
                            data = self._cursor.draw(data, self._w, self._h, self._rect)
                        except Exception:
                            pass
                    self._proc.stdin.write(data)  # type: ignore[union-attr]
                    self._accum += interval
                except Exception as e:
                    self.error.emit(f"캡처/인코딩 오류: {e}")
                    break
                if now - last_emit > 0.2:
                    self.tick.emit(self.elapsed())
                    last_emit = now
            next_t += interval
            sleep = next_t - time.monotonic()
            if sleep > 0:
                time.sleep(sleep)
            elif sleep < -0.25:
                next_t = time.monotonic()     # 따라잡지 못하면 기준 재설정
        try:
            self._proc.stdin.close()          # type: ignore[union-attr]
        except Exception:
            pass

    def elapsed(self) -> float:
        extra = 0.0
        if self.recording and not self.paused:
            extra = time.monotonic() - self._t0
        return self._pause_base + extra

    def pause(self) -> None:
        if not self.recording or self.paused:
            return
        self._pause_base = self.elapsed()
        self.paused = True
        self._paused.set()

    def resume(self) -> None:
        if not self.recording or not self.paused:
            return
        self.paused = False
        self._t0 = time.monotonic()
        self._paused.clear()

    _pause_base = 0.0

    def stop(self) -> str:
        if not self.recording:
            return ""
        self.recording = False
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=4)
        try:
            rc = self._proc.wait(timeout=20)  # type: ignore[union-attr]
        except Exception:
            rc = -1
        ok = rc == 0 and os.path.exists(self._path) and os.path.getsize(self._path) > 2048
        if not ok:
            tail = "\n".join([l for l in self._stderr if l][-4:])
            self.error.emit(f"ffmpeg 종료코드 {rc}\n{tail}")
        self.finished.emit(self._path if ok else "")
        return self._path if ok else ""

    def abort(self) -> None:
        """종료 경로 전용 정리 — 스레드를 멈추고 ffmpeg 서브프로세스를 확실히 끝낸다.

        정상 정지(stop)는 파일을 완성하지만, 종료 중에는 어떤 이유로든 ffmpeg 가
        살아 있으면 폴더 잠금·잔여 프로세스가 남으므로 terminate→kill→wait 로 정리한다.
        """
        try:
            self._stop.set()
            self._paused.set()
            self.recording = False
            self.paused = False
        except Exception:
            pass
        thread = self._thread
        if thread is not None and thread.is_alive():
            try:
                thread.join(timeout=3)
            except Exception:
                pass
        proc = self._proc
        if proc is not None:
            try:
                if proc.stdin is not None and not proc.stdin.closed:
                    proc.stdin.close()
            except Exception:
                pass
            try:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=2)
                    except Exception:
                        proc.kill()
                        try:
                            proc.wait(timeout=2)
                        except Exception:
                            pass
            except Exception:
                pass
        self._proc = None
        self._thread = None


# ──────────────────────────────────────────────────────────────────────────────
# 5. 판서(화면 그리기) 캔버스
# ──────────────────────────────────────────────────────────────────────────────
@dataclass
class Stroke:
    tool: str
    color: str
    width: int
    pts: List[QPointF] = field(default_factory=list)
    rect: Optional[QRectF] = None
    alpha: int = 255


class DrawCanvas(QWidget):
    """녹화 영역과 정확히 같은 크기의 투명 오버레이. 여기에 그린 것이 곧 영상에 찍힌다."""

    changed = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setMouseTracking(True)
        self.strokes: List[Stroke] = []
        self.tool = "pen"
        self.pen_color = PEN_COLORS[0][0]
        self.hilite_color = HILITE_COLORS[0][0]
        self.width = 6
        self.undo_stack: List[Stroke] = []
        self._cur: Optional[Stroke] = None
        self._mouse = QPointF(-1000, -1000)
        self.hover = False
        # 판서 모드 여부. 켜져 있으면 paintEvent 가 alpha=1 막을 깔아
        # Windows 가 이 투명 창을 클릭 대상으로 잡게 한다.
        self.draw_mode = False

    def set_draw_mode(self, on: bool) -> None:
        """판서 모드 표시를 켜고 끈다(히트테스트 막 유무만 바뀌고 그린 내용은 그대로)."""
        on = bool(on)
        if self.draw_mode != on:
            self.draw_mode = on
            self.update()

    # ── 좌표/스타일 ─────────────────────────────────────────────────────
    def _stroke_style(self, tool: str) -> Tuple[str, int, int]:
        if tool == "highlighter":
            return self.hilite_color, max(18, self.width * 3), 80
        if tool == "eraser":
            return "#000000", max(18, self.width * 3), 255
        return self.pen_color, self.width, 255

    # ── 마우스 ──────────────────────────────────────────────────────────
    def mousePressEvent(self, e) -> None:
        if e.button() != Qt.LeftButton:
            return
        pos = QPointF(e.position())
        color, width, alpha = self._stroke_style(self.tool)
        if self.tool == "check":
            s = max(30, self.width * 4)
            st = Stroke("check", self.pen_color, s, pts=[pos], alpha=255)
            self._commit(st)
            return
        st = Stroke(self.tool, color, width, pts=[pos])
        st.alpha = alpha
        if self.tool in ("rect", "ellipse", "arrow"):
            st.rect = QRectF(pos, pos)
        self._cur = st
        self.update()

    def mouseMoveEvent(self, e) -> None:
        self._mouse = QPointF(e.position())
        if self._cur is not None:
            pos = QPointF(e.position())
            if self._cur.tool in ("rect", "ellipse"):
                self._cur.rect = QRectF(self._cur.pts[0], pos).normalized()
            elif self._cur.tool == "arrow":
                # 화살표는 시작점 고정 + 끝점만 따라오게(선은 시작→끝으로 그린다)
                self._cur.rect = QRectF(self._cur.pts[0], pos).normalized()
                if len(self._cur.pts) == 1:
                    self._cur.pts.append(pos)
                else:
                    self._cur.pts[-1] = pos
            else:
                self._cur.pts.append(pos)
            self.update()
        elif self.hover:
            self.update()

    def mouseReleaseEvent(self, e) -> None:
        if self._cur is None:
            return
        st, self._cur = self._cur, None
        if st.tool in ("rect", "ellipse", "arrow"):
            if st.rect and (st.rect.width() > 4 or st.rect.height() > 4):
                self._commit(st)
                return
        elif len(st.pts) >= 1:
            self._commit(st)
            return
        self.update()

    def leaveEvent(self, e) -> None:
        self.hover = False
        self.update()

    def enterEvent(self, e) -> None:
        self.hover = True

    def _commit(self, st: Stroke) -> None:
        self.strokes.append(st)
        self.undo_stack.clear()
        self.changed.emit()
        self.update()

    # ── 편집 ────────────────────────────────────────────────────────────
    def undo(self) -> bool:
        if not self.strokes:
            return False
        self.undo_stack.append(self.strokes.pop())
        self.changed.emit()
        self.update()
        return True

    def redo(self) -> bool:
        if not self.undo_stack:
            return False
        self.strokes.append(self.undo_stack.pop())
        self.changed.emit()
        self.update()
        return True

    def clear(self) -> None:
        if not self.strokes:
            return
        self.strokes.clear()
        self.undo_stack.clear()
        self.changed.emit()
        self.update()

    def stroke_count(self) -> int:
        return len(self.strokes)

    def has_content(self) -> bool:
        return bool(self.strokes)

    # ── 그리기 ──────────────────────────────────────────────────────────
    def paintEvent(self, e) -> None:
        p = QPainter(self)
        if self.draw_mode:
            # 판서 모드 : alpha=1 막을 먼저 깔아 둔다.
            # alpha=0 인 픽셀은 Windows(WS_EX_LAYERED)가 클릭을 뒤 창으로 그대로 넘기므로,
            # 배경이 비어 있으면 마우스가 캔버스에 잡히지 않고 뒤 창이 드래그 선택된다.
            # alpha=1 은 육안으로 구분되지 않을 만큼 옅다.
            p.fillRect(self.rect(), QColor(0, 0, 0, 1))
        else:
            # 판서 모드가 아니면 완전 투명 : 뒤 창 클릭(클릭스루)을 유지한다.
            # (지운 자국·이전 프레임이 남지 않게 알파까지 0 으로 덮어쓴다)
            p.setCompositionMode(QPainter.CompositionMode_Source)
            p.fillRect(self.rect(), QColor(0, 0, 0, 0))
            p.setCompositionMode(QPainter.CompositionMode_SourceOver)
        p.setRenderHint(QPainter.Antialiasing, True)
        for st in self.strokes:
            self._paint_stroke(p, st)
        if self._cur is not None:
            self._paint_stroke(p, self._cur)
        if self.draw_mode and any(st.tool == "eraser" for st in self.strokes):
            # 지우개(CompositionMode_Clear)로 알파가 뚫린 자리에 히트테스트 막을 다시 채운다.
            # DestinationOver 라 이미 그린 선 뒤로만 들어가므로 그림은 바뀌지 않는다.
            # (지우개가 없을 때는 첫 채움만으로 충분해 알파를 정확히 1 로 유지한다)
            p.setCompositionMode(QPainter.CompositionMode_DestinationOver)
            p.fillRect(self.rect(), QColor(0, 0, 0, 1))
            p.setCompositionMode(QPainter.CompositionMode_SourceOver)
        p.end()

    def _paint_stroke(self, p: QPainter, st: Stroke) -> None:
        color = QColor(st.color)
        color.setAlpha(st.alpha if st.tool != "eraser" else 255)
        pen = QPen(color, st.width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        if st.tool == "eraser":
            p.setCompositionMode(QPainter.CompositionMode_Clear)
            pen.setColor(QColor(0, 0, 0, 255))
            p.setPen(pen)
            if len(st.pts) == 1:
                p.drawPoint(st.pts[0])
            else:
                p.drawPolyline(QPolygonF(st.pts))
            p.setCompositionMode(QPainter.CompositionMode_SourceOver)
            return
        if st.tool == "highlighter":
            p.setCompositionMode(QPainter.CompositionMode_Multiply)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        if st.tool in ("pen", "highlighter"):
            if len(st.pts) == 1:
                p.drawPoint(st.pts[0])
            else:
                p.drawPolyline(QPolygonF(st.pts))
        elif st.tool == "rect" and st.rect:
            r = st.rect.adjusted(-st.width / 2, -st.width / 2, st.width / 2, st.width / 2)
            p.drawRoundedRect(r, 4, 4)
        elif st.tool == "ellipse" and st.rect:
            p.drawEllipse(st.rect)
        elif st.tool == "arrow" and st.rect:
            a, b = st.pts[0], st.pts[-1]
            self._draw_arrow(p, a, b, st.width)
        elif st.tool == "check":
            self._draw_check(p, st.pts[0], st.width)
        if st.tool == "highlighter":
            p.setCompositionMode(QPainter.CompositionMode_SourceOver)

    @staticmethod
    def _draw_arrow(p: QPainter, a: QPointF, b: QPointF, w: int) -> None:
        p.drawLine(a, b)
        ang = math.atan2(b.y() - a.y(), b.x() - a.x())
        size = max(14, w * 3.2)
        for s in (+1, -1):
            th = ang + s * math.radians(28)
            tip = QPointF(b.x() - size * math.cos(th), b.y() - size * math.sin(th))
            p.drawLine(b, tip)

    @staticmethod
    def _draw_check(p: QPainter, c: QPointF, s: int) -> None:
        """클릭 위치에 V 도장. s 는 도장 크기(px) — 선 굵기는 크기에 비례해 따로 잡는다."""
        k = s / 40.0
        pen = p.pen()
        pen.setWidthF(max(4.0, s * 0.20))
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        pts = [QPointF(c.x() - 16 * k, c.y() + 2 * k),
               QPointF(c.x() - 5 * k, c.y() + 13 * k),
               QPointF(c.x() + 17 * k, c.y() - 14 * k)]
        p.drawPolyline(QPolygonF(pts))


# ──────────────────────────────────────────────────────────────────────────────
# 6. 프레임 오버레이 (테두리 + 리사이즈 핸들 + 크기 배지)
# ──────────────────────────────────────────────────────────────────────────────
class FrameOverlay(QWidget):
    """테두리만 그리는 투명 창. 기본은 클릭스루라 안쪽으로 바탕화면을 조작할 수 있다."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
                         | Qt.WindowTransparentForInput)
        self.setWindowTitle(f"{APP_NAME} 프레임")
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.state = "idle"      # idle | rec | pause
        self.badge = ""
        self.hint = ""
        self.setCursor(Qt.BlankCursor)

    def set_state(self, s: str) -> None:
        if s != self.state:
            self.state = s
            self.update()

    def paintEvent(self, e) -> None:
        w, h = self.width(), self.height()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        color = {"idle": C_IDLE, "rec": C_REC, "pause": C_PAUSE}[self.state]
        qc = QColor(color)
        p.setBrush(Qt.NoBrush)
        # 바깥 1px 어두운 선(밝은 배경에서도 윤곽이 보이게)
        p.setPen(QPen(QColor(8, 12, 20, 200), 1))
        p.drawRect(QRectF(0.5, 0.5, w - 1, h - 1))
        # 컬러 테두리 — BORDER(5px) 밴드 안쪽까지만 그려 캡처 영역을 절대 침범하지 않는다
        p.setPen(QPen(qc, 2))
        p.drawRect(QRectF(2.5, 2.5, w - 5, h - 5))

        # 모서리 L 자 마커 (역시 밴드 안)
        p.setPen(QPen(qc, 2, Qt.SolidLine, Qt.SquareCap))
        L = 15
        m = 2.5
        for cx, cy, dx, dy in ((m, m, 1, 1), (w - m, m, -1, 1), (m, h - m, 1, -1), (w - m, h - m, -1, -1)):
            p.drawLine(QPointF(cx, cy), QPointF(cx + dx * L, cy))
            p.drawLine(QPointF(cx, cy), QPointF(cx, cy + dy * L))

        # 상단 중앙 그립(이동용) 힌트 — 밴드 안의 얇은 선
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(qc.red(), qc.green(), qc.blue(), 220))
        p.drawRoundedRect(QRectF(w / 2 - 30, 1.0, 60, 3), 1.5, 1.5)
        p.end()


class Handle(QWidget):
    """리사이즈/이동용 미세 창. 프레임이 클릭스루여도 이 핸들은 입력을 받는다."""

    def __init__(self, kind: str, on_drag: Callable[[str, QRect, QPoint], None], parent=None) -> None:
        super().__init__(parent, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
                         | Qt.WindowDoesNotAcceptFocus)
        self.kind = kind
        self._on_drag = on_drag
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self._start: Optional[QPoint] = None
        self._start_geom: Optional[QRect] = None
        self.setCursor({"nw": Qt.SizeFDiagCursor, "se": Qt.SizeFDiagCursor,
                        "ne": Qt.SizeBDiagCursor, "sw": Qt.SizeBDiagCursor,
                        "n": Qt.SizeVerCursor, "s": Qt.SizeVerCursor,
                        "w": Qt.SizeHorCursor, "e": Qt.SizeHorCursor,
                        "move": Qt.SizeAllCursor}.get(kind, Qt.ArrowCursor))

    def paintEvent(self, e) -> None:
        if self.kind == "move":
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setBrush(QColor(240, 253, 255, 235))       # 밝은 채움 : 어두운 화면에서도 잘 보이게
        p.setPen(QPen(QColor(C_IDLE), 2))
        r = QRectF(1.5, 1.5, self.width() - 3, self.height() - 3)
        p.drawRoundedRect(r, 2.5, 2.5)
        p.end()

    def mousePressEvent(self, e) -> None:
        self._start = e.globalPosition().toPoint()
        # 드래그 기준이 되는 녹화 영역(현재 값)을 저장해 두고, 매 이동마다 '시작점 대비'로 계산한다.
        self._start_geom = QRect(self._on_drag(self.kind, QRect(), QPoint(0, 0)) or QRect())

    def mouseMoveEvent(self, e) -> None:
        if self._start is None or self._start_geom is None:
            return
        delta = e.globalPosition().toPoint() - self._start
        self._on_drag(self.kind, self._start_geom, delta)

    def mouseReleaseEvent(self, e) -> None:
        self._start = None
        self._start_geom = None


# ──────────────────────────────────────────────────────────────────────────────
# 7. 컨트롤 바
# ──────────────────────────────────────────────────────────────────────────────
SS_BAR = """
#bar { background: rgba(13,17,25,255); border: 1px solid rgba(255,255,255,0.10);
       border-radius: 14px; }
#bar QLabel { color: #cbd5e1; font-size: 12px; }
QLabel#timer { color:#f8fafc; font-size:20px; font-weight:700;
               font-family:'Consolas','D2Coding',monospace; letter-spacing:1px; }
QLabel#state { border-radius:8px; padding:3px 9px; font-weight:700; font-size:11px; }
QLabel#size  { color:#7dd3fc; font-family:'Consolas','D2Coding',monospace; font-size:12px;
               background:rgba(34,211,238,0.10); border:1px solid rgba(34,211,238,0.30);
               border-radius:7px; padding:3px 8px; }
QLabel#recent{ color:#64748b; font-size:11px; }
QPushButton { background:rgba(255,255,255,0.06); color:#e2e8f0; border:1px solid rgba(255,255,255,0.10);
              border-radius:9px; padding:6px 10px; font-size:12px; }
QPushButton:hover { background:rgba(255,255,255,0.13); }
QPushButton:checked { background:rgba(34,211,238,0.22); border-color:rgba(34,211,238,0.75); color:#e0f7ff; }
QPushButton#rec { background:rgba(244,63,94,0.16); border-color:rgba(244,63,94,0.55); color:#ffe4e8;
                  font-weight:700; min-width:96px; }
QPushButton#rec:hover { background:rgba(244,63,94,0.30); }
QPushButton#stop { background:rgba(255,255,255,0.05); min-width:38px; }
QPushButton#quit { background:rgba(244,63,94,0.20); border:1px solid rgba(244,63,94,0.70);
                   color:#ffe4e8; font-weight:700; padding:6px 12px; }
QPushButton#quit:hover { background:rgba(244,63,94,0.42); border-color:#fb7185; }
QPushButton#upd { padding:4px 9px; font-size:11px; color:#bae6fd; }
QLabel#version { color:#94a3b8; font-size:11px; font-family:'Consolas','D2Coding',monospace; }
QLabel#update  { color:#64748b; font-size:11px; }
QPushButton#draw { color:#fde68a; }
QPushButton#draw:checked { background:rgba(250,204,21,0.30); border-color:#facc15; color:#fff7cf; }
QComboBox { background:rgba(255,255,255,0.07); color:#e2e8f0; border:1px solid rgba(255,255,255,0.12);
            border-radius:8px; padding:4px 8px; font-size:12px; min-width:74px; }
QComboBox QAbstractItemView { background:#111827; color:#e5e7eb; selection-background-color:#0e7490; }
"""


class ControlBar(QWidget):
    """프레임 위/아래에 붙는 다크 반투명 컴팩트 바. 녹화 영역 밖이라 영상에 안 찍힌다."""

    def __init__(self, ctrl, parent=None) -> None:
        # Qt.Tool 을 쓰지 않는다 : 작업표시줄에 녹화각 전용 아이콘으로 표시되게 하기 위함.
        super().__init__(parent, Qt.Window | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setWindowTitle(APP_NAME)
        self.ctrl = ctrl
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setStyleSheet(SS_BAR)
        self._drag_from: Optional[QPoint] = None
        self._build()

    def _build(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        bar = QFrame(self)
        bar.setObjectName("bar")
        outer.addWidget(bar)
        v = QVBoxLayout(bar)
        v.setContentsMargins(12, 10, 12, 8)
        v.setSpacing(6)

        # ── 1행 : 녹화 제어 · 타이머 · 상태 · 현재 크기 ─────────────────
        r1 = QHBoxLayout()
        r1.setSpacing(6)
        self.btn_rec = QPushButton("● 녹화")
        self.btn_rec.setObjectName("rec")
        self.btn_rec.setMinimumWidth(86)
        self.btn_rec.clicked.connect(self.ctrl.toggle_record)
        self.btn_pause = QPushButton("❚❚")
        self.btn_pause.setObjectName("stop")
        self.btn_pause.setFixedWidth(38)
        self.btn_pause.setToolTip("일시정지 / 재개 (F10)")
        self.btn_pause.clicked.connect(self.ctrl.toggle_pause)
        self.btn_stop = QPushButton("■")
        self.btn_stop.setObjectName("stop")
        self.btn_stop.setFixedWidth(38)
        self.btn_stop.setToolTip("정지 (F9)")
        self.btn_stop.clicked.connect(self.ctrl.stop_record)
        self.lbl_timer = QLabel("00:00:00")
        self.lbl_timer.setObjectName("timer")
        self.lbl_timer.setAlignment(Qt.AlignCenter)
        self.lbl_timer.setMinimumWidth(108)
        self.lbl_state = QLabel("대기")
        self.lbl_state.setObjectName("state")
        r1.addWidget(self.btn_rec)
        r1.addWidget(self.btn_pause)
        r1.addWidget(self.btn_stop)
        r1.addSpacing(3)
        r1.addWidget(self.lbl_timer)
        r1.addWidget(self.lbl_state)
        r1.addStretch(1)
        self.lbl_size = QLabel("0×0")
        self.lbl_size.setObjectName("size")
        r1.addWidget(self.lbl_size)
        # 상단 바 오른쪽 끝 : 한 번에 안전하게 끝내는 종료 버튼
        self.btn_quit = QPushButton("✕ 종료")
        self.btn_quit.setObjectName("quit")
        self.btn_quit.setMinimumWidth(64)
        self.btn_quit.setMinimumHeight(30)
        self.btn_quit.setToolTip("프로그램 종료 — 녹화 중이면 안전하게 정지·저장한 뒤 종료합니다 (Ctrl+Q)")
        self.btn_quit.setAccessibleName("종료")
        self.btn_quit.clicked.connect(self.ctrl.quit_app)
        r1.addWidget(self.btn_quit)
        v.addLayout(r1)

        # ── 2행 : 크기 프리셋 ─────────────────────────────────────────
        r2 = QHBoxLayout()
        r2.setSpacing(5)
        cap = QLabel("크기")
        cap.setFixedWidth(26)
        r2.addWidget(cap)
        self.preset_buttons = {}
        for key, label in (("1920x1080", "16:9 1080p"), ("1280x720", "16:9 720p"),
                           ("1080x1920", "9:16 세로"), ("1080x1080", "1:1 정사각")):
            b = QPushButton(label)
            b.setCheckable(True)
            b.setToolTip(f"{key.replace('x', ' × ')} 프리셋")
            b.clicked.connect(lambda _=False, k=key: self.ctrl.apply_preset(k))
            r2.addWidget(b)
            self.preset_buttons[key] = b
        self.btn_custom = QPushButton("자유 조절")
        self.btn_custom.setCheckable(True)
        self.btn_custom.setToolTip("모서리·변 핸들을 드래그해 실시간 크기 조절")
        self.btn_custom.clicked.connect(lambda: self.ctrl.set_custom_mode())
        r2.addWidget(self.btn_custom)
        self.preset_buttons["custom"] = self.btn_custom
        r2.addStretch(1)
        v.addLayout(r2)

        # ── 3행 : 오디오 · 커서 · 판서 · 저장 폴더 ─────────────────────
        r3 = QHBoxLayout()
        r3.setSpacing(6)
        cap2 = QLabel("소리")
        cap2.setFixedWidth(26)
        r3.addWidget(cap2)
        self.cmb_audio = QComboBox()
        self.cmb_audio.addItem("무음", "none")
        self.cmb_audio.addItem("마이크", "mic")
        self.cmb_audio.addItem("시스템", "system")
        self.cmb_audio.addItem("둘 다", "both")
        self.cmb_audio.currentIndexChanged.connect(self.ctrl.on_audio_changed)
        r3.addWidget(self.cmb_audio)
        self.btn_cursor = QPushButton("커서 표시")
        self.btn_cursor.setCheckable(True)
        self.btn_cursor.setChecked(True)
        self.btn_cursor.setToolTip("녹화 영상에 마우스 커서 표시")
        self.btn_cursor.clicked.connect(self.ctrl.toggle_cursor)
        r3.addWidget(self.btn_cursor)
        self.btn_draw = QPushButton("🎨 그리기")
        self.btn_draw.setObjectName("draw")
        self.btn_draw.setCheckable(True)
        self.btn_draw.setToolTip("판서 모드 (Ctrl+D) · ESC 로 종료")
        self.btn_draw.clicked.connect(self.ctrl.toggle_draw)
        r3.addWidget(self.btn_draw)
        self.btn_clear = QPushButton("전체 지우기")
        self.btn_clear.clicked.connect(lambda: self.ctrl.clear_drawings())
        r3.addWidget(self.btn_clear)
        r3.addStretch(1)
        self.btn_folder = QPushButton("📂 폴더")
        self.btn_folder.setToolTip("저장 폴더 열기")
        self.btn_folder.clicked.connect(self.ctrl.open_folder)
        r3.addWidget(self.btn_folder)
        v.addLayout(r3)

        # ── 4행 : 상태 메시지 · 버전 · 업데이트 확인 ─────────────────────
        r4 = QHBoxLayout()
        r4.setSpacing(6)
        self.lbl_recent = QLabel("F9 녹화 · F10 일시정지 · Ctrl+D 판서")
        self.lbl_recent.setObjectName("recent")
        self.lbl_recent.setMaximumWidth(470)
        r4.addWidget(self.lbl_recent, 1)
        self.lbl_update = QLabel(UPDATE_STATUS_IDLE)
        self.lbl_update.setObjectName("update")
        r4.addWidget(self.lbl_update)
        self.lbl_version = QLabel(f"v{APP_VERSION}")
        self.lbl_version.setObjectName("version")
        self.lbl_version.setToolTip(f"현재 버전 {APP_VERSION}")
        r4.addWidget(self.lbl_version)
        self.btn_update = QPushButton("⟳ 업데이트 확인")
        self.btn_update.setObjectName("upd")
        self.btn_update.setToolTip("최신 버전을 확인합니다 (실행할 때마다 백그라운드에서 자동 확인)")
        self.btn_update.clicked.connect(lambda: self.ctrl.check_updates(manual=True))
        r4.addWidget(self.btn_update)
        v.addLayout(r4)

    def closeEvent(self, e) -> None:
        """창을 닫으려 하면(Alt+F4 · 작업표시줄 닫기) 앱 전체를 안전하게 종료한다."""
        ctrl = self.ctrl
        if getattr(ctrl, "_shutdown_done", False) or getattr(ctrl, "_quitting", False):
            e.accept()
            return
        e.ignore()
        ctrl.quit_app()

    # 바를 잡고 끌면 프레임이 같이 움직인다
    def mousePressEvent(self, e) -> None:
        if e.button() == Qt.LeftButton:
            self._drag_from = e.globalPosition().toPoint()

    def mouseMoveEvent(self, e) -> None:
        if self._drag_from is not None:
            delta = e.globalPosition().toPoint() - self._drag_from
            self._drag_from = e.globalPosition().toPoint()
            self.ctrl.move_region(delta)

    def mouseReleaseEvent(self, e) -> None:
        self._drag_from = None

    # ── 상태 표시 ───────────────────────────────────────────────────────
    def set_state(self, state: str) -> None:
        txt = {"idle": "대기", "rec": "● 녹화중", "pause": "❚❚ 일시정지"}[state]
        bg = {"idle": "rgba(34,211,238,0.14)", "rec": "rgba(244,63,94,0.22)",
              "pause": "rgba(251,191,36,0.20)"}[state]
        fg = {"idle": "#67e8f9", "rec": "#fda4af", "pause": "#fcd34d"}[state]
        self.lbl_state.setText(txt)
        self.lbl_state.setStyleSheet(f"background:{bg}; color:{fg}; border-radius:8px; padding:3px 9px;")
        rec = state != "idle"
        self.btn_rec.setText("● 녹화중" if rec else "● 녹화")
        self.btn_rec.setEnabled(not rec)
        self.btn_pause.setEnabled(rec)
        self.btn_stop.setEnabled(rec)

    def set_timer(self, sec: float) -> None:
        s = int(sec)
        self.lbl_timer.setText(f"{s//3600:02d}:{(s%3600)//60:02d}:{s%60:02d}")

    def set_size_text(self, text: str) -> None:
        self.lbl_size.setText(text)

    def set_update_text(self, text: str) -> None:
        """버전 옆에 업데이트 상태를 짧게 보여준다."""
        self.lbl_update.setText(text or "")


# ──────────────────────────────────────────────────────────────────────────────
# 8. 판서 툴바
# ──────────────────────────────────────────────────────────────────────────────
SS_TOOL = """
#tbar { background: rgba(12,16,24,238); border:1px solid rgba(255,255,255,0.10); border-radius:12px; }
#tbar QToolButton { color:#e2e8f0; background:rgba(255,255,255,0.05); border:1px solid rgba(255,255,255,0.08);
                    border-radius:9px; padding:5px 8px; font-size:12px; }
#tbar QToolButton:hover { background:rgba(255,255,255,0.14); }
#tbar QToolButton:checked { background:rgba(250,204,21,0.26); border-color:#facc15; color:#fffbeb; }
#tbar QLabel { color:#94a3b8; font-size:11px; }
#tbar QToolButton#sw { padding:0px; border-radius:9px; }
#tbar QToolButton#done { background:rgba(34,197,94,0.18); border-color:rgba(34,197,94,0.5); color:#bbf7d0; }
"""


class DrawToolbar(QWidget):
    def __init__(self, ctrl, parent=None) -> None:
        # Qt.Tool 을 쓰지 않는다(작업표시줄 표시 + 전용 아이콘).
        super().__init__(parent, Qt.Window | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setWindowTitle(f"{APP_NAME} 판서 도구")
        self.ctrl = ctrl
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setStyleSheet(SS_TOOL)
        self._build()

    def _build(self) -> None:
        wrap = QHBoxLayout(self)
        wrap.setContentsMargins(0, 0, 0, 0)
        bar = QFrame(self)
        bar.setObjectName("tbar")
        wrap.addWidget(bar)
        h = QHBoxLayout(bar)
        h.setContentsMargins(9, 7, 9, 7)
        h.setSpacing(5)

        self.tool_buttons = {}
        for key, label, icon in TOOLS:
            b = QToolButton()
            b.setText(f"{icon} {label}")
            b.setCheckable(True)
            b.setToolTip(label)
            b.clicked.connect(lambda _=False, k=key: self.ctrl.set_tool(k))
            h.addWidget(b)
            self.tool_buttons[key] = b
        self.tool_buttons["pen"].setChecked(True)

        sep = QFrame()
        sep.setFrameShape(QFrame.VLine)
        sep.setStyleSheet("color: rgba(255,255,255,0.14);")
        h.addWidget(sep)

        self.swatches = {}
        for color, name in PEN_COLORS:
            b = QToolButton()
            b.setObjectName("sw")
            b.setFixedSize(22, 22)
            b.setToolTip(name)
            b.setStyleSheet(f"background:{color}; border:2px solid rgba(255,255,255,0.25); border-radius:9px;")
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, c=color: self.ctrl.set_pen_color(c))
            h.addWidget(b)
            self.swatches[color] = b
        self.swatches[PEN_COLORS[0][0]].setChecked(True)

        h.addSpacing(4)
        self.width_buttons = {}
        for w, name in WIDTHS:
            b = QToolButton()
            b.setText({3: "S", 6: "M", 11: "L"}[w])
            b.setToolTip(f"두께 {name}")
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, ww=w: self.ctrl.set_width(ww))
            h.addWidget(b)
            self.width_buttons[w] = b
        self.width_buttons[6].setChecked(True)

        sep2 = QFrame()
        sep2.setFrameShape(QFrame.VLine)
        sep2.setStyleSheet("color: rgba(255,255,255,0.14);")
        h.addWidget(sep2)
        self.btn_undo = QToolButton()
        self.btn_undo.setText("↶ 실행취소")
        self.btn_undo.clicked.connect(self.ctrl.undo_draw)
        h.addWidget(self.btn_undo)
        self.btn_done = QToolButton()
        self.btn_done.setObjectName("done")
        self.btn_done.setText("✓ 완료 (ESC)")
        self.btn_done.clicked.connect(self.ctrl.toggle_draw)
        h.addWidget(self.btn_done)

        # 어떤 버튼을 눌러도 툴바가 캔버스에 가리지 않도록, 누르는 순간 툴바를 맨 위로 올린다.
        for b in self.findChildren(QToolButton):
            b.pressed.connect(self._raise_self)

    def _raise_self(self) -> None:
        try:
            self.raise_()
            fn = getattr(self.ctrl, "_raise_toolbar", None)
            if callable(fn):
                fn()
        except Exception:
            pass

    def mousePressEvent(self, e) -> None:
        self._raise_self()
        pass  # 툴바는 이동하지 않는다(프레임에 고정)

    def closeEvent(self, e) -> None:
        """툴바 창을 닫으면 판서 모드만 끝낸다(앱은 계속 실행)."""
        ctrl = self.ctrl
        if getattr(ctrl, "_shutdown_done", False):
            e.accept()
            return
        e.ignore()
        if getattr(ctrl, "draw_mode", False):
            ctrl.exit_draw()


# ──────────────────────────────────────────────────────────────────────────────
# 9. 전체 컨트롤러
# ──────────────────────────────────────────────────────────────────────────────
class AppController(QObject):
    """프레임/컨트롤바/툴바/판서/녹화를 모두 묶는 두뇌."""

    update_checked = Signal(object)      # 백그라운드 업데이트 스레드 → UI 스레드

    def __init__(self, virtual_screen: Optional[QRect] = None, backend=None,
                 out_dir: Optional[str] = None, start_visible: bool = True,
                 icon: Optional[QIcon] = None, auto_update: bool = True,
                 update_url: str = UPDATE_VERSION_URL) -> None:
        super().__init__()
        self.app = QApplication.instance() or QApplication(sys.argv)
        self._screen = virtual_screen or QGuiApplication.primaryScreen().geometry()
        self.out_dir = out_dir or output_dir()
        self.ffmpeg = find_ffmpeg()
        self.preset = "1280x720"
        self.custom = False
        self.region = QRect()          # 캡처 영역(논리 좌표)
        self.draw_mode = False
        self.drawing_kept = False
        self._recent = ""
        # ── 종료/업데이트 상태 ─────────────────────────────────────────
        self.icon = icon if icon is not None else app_icon()
        self._shortcuts: List[QShortcut] = []
        self._hk_ids: dict = {}
        self._hk_window = None
        self._hk_timer = None
        self._update_thread = None
        self._pending_restart = False
        self._update_busy = False
        self._quitting = False
        self._shutdown_done = False
        self._auto_update = bool(auto_update) and not update_disabled_by_request()
        self._update_url = update_url
        self._update_error = _UPDATE_ERROR

        self.frame = FrameOverlay()
        self.bar = ControlBar(self)
        self.toolbar = DrawToolbar(self)
        self.canvas = DrawCanvas()
        self.canvas.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
                                   | Qt.WindowTransparentForInput)
        self.canvas.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.canvas.setAttribute(Qt.WA_TranslucentBackground, True)

        self.handles = {}
        for kind in ("nw", "n", "ne", "e", "se", "s", "sw", "w"):
            self.handles[kind] = Handle(kind, self._on_handle_drag)
        self.move_handle = Handle("move", self._on_handle_drag)
        self.move_handle.setFixedHeight(10)
        self.move_handle.setCursor(Qt.SizeAllCursor)

        # 전용 아이콘을 모든 창(창 · 작업표시줄 · 미리보기)에 입힌다.
        for w in [self.frame, self.bar, self.toolbar, self.canvas, self.move_handle,
                  *self.handles.values()]:
            try:
                if not self.icon.isNull():
                    w.setWindowIcon(self.icon)
            except Exception:
                pass

        self.backend = backend
        if self.backend is None:
            try:
                self.backend = MssBackend()
            except Exception as e:
                print(f"[경고] mss 화면 캡처를 초기화하지 못했습니다: {e}", file=sys.stderr)
                self.backend = None
        self.audio = AudioDevices.detect(self.ffmpeg)
        self.recorder: Optional[Recorder] = None

        # 단축키(앱 포커스 없이도 동작하도록 Windows 는 글로벌 등록)
        self._install_hotkeys()

        self.apply_preset(self.preset)
        if start_visible:
            self.show_all()

        self.update_checked.connect(self._on_update_result)
        if self._auto_update:
            # 실행 직후 백그라운드에서 조용히 확인 — 사용자 클릭 없이 자동 업데이트/재시작
            QTimer.singleShot(UPDATE_CHECK_DELAY_MS, lambda: self.check_updates(manual=False))

    # ── 표시 ────────────────────────────────────────────────────────────
    def show_all(self) -> None:
        self.frame.show()
        self.bar.show()
        self._layout_windows()
        self._show_handles(True)
        self.set_state_text()

    def _layout_windows(self) -> None:
        r = self.region
        # 프레임 = 캡처영역 + 테두리
        self.frame.setGeometry(r.adjusted(-BORDER, -BORDER, BORDER, BORDER))
        self.canvas.setGeometry(r)
        self._position_handles()

        self.bar.adjustSize()
        bar_w = min(self.bar.width(), self._screen.width() - 8)
        bh = self.bar.height()
        gap = 6
        x = max(4, min(r.center().x() - bar_w // 2, self._screen.right() - bar_w - 4))
        y = r.top() - BORDER - bh - gap
        if y < self._screen.top() + 4:          # 위 공간이 없으면 프레임 안쪽 아래로
            y = min(r.bottom() + BORDER + gap, self._screen.bottom() - bh - 4)
        self.bar.setGeometry(x, y, bar_w, bh)

        tw, th = self.toolbar.sizeHint().width(), self.toolbar.sizeHint().height()
        tx = max(4, min(r.center().x() - tw // 2, self._screen.right() - tw - 4))
        ty = r.bottom() + BORDER + 26
        if ty + th > self._screen.bottom() - 4:
            ty = max(self._screen.top() + 4, r.top() - BORDER - th - 34)
        self.toolbar.setGeometry(tx, ty, tw, th)
        if self.draw_mode:                     # 크기가 바뀌어도 툴바가 캔버스 위에 남도록
            self._raise_toolbar()

    def _position_handles(self) -> None:
        """핸들은 프레임 바깥쪽에만 둔다(캡처 영역을 절대 가리지 않도록)."""
        r = self.region
        f = r.adjusted(-BORDER, -BORDER, BORDER, BORDER)
        hs = HANDLE
        spots = {
            "nw": (f.left() - hs, f.top() - hs, hs, hs),
            "ne": (f.right(), f.top() - hs, hs, hs),
            "se": (f.right(), f.bottom(), hs, hs),
            "sw": (f.left() - hs, f.bottom(), hs, hs),
        }
        for kind, box in spots.items():
            self.handles[kind].setGeometry(*[int(v) for v in box])
        # 변 핸들 : 테두리 바깥에 붙는 얇은 띠
        nw = max(60, min(r.width() - 40, 200))
        nh = max(60, min(r.height() - 40, 200))
        self.handles["n"].setGeometry(int(f.center().x() - nw / 2), f.top() - 8, int(nw), 8)
        self.handles["s"].setGeometry(int(f.center().x() - nw / 2), f.bottom(), int(nw), 8)
        self.handles["w"].setGeometry(f.left() - 8, int(f.center().y() - nh / 2), 8, int(nh))
        self.handles["e"].setGeometry(f.right(), int(f.center().y() - nh / 2), 8, int(nh))
        self.move_handle.setGeometry(f.left() + 4, f.top() - 11, max(40, f.width() - 8), 11)

    def _show_handles(self, on: bool) -> None:
        for h in list(self.handles.values()) + [self.move_handle]:
            if on:
                h.show()
            else:
                h.hide()

    # ── 프리셋 / 크기 ───────────────────────────────────────────────────
    def apply_preset(self, key: str) -> None:
        self.custom = key == "custom"
        self.preset = key
        if key == "custom":
            if self.region.isNull():
                self.region = QRect(0, 0, 960, 540)
            self._sync_ui()
            return
        w, h = (int(v) for v in key.split("x"))
        avail_w, avail_h = int(self._screen.width() * 0.92), int(self._screen.height() * 0.86)
        scale = min(1.0, avail_w / w, avail_h / h)
        cw, ch = even(w * scale), even(h * scale)
        self.region = QRect(0, 0, cw, ch)
        self.region.moveCenter(self._screen.center())
        self.region.setWidth(cw)
        self.region.setHeight(ch)
        self._sync_ui()

    def set_custom_mode(self) -> None:
        self.custom = True
        self._sync_ui()

    def _sync_ui(self) -> None:
        r = self.region
        for k, b in self.bar.preset_buttons.items():
            b.setChecked((k == self.preset) if k != "custom" else self.custom)
        self.bar.set_size_text(f"{r.width()}×{r.height()}")
        self._layout_windows()
        self._position_handles()

    def set_region(self, rect: QRect) -> None:
        """외부(테스트/프리셋)에서 영역을 바꿀 때."""
        self._apply_region(rect)

    def _apply_region(self, rect: QRect) -> None:
        """영역 적용 공통 처리 : 최소 크기·짝수 정렬·화면 클램프."""
        rect = QRect(rect)
        s = self._screen
        rect.setWidth(min(s.width(), max(160, even(rect.width()))))
        rect.setHeight(min(s.height(), max(90, even(rect.height()))))
        rect.moveLeft(max(s.left() + 1, min(rect.left(), s.right() - rect.width() - 1)))
        rect.moveTop(max(s.top() + 1, min(rect.top(), s.bottom() - rect.height() - 1)))
        self.region = rect
        self.custom = True
        self._sync_ui()

    def _on_handle_drag(self, kind: str, start_geom: QRect, delta: QPoint) -> Optional[QRect]:
        """핸들 드래그. start_geom 이 비어 있으면 현재 영역을 돌려준다(드래그 시작점 기록용)."""
        if start_geom.isNull():
            return QRect(self.region)
        dx, dy = delta.x(), delta.y()
        r = QRect(start_geom)
        if kind == "move":
            r.translate(dx, dy)
            self._apply_region(r)
            return r
        left, top, right, bottom = r.left(), r.top(), r.right(), r.bottom()
        if "w" in kind:
            left = min(left + dx, right - 160)     # 최소 크기 아래로는 접히지 않게
        if "e" in kind:
            right = max(right + dx, left + 160)
        if "n" in kind:
            top = min(top + dy, bottom - 90)
        if "s" in kind:
            bottom = max(bottom + dy, top + 90)
        new = QRect(QPoint(left, top), QPoint(right, bottom)).normalized()
        if new.width() >= 160 and new.height() >= 90:
            self._apply_region(new)
            return new
        return QRect(self.region)

    def move_region(self, delta: QPoint) -> None:
        self.region = self.region.translated(delta)
        self.region.moveLeft(max(self._screen.left(), min(self.region.left(),
                                                            self._screen.right() - self.region.width())))
        self.region.moveTop(max(self._screen.top(), min(self.region.top(),
                                                          self._screen.bottom() - self.region.height())))
        self._layout_windows()

    # ── 녹화 ────────────────────────────────────────────────────────────
    def state_text(self) -> str:
        if not self.recorder:
            return "대기"
        if not self.recorder.recording:
            return "대기"
        return "일시정지" if self.recorder.paused else "녹화중"

    def set_state_text(self) -> None:
        st = "idle"
        if self.recorder and self.recorder.recording:
            st = "pause" if self.recorder.paused else "rec"
        self.frame.set_state(st)
        self.bar.set_state(st)

    def toggle_record(self) -> None:
        if self.recorder and self.recorder.recording:
            self.stop_record()
        else:
            self.start_record()

    def start_record(self) -> bool:
        if self.backend is None:
            self.bar.lbl_recent.setText("화면 캡처를 쓸 수 없습니다 (mss 미설치)")
            return False
        if not self.ffmpeg:
            self.bar.lbl_recent.setText("ffmpeg 를 찾을 수 없습니다")
            return False
        if self.recorder and self.recorder.recording:
            return False
        self.recorder = Recorder(self.ffmpeg, self.backend, self.out_dir, parent=self)
        self.recorder.audio_mode = self.bar.cmb_audio.currentData()
        self.recorder.mic_name = self.audio.mics[0] if self.audio.mics else ""
        self.recorder.system_name = self.audio.systems[0] if self.audio.systems else ""
        self.recorder.draw_cursor = self.bar.btn_cursor.isChecked()
        self.recorder.tick.connect(self._on_tick)
        self.recorder.error.connect(self._on_error)
        self.recorder.finished.connect(self._on_finished)
        rect = self.capture_rect()
        if not self.recorder.start(rect):
            return False
        # 촬영 중에는 프레임이 영상에 찍히지 않도록 테두리만 남기고 핸들은 숨긴다
        self._show_handles(False)
        self._check_audio_note()
        self.set_state_text()
        self.bar.set_timer(0)
        return True

    def _check_audio_note(self) -> None:
        mode = self.bar.cmb_audio.currentData()
        if mode in ("system", "both") and not self.audio.systems:
            self.bar.lbl_recent.setText("시스템 소리 장치 없음 → 무음으로 저장 (README 참고)")
        elif mode in ("mic", "both") and not self.audio.mics:
            self.bar.lbl_recent.setText("마이크 장치 없음 → 무음으로 저장")

    def toggle_pause(self) -> None:
        if not self.recorder or not self.recorder.recording:
            return
        if self.recorder.paused:
            self.recorder.resume()
        else:
            self.recorder.pause()
        self.set_state_text()

    def stop_record(self) -> None:
        if not self.recorder or not self.recorder.recording:
            return
        self.recorder.stop()
        self._show_handles(True)
        self.set_state_text()
        self.bar.set_state("idle")

    def _on_tick(self, sec: float) -> None:
        self.bar.set_timer(sec)

    def _on_error(self, msg: str) -> None:
        self.bar.lbl_recent.setText(msg.splitlines()[0][:60])

    def _on_finished(self, path: str) -> None:
        if path:
            self._recent = path
            self.bar.lbl_recent.setText(f"저장 완료 · {os.path.basename(path)}")
        self.set_state_text()
        if self._pending_restart and not (self.recorder and self.recorder.recording):
            self._pending_restart = False
            QTimer.singleShot(600, self.restart_for_update)

    def capture_rect(self) -> QRect:
        """실제 캡처 좌표(physical px, 짝수). 고DPI 배율을 곱한다."""
        dpr = 1.0
        try:
            scr = QGuiApplication.primaryScreen()
            if scr is not None:
                dpr = scr.devicePixelRatio() or 1.0
        except Exception:
            pass
        r = self.region
        return QRect(int(round(r.x() * dpr)), int(round(r.y() * dpr)),
                     even(r.width() * dpr), even(r.height() * dpr))

    # ── 오디오/커서 ─────────────────────────────────────────────────────
    def on_audio_changed(self) -> None:
        mode = self.bar.cmb_audio.currentData()
        if mode in ("system", "both") and not self.audio.systems:
            self.bar.lbl_recent.setText("시스템 소리 장치가 감지되지 않았습니다")
        elif not self.audio.mics and mode in ("mic", "both"):
            self.bar.lbl_recent.setText("마이크 장치가 감지되지 않았습니다")

    def toggle_cursor(self) -> None:
        if self.recorder:
            self.recorder.draw_cursor = self.bar.btn_cursor.isChecked()

    # ── 판서 ────────────────────────────────────────────────────────────
    def toggle_draw(self) -> None:
        if self.draw_mode:
            self.exit_draw()
        else:
            self.enter_draw()

    def enter_draw(self) -> None:
        if self.draw_mode:
            return
        self.draw_mode = True
        self.canvas.setGeometry(self.region)
        self.canvas.set_draw_mode(True)         # 히트테스트 막 ON (마우스가 캔버스에 잡힌다)
        set_click_through(self.canvas, False)   # 캔버스가 마우스를 받는다
        self.canvas.show()
        self.canvas.raise_()
        self.toolbar.show()
        self.toolbar.raise_()                   # 캔버스보다 항상 위(툴바 재클릭 보장)
        self.bar.raise_()                       # 컨트롤 바도 판서 중 계속 조작 가능하게
        self.bar.btn_draw.setChecked(True)
        self.bar.lbl_recent.setText("판서 모드 — 그린 내용은 영상에 함께 찍힙니다 (ESC 종료)")
        self._layout_windows()
        self.sync_tool_buttons()
        # setWindowFlag/show 로 z-order 가 다시 잡힐 수 있어 이벤트 루프 한 번 뒤에 한 번 더 올린다.
        QTimer.singleShot(0, self._raise_toolbar)
        try:
            self.canvas.setFocus()
        except Exception:
            pass

    def exit_draw(self) -> None:
        """그린 내용은 화면에 남긴 채, 마우스만 클릭스루(바탕화면 조작)로 돌려준다."""
        if not self.draw_mode:
            return
        self.draw_mode = False
        set_click_through(self.canvas, True)
        self.canvas.set_draw_mode(False)    # 히트테스트 막 제거 → 다시 완전 투명(클릭스루)
        self.canvas.show()          # 투명·클릭스루 상태로 계속 표시(판서 유지)
        self.toolbar.hide()
        self.bar.btn_draw.setChecked(False)
        self.bar.lbl_recent.setText("판서 유지 · 바탕화면 조작 가능 (Ctrl+D 로 다시 그리기)")
        if not self.canvas.strokes and not self.draw_mode:
            pass

    def _raise_toolbar(self) -> None:
        """판서 툴바를 캔버스·프레임보다 위로 올린다(판서 중에도 툴바를 다시 클릭할 수 있게)."""
        try:
            self.toolbar.raise_()
        except Exception:
            pass

    def clear_drawings(self) -> None:
        self.canvas.clear()
        self.bar.lbl_recent.setText("판서 전체 지움")

    def undo_draw(self) -> None:
        if not self.canvas.undo():
            self.bar.lbl_recent.setText("되돌릴 판서가 없습니다")
        self._raise_toolbar()

    def set_tool(self, key: str) -> None:
        self.canvas.tool = key
        self.sync_tool_buttons()
        self._raise_toolbar()
        names = {k: n for k, n, _ in TOOLS}
        self.bar.lbl_recent.setText(f"도구: {names.get(key, key)}")

    def sync_tool_buttons(self) -> None:
        for k, b in self.toolbar.tool_buttons.items():
            b.setChecked(k == self.canvas.tool)

    def set_pen_color(self, color: str) -> None:
        self.canvas.pen_color = color
        for c, b in self.toolbar.swatches.items():
            b.setChecked(c == color)
        self._raise_toolbar()

    def set_width(self, w: int) -> None:
        self.canvas.width = w
        for ww, b in self.toolbar.width_buttons.items():
            b.setChecked(ww == w)
        self._raise_toolbar()

    # ── 자동 업데이트 ──────────────────────────────────────────────────
    def check_updates(self, manual: bool = False) -> None:
        """백그라운드 스레드에서 버전 확인(+필요하면 다운로드·교체)을 시작한다."""
        if self._quitting or self._shutdown_done:
            return
        if _updater is None:
            self.bar.set_update_text(self._update_error or "업데이트 사용 불가")
            return
        if self._update_thread is not None and self._update_thread.is_alive():
            if manual:
                self.bar.set_update_text("확인 중…")
            return
        if manual:
            self.bar.set_update_text("확인 중…")
        current = APP_VERSION
        url = self._update_url
        folder = app_dir()

        def work() -> None:
            try:
                res = _updater.check_and_update(folder, current, url, apply=True, cache_bust=True)
            except Exception as exc:      # 어떤 경우에도 앱을 죽이지 않는다
                res = {"ok": False, "status": "error",
                       "message": f"업데이트 확인 실패: {exc}",
                       "restart_required": False, "applied": [], "remote_version": None}
            if not self._shutdown_done:
                self.update_checked.emit(res)

        self._update_thread = threading.Thread(target=work, name="nokhwagak-update", daemon=True)
        self._update_thread.start()

    def _on_update_result(self, res: dict) -> None:
        if self._shutdown_done:
            return
        status = (res or {}).get("status")
        remote = (res or {}).get("remote_version") or ""
        if status == "updated":
            self.bar.set_update_text(f"새 버전 v{remote} 적용")
            if self.recorder is not None and self.recorder.recording:
                self._pending_restart = True
                self.bar.lbl_recent.setText(f"새 버전 v{remote} 준비됨 · 녹화를 마치면 자동 재시작")
            else:
                self.bar.lbl_recent.setText(f"새 버전 v{remote} 적용됨 · 자동으로 다시 시작합니다")
                QTimer.singleShot(900, self.restart_for_update)
        elif status == "up_to_date":
            self.bar.set_update_text("최신 버전")
        elif status == "offline":
            self.bar.set_update_text("오프라인 · 현재 버전 유지")
        elif status in ("error", "verify_failed", "invalid_manifest"):
            self.bar.set_update_text("업데이트 확인 실패")
            msg = str(res.get("message") or "업데이트를 확인하지 못했습니다")
            self.bar.lbl_recent.setText(msg[:90])
        elif status == "disabled":
            self.bar.set_update_text("업데이트 사용 안 함")

    def restart_for_update(self) -> None:
        """새 버전으로 무콘솔 재시작한다(실패하면 수동 재실행 안내로 대체)."""
        if self._shutdown_done:
            return
        if self.recorder is not None and self.recorder.recording:
            self._pending_restart = True
            return
        ok = False
        try:
            ok = bool(_updater and _updater.spawn_restart(app_dir()))
        except Exception:
            ok = False
        if ok:
            self._quitting = True
            self._shutdown()
            app = QApplication.instance()
            if app is not None:
                app.quit()
        else:
            self.bar.lbl_recent.setText("업데이트 적용됨 · 프로그램을 다시 실행해 주세요")

    # ── 종료 (녹화 저장 → 핫키 해제 → 서브프로세스 정리 → 창 닫기 → quit) ──
    def quit_app(self) -> None:
        """[✕ 종료] · Ctrl+Q · 창 닫기 — 녹화 중이면 안전하게 정지·저장 후 완전 종료."""
        if self._quitting:
            return
        self._quitting = True
        if self.recorder is not None and self.recorder.recording:
            try:
                self.bar.lbl_recent.setText("녹화를 정지하고 저장하는 중…")
                QApplication.processEvents()
            except Exception:
                pass
            try:
                self.stop_record()
            except Exception:
                pass
        self._shutdown()
        app = QApplication.instance()
        if app is not None:
            QTimer.singleShot(0, app.quit)

    def _unregister_hotkeys(self) -> None:
        """글로벌 핫키 리스너/타이머를 해제한다(여러 번 호출해도 안전)."""
        timer = getattr(self, "_hk_timer", None)
        if timer is not None:
            try:
                timer.stop()
                timer.deleteLater()
            except Exception:
                pass
            self._hk_timer = None
        ids = dict(getattr(self, "_hk_ids", {}) or {})
        self._hk_ids = {}
        if IS_WIN and ids:
            try:
                hwnd = 0
                win = getattr(self, "_hk_window", None)
                if win is not None:
                    hwnd = int(win.winId())
                for hid in ids:
                    try:
                        ctypes.windll.user32.UnregisterHotKey(ctypes.c_void_p(hwnd), int(hid))
                    except Exception:
                        pass
            except Exception:
                pass

    def _shutdown(self) -> None:
        """모든 창 · 핫키 · 스레드 · 서브프로세스를 정리한다(잔여 프로세스를 남기지 않는다)."""
        if self._shutdown_done:
            return
        self._shutdown_done = True
        # 1) 글로벌 핫키(Windows RegisterHotKey) 해제
        self._unregister_hotkeys()
        # 2) 업데이트 스레드(다운로드 중이면 잠시 기다린다)
        thread = self._update_thread
        if thread is not None and thread.is_alive():
            try:
                thread.join(timeout=3)
            except Exception:
                pass
        self._update_thread = None
        # 3) 녹화 엔진 / ffmpeg 등 서브프로세스 정리
        rec = self.recorder
        self.recorder = None
        if rec is not None:
            try:
                rec.abort()
            except Exception:
                pass
        # 4) 단축키 객체
        for sc in list(getattr(self, "_shortcuts", [])):
            try:
                sc.setEnabled(False)
                sc.deleteLater()
            except Exception:
                pass
        self._shortcuts = []
        # 5) 모든 Qt 창 닫기(오버레이 · 컨트롤 바 · 툴바 · 캔버스 · 핸들 · 핫키 창)
        widgets = [self.canvas, self.toolbar, self.bar, self.frame, self.move_handle]
        widgets += list(self.handles.values())
        hk_win = getattr(self, "_hk_window", None)
        if hk_win is not None:
            widgets.append(hk_win)
            self._hk_window = None
        for w in widgets:
            try:
                w.blockSignals(True)
            except Exception:
                pass
            try:
                w.hide()
                w.close()
            except Exception:
                pass
            try:
                w.deleteLater()
            except Exception:
                pass

    def open_folder(self) -> None:
        os.makedirs(self.out_dir, exist_ok=True)
        if IS_WIN:
            os.startfile(self.out_dir)  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", self.out_dir])
        else:
            subprocess.Popen(["xdg-open", self.out_dir])

    def close(self) -> None:
        """aboutToQuit 에서도 불린다 — 녹화 저장 후 완전 정리(재호출 안전)."""
        if self._shutdown_done:
            return
        if self.recorder is not None and self.recorder.recording:
            try:
                self.stop_record()
            except Exception:
                pass
        self._shutdown()

    # ── 단축키 ──────────────────────────────────────────────────────────
    def _install_hotkeys(self) -> None:
        for seq, fn in ((QKeySequence("F9"), self.toggle_record),
                        (QKeySequence("F10"), self.toggle_pause),
                        (QKeySequence("Ctrl+D"), self.toggle_draw),
                        (QKeySequence("Ctrl+Z"), self.undo_draw),
                        (QKeySequence("Escape"), self._on_esc),
                        (QKeySequence("Ctrl+Q"), self.quit_app)):
            for w in (self.bar, self.toolbar):
                sc = QShortcut(seq, w)
                sc.setContext(Qt.ApplicationShortcut)
                sc.activated.connect(fn)
                self._shortcuts.append(sc)
        if IS_WIN:
            self._register_global_hotkeys()

    def _on_esc(self) -> None:
        if self.draw_mode:
            self.exit_draw()

    def _register_global_hotkeys(self) -> None:
        """창에 포커스가 없어도 F9/F10/Ctrl+D 가 먹도록 RegisterHotKey 사용(Windows).

        전용 숨김 창에 등록하고, 그 창(hwnd)으로 온 메시지만 꺼내므로 Qt 가 쓰는
        메시지 큐를 건드리지 않는다.
        """
        try:
            from ctypes import wintypes

            class MSG(ctypes.Structure):
                _fields_ = [("hWnd", wintypes.HWND), ("message", wintypes.UINT),
                            ("wParam", wintypes.WPARAM), ("lParam", wintypes.LPARAM),
                            ("time", wintypes.DWORD), ("pt", wintypes.POINT)]

            self._hk_window = QWidget()
            self._hk_window.setWindowFlags(Qt.Tool | Qt.FramelessWindowHint)
            self._hk_window.resize(1, 1)
            self._hk_window.setAttribute(Qt.WA_DontShowOnScreen, True)
            self._hk_window.show()
            hwnd = int(self._hk_window.winId())
            MOD_NOREPEAT, MOD_CONTROL = 0x4000, 0x0002
            VK_F9, VK_F10, VK_D, VK_ESC = 0x78, 0x79, 0x44, 0x1B
            self._hk_ids = {}
            for hid, mods, vk, fn in ((1, MOD_NOREPEAT, VK_F9, self.toggle_record),
                                      (2, MOD_NOREPEAT, VK_F10, self.toggle_pause),
                                      (3, MOD_CONTROL | MOD_NOREPEAT, VK_D, self.toggle_draw),
                                      (4, MOD_NOREPEAT, VK_ESC, self._on_esc)):
                if ctypes.windll.user32.RegisterHotKey(hwnd, hid, mods, vk):
                    self._hk_ids[hid] = fn

            def pump():
                msg = MSG()
                while ctypes.windll.user32.PeekMessageW(ctypes.byref(msg), hwnd,
                                                        0x0312, 0x0312, 1):   # WM_HOTKEY 만
                    fn = self._hk_ids.get(int(msg.wParam))
                    if fn:
                        fn()
            self._hk_timer = QTimer(self)
            self._hk_timer.timeout.connect(pump)
            self._hk_timer.start(40)
        except Exception:
            pass


# ──────────────────────────────────────────────────────────────────────────────
# 10. 진입점
# ──────────────────────────────────────────────────────────────────────────────
def main() -> int:
    enable_dpi_awareness()
    set_app_user_model_id()              # QApplication/창 생성 전에 지정해야 작업표시줄 그룹이 잡힌다
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setQuitOnLastWindowClosed(False)
    icon = app_icon()
    if not icon.isNull():
        app.setWindowIcon(icon)          # 창 + 작업표시줄 전용 아이콘
    ensure_shortcut_file()               # 폴더 내 녹화각_PC.lnk 자동 생성(Windows)
    ctrl = AppController(icon=icon)
    app.aboutToQuit.connect(ctrl.close)
    print(f"{APP_NAME} v{APP_VERSION} — F9 녹화, F10 일시정지, Ctrl+D 판서, ✕ 종료")
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
