# -*- coding: utf-8 -*-
"""Windows 바로가기(.lnk) 생성기 — 표준 라이브러리만 사용.

PowerShell·COM·별도 프로세스 없이 MS-SHELL LINK 바이너리를 직접 만든다.
(콘솔/명령 처리기 프로세스가 전혀 뜨지 않게 하기 위한 선택)

    shortcut.ensure_shortcut(r"C:\\...\\녹화각_PC", icon_path=...)

만들어지는 바로가기
    대상   : %windir%\\System32\\wscript.exe
    인수   : "<앱 폴더>\\녹화각_PC_실행.vbs"   (무콘솔 런처)
    작업 폴더: 앱 폴더
    아이콘 : <앱 폴더>\\assets\\icon.ico
"""

from __future__ import annotations

import os
import struct
import sys
from typing import Optional

HEADER_SIZE = 0x4C
CLSID_SHELL_LINK = bytes.fromhex("0114020000000000C000000000000046")

# LinkFlags
HAS_LINK_INFO = 0x00000002
HAS_NAME = 0x00000004
HAS_WORKING_DIR = 0x00000010
HAS_ARGUMENTS = 0x00000020
HAS_ICON_LOCATION = 0x00000040
IS_UNICODE = 0x00000080
HAS_EXP_STRING = 0x00000200

FILE_ATTRIBUTE_ARCHIVE = 0x00000020
SW_SHOWNORMAL = 1
DRIVE_FIXED = 3

LNK_NAME = "녹화각_PC.lnk"
VBS_NAME = "녹화각_PC_실행.vbs"
ICO_REL = os.path.join("assets", "icon.ico")


def _ansi(text: str) -> bytes:
    """시스템 ANSI 코드페이지로 인코딩(한국어 Windows 는 cp949). 실패하면 UTF-8."""
    for encoding in ("ascii", "mbcs", "cp949"):
        try:
            return text.encode(encoding)
        except (UnicodeEncodeError, LookupError):
            continue
    return text.encode("utf-8", "replace")


def _string_data(text: str) -> bytes:
    """StringData 항목 : 2바이트 문자 수(널 포함) + UTF-16LE 문자열."""
    data = text + "\x00"
    return struct.pack("<H", len(data)) + data.encode("utf-16-le")


def _pad4(data: bytes) -> bytes:
    rest = len(data) % 4
    return data + b"\x00" * ((4 - rest) % 4) if rest else data


def _link_info(local_base_path: str, suffix: str = "") -> bytes:
    """LinkInfo 구조(VolumeID + LocalBasePath + CommonPathSuffix)."""
    label = b"\x00"                       # 볼륨 라벨 없음
    volume_id = struct.pack("<IIII", 0, DRIVE_FIXED, 0, 0x10) + label
    volume_id = _pad4(volume_id)
    volume_id = struct.pack("<I", len(volume_id)) + volume_id[4:]
    base = _ansi(local_base_path) + b"\x00"
    common_suffix = _ansi(suffix) + b"\x00"

    header_size = 0x1C
    volume_off = header_size
    local_off = volume_off + len(volume_id)
    suffix_off = local_off + len(base)
    total = suffix_off + len(common_suffix)

    header = struct.pack("<IIIIIII", total, header_size, 0x1,
                         volume_off, local_off, 0, suffix_off)
    return header + volume_id + base + common_suffix


def _environment_block(target: str) -> bytes:
    """EnvironmentVariableDataBlock — %windir% 같은 환경 변수 경로를 함께 저장.

    EXTRA_DATA_BLOCK 은 [BlockSize(4)][Signature(4)][데이터] 순서다.
    """
    ansi = _ansi(target)[:259].ljust(260, b"\x00")
    uni = target.encode("utf-16-le")[:518].ljust(520, b"\x00")
    body = ansi + uni
    return struct.pack("<II", 8 + len(body), 0xA0000001) + body


def build_lnk(target: str, arguments: str = "", working_dir: str = "",
              icon: str = "", icon_index: int = 0, description: str = "",
              show_command: int = SW_SHOWNORMAL, env_target: str = "") -> bytes:
    """MS-SHELL LINK 바이트를 만든다."""
    flags = HAS_LINK_INFO | IS_UNICODE
    if description:
        flags |= HAS_NAME
    if working_dir:
        flags |= HAS_WORKING_DIR
    if arguments:
        flags |= HAS_ARGUMENTS
    if icon:
        flags |= HAS_ICON_LOCATION
    if env_target:
        flags |= HAS_EXP_STRING

    header = struct.pack("<I", HEADER_SIZE)
    header += CLSID_SHELL_LINK
    header += struct.pack("<I", flags)
    header += struct.pack("<I", FILE_ATTRIBUTE_ARCHIVE)
    header += b"\x00" * 24                      # Creation/Access/Write FILETIME
    header += struct.pack("<I", 0)              # FileSize
    header += struct.pack("<i", int(icon_index))
    header += struct.pack("<I", int(show_command))
    header += struct.pack("<H", 0)              # HotKey
    header += struct.pack("<H", 0)              # Reserved1
    header += struct.pack("<I", 0)              # Reserved2
    header += struct.pack("<I", 0)              # Reserved3
    assert len(header) == HEADER_SIZE, len(header)

    data = header + _link_info(target)

    if description:
        data += _string_data(description)
    if working_dir:
        data += _string_data(working_dir)
    if arguments:
        data += _string_data(arguments)
    if icon:
        data += _string_data(icon)

    if env_target:
        data += _environment_block(env_target)
    data += struct.pack("<I", 0)                # ExtraData 종료 블록
    return data


def _extra_offset(data: bytes) -> int:
    """헤더 → (IDList) → LinkInfo → StringData 를 지나 ExtraData 가 시작하는 위치."""
    flags = struct.unpack_from("<I", data, 20)[0]
    pos = 0x4C
    if flags & 0x01:                                     # HasLinkTargetIDList
        pos += 2 + struct.unpack_from("<H", data, pos)[0]
    if flags & 0x02:                                     # HasLinkInfo
        pos += struct.unpack_from("<I", data, pos)[0]
    for bit in (0x04, 0x08, 0x10, 0x20, 0x40):           # 이름/상대/작업폴더/인수/아이콘
        if flags & bit:
            count = struct.unpack_from("<H", data, pos)[0]
            pos += 2 + count * 2
    return pos


def self_check(data: bytes) -> None:
    """만든 바이트가 최소 구조를 지켰는지 확인한다(잘못된 .lnk 로 덮어쓰지 않게)."""
    if len(data) < HEADER_SIZE + 4:
        raise ValueError("lnk too short")
    if struct.unpack_from("<I", data, 0)[0] != HEADER_SIZE:
        raise ValueError("bad header size")
    if data[4:20] != CLSID_SHELL_LINK:
        raise ValueError("bad clsid")
    if struct.unpack_from("<I", data, 20)[0] & ~0x0000FFFF:
        raise ValueError("unexpected link flags")
    pos = _extra_offset(data)
    while True:
        if pos + 4 > len(data):
            raise ValueError("missing extradata terminator")
        size = struct.unpack_from("<I", data, pos)[0]
        if size == 0:
            if pos + 4 != len(data):
                raise ValueError("trailing bytes after terminator")
            return
        if size < 8 or pos + size > len(data):
            raise ValueError("bad extradata block")
        pos += size


def default_target() -> str:
    root = (os.environ.get("SystemRoot") or os.environ.get("WINDIR") or r"C:\Windows").rstrip("\\/")
    return root + "\\System32\\wscript.exe"


def default_pythonw(app_dir: str) -> str:
    """콘솔 없는 실행에 쓸 pythonw.exe — 전용 환경(.venv) 우선, 없으면 PATH 의 pythonw.exe."""
    for cand in (os.path.join(app_dir, ".venv", "Scripts", "pythonw.exe"),
                 os.path.join(os.path.dirname(sys.executable), "pythonw.exe")):
        if os.path.exists(cand):
            return cand
    return "pythonw.exe"


def default_pythonw(app_dir: str) -> str:
    """콘솔 없는 실행에 쓸 pythonw.exe — 전용 환경(.venv) 우선, 없으면 PATH 의 pythonw.exe."""
    for cand in (os.path.join(app_dir, ".venv", "Scripts", "pythonw.exe"),
                 os.path.join(os.path.dirname(sys.executable), "pythonw.exe")):
        if os.path.exists(cand):
            return cand
    return "pythonw.exe"


def ensure_shortcut(app_dir: str, icon_path: Optional[str] = None,
                    vbs_name: str = VBS_NAME, lnk_name: str = LNK_NAME) -> str:
    """앱 폴더에 `녹화각_PC.lnk` 를 만든다(이미 있으면 갱신). 만들어진 경로를 돌려준다.

    기본 대상은 무콘셜 런처 `녹화각_PC_실행.vbs`(wscript.exe) 이고,
    런처가 없으면 pythonw.exe 로 본체를 직접 실행한다. (.bat 에 의존하지 않는다)
    """
    app_dir = os.path.abspath(app_dir)
    vbs_path = os.path.join(app_dir, vbs_name)
    lnk_path = os.path.join(app_dir, lnk_name)

    use_vbs = os.path.exists(vbs_path)
    if use_vbs:
        target = default_target()
        arguments = f'"{vbs_path}"'
    else:
        target = default_pythonw(app_dir)
        arguments = f'"{os.path.join(app_dir, "녹화각_PC.py")}"'

    icon = icon_path if icon_path and os.path.exists(icon_path) else \
        os.path.join(app_dir, ICO_REL)
    if not os.path.exists(icon):
        icon = ""

    data = build_lnk(
        target=target,
        arguments=arguments,
        working_dir=app_dir,
        icon=icon,
        description="녹화각_PC — 무설치 사각 영역 녹화기",
        env_target=(r"%windir%\System32\wscript.exe" if use_vbs else ""),
    )
    self_check(data)

    tmp = lnk_path + ".new"
    with open(tmp, "wb") as fh:
        fh.write(data)
    os.replace(tmp, lnk_path)
    return lnk_path
