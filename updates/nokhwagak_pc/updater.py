# -*- coding: utf-8 -*-
"""녹화각_PC 자동 업데이트 엔진 (표준 라이브러리만 사용).

앱은 실행 직후 백그라운드 스레드에서 `check_and_update()` 를 호출한다.
서버(`version.json`)의 버전이 현재 `APP_VERSION` 보다 높으면 사용자의 클릭 없이
필요한 파일을 내려받아 **SHA-256 + ast.parse(문법)** 로 검증하고, 기존 파일을
`.bak` 로 백업한 뒤 원자적으로 교체한다. 호출한 쪽은 결과의 `restart_required`
가 True 이면 `spawn_restart()` 로 새 프로세스를 띄우고 스스로 종료하면 된다.

version.json 은 아래 형태를 모두 받아들인다(유연 스키마).

    # 1) 가장 단순한 형태 — 본체 한 개
    {"version": "1.2.1",
     "url": "https://.../녹화각_PC.py",
     "sha256": "....",
     "notes": "버그 수정"}

    # 2) 파일 여러 개 (dict)
    {"version": "1.3.0",
     "files": {
        "녹화각_PC.py": {"url": "녹화각_PC.py", "sha256": "...."},
        "updater.py":   {"url": "updater.py",   "sha256": "...."}
     }}

    # 3) 파일 여러 개 (list)
    {"version": "1.3.0",
     "files": [{"name": "녹화각_PC.py", "url": "https://...", "sha256": "...."}]}

`url`/`files` 가 없고 `version` 만 있으면 version.json 옆의 `녹화각_PC.py` 를 받는다.
sha256 이 없는 파일은 해시 검증을 건너뛰되(문법 검증은 항상 수행) 결과에 경고를 남긴다.

보안 경계
  · 내려받는 파일 이름은 상대 경로만 허용하고 `..`·절대 경로·드라이브 문자·콜론을 거부한다.
    (앱 폴더 밖으로 쓰는 것을 막는다)
  · 한 파일 최대 32MB, version.json 최대 512KB.
  · 모든 파일을 먼저 내려받아 검증한 뒤에야 하나라도 쓴다(부분 업데이트로 깨지지 않게).
"""

from __future__ import annotations

import ast
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Dict, List, Optional, Tuple

APP_NAME = "녹화각_PC"
DEFAULT_VERSION_URL = "https://tools-kr.github.io/updates/nokhwagak_pc/version.json"
DEFAULT_MAIN_FILE = "녹화각_PC.py"
DEFAULT_TIMEOUT = 8.0
MAX_FILE_BYTES = 32 * 1024 * 1024
MAX_MANIFEST_BYTES = 512 * 1024
USER_AGENT = "nokhwagak-pc-updater/1.2"

# 자동 업데이트로 덮어쓸 수 있는 확장자 (실행 파일·바로가기 교체는 막는다)
ALLOWED_SUFFIXES = (".py", ".txt", ".md", ".json", ".ico", ".png", ".vbs", ".bat")

VERSION_KEYS = ("version", "latest", "latest_version", "app_version", "new_version", "ver")
URL_KEYS = ("url", "download", "download_url", "file", "href", "py_url", "src")
NAME_KEYS = ("name", "file", "filename", "path", "target")
SHA_KEYS = ("sha256", "sha_256", "sha-256", "hash", "checksum", "digest")
NOTES_KEYS = ("notes", "changelog", "release_notes", "description", "message")


class UpdateError(Exception):
    """업데이트 처리 중 사용자에게 그대로 보여줄 수 있는 오류."""


# ──────────────────────────────────────────────────────────────────────────────
# 버전 비교
# ──────────────────────────────────────────────────────────────────────────────
def parse_version(value) -> Tuple[int, int, int, int]:
    """'v1.2.0', '1.2.0-beta', '1.2' 같은 문자열을 비교 가능한 4-tuple 로 만든다."""
    text = str(value or "").strip().lower()
    if text.startswith("v"):
        text = text[1:]
    text = re.split(r"[-+_\s]", text, maxsplit=1)[0]
    nums = [int(n) for n in re.findall(r"\d+", text)[:4]]
    while len(nums) < 4:
        nums.append(0)
    return tuple(nums)  # type: ignore[return-value]


def is_newer(remote, current) -> bool:
    """서버 버전이 현재 버전보다 높은가."""
    return parse_version(remote) > parse_version(current)


# ──────────────────────────────────────────────────────────────────────────────
# HTTP
# ──────────────────────────────────────────────────────────────────────────────
def _short_reason(exc: BaseException) -> str:
    if isinstance(exc, urllib.error.HTTPError):
        return f"HTTP {exc.code}"
    if isinstance(exc, urllib.error.URLError):
        reason = getattr(exc, "reason", exc)
        return str(reason)
    return str(exc) or exc.__class__.__name__


def http_get(url: str, timeout: float = DEFAULT_TIMEOUT, max_bytes: int = MAX_FILE_BYTES,
             cache_bust: bool = False) -> bytes:
    """URL 을 읽어 바이트로 돌려준다. 크기 제한을 넘으면 UpdateError."""
    if not url:
        raise UpdateError("다운로드 주소가 비어 있습니다")
    # 한글 파일명이 들어간 URL 은 그대로 보내면 http.client 가 ASCII 로 인코딩하다 실패한다.
    url = urllib.parse.quote(str(url), safe=":/?#[]@!$&'()*+,;=%")
    if cache_bust:
        sep = "&" if "?" in url else "?"
        url = f"{url}{sep}_={int(time.time() * 1000)}"
    req = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Cache-Control": "no-cache",
        "Pragma": "no-cache",
    })
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise UpdateError(f"파일이 너무 큽니다 (최대 {max_bytes // (1024 * 1024)}MB)")
    return data


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# ──────────────────────────────────────────────────────────────────────────────
# version.json 해석 (유연 스키마)
# ──────────────────────────────────────────────────────────────────────────────
def _pick(mapping: dict, keys, default=None):
    for key in keys:
        if isinstance(mapping, dict) and key in mapping:
            value = mapping[key]
            if value not in (None, ""):
                return value
    return default


def _sha_of(spec: dict, name: Optional[str] = None,
            manifest_sha: Optional[dict] = None) -> Optional[str]:
    """spec(또는 manifest 의 sha256 맵)에서 64자리 16진 해시를 찾는다."""
    candidates = []
    for key in SHA_KEYS:
        if isinstance(spec, dict) and key in spec:
            candidates.append(spec[key])
    if manifest_sha:
        if name and isinstance(manifest_sha, dict):
            candidates.append(manifest_sha.get(name))
            candidates.append(manifest_sha.get(os.path.basename(name)))
        elif isinstance(manifest_sha, str):
            candidates.append(manifest_sha)
    for value in candidates:
        if isinstance(value, str):
            value = value.strip().lower()
            if re.fullmatch(r"[0-9a-f]{64}", value):
                return value
    return None


def _name_from_url(url: str, fallback: str = DEFAULT_MAIN_FILE) -> str:
    path = urllib.parse.urlparse(url).path
    base = urllib.parse.unquote(os.path.basename(path))
    return base or fallback


def _base_dir_url(version_url: str) -> str:
    url = version_url.split("?", 1)[0].split("#", 1)[0]
    if not url.endswith("/"):
        url = url.rsplit("/", 1)[0] + "/"
    return url


def _file_item(name: Optional[str], spec, base_url: str, manifest: dict) -> dict:
    """files 의 한 항목(dict/str)을 {name,url,sha256} 로 정규화한다."""
    manifest_sha = manifest.get("sha256") if isinstance(manifest.get("sha256"), dict) else None
    if isinstance(spec, str):
        url = spec
        name = name or _name_from_url(url)
        sha = _sha_of({}, name, manifest_sha)
    elif isinstance(spec, dict):
        url = _pick(spec, URL_KEYS, "")
        name = name or _pick(spec, NAME_KEYS) or _name_from_url(url)
        sha = _sha_of(spec, name, manifest_sha)
    else:
        raise UpdateError("files 항목 형식이 올바르지 않습니다")
    if not url:
        raise UpdateError(f"{name} 의 다운로드 주소가 없습니다")
    return {"name": str(name), "url": urllib.parse.urljoin(base_url, str(url)), "sha256": sha}


def normalize_manifest(payload, version_url: str = DEFAULT_VERSION_URL) -> Dict:
    """version.json(문자열/JSON)을 {version, notes, files:[{name,url,sha256}]} 로 정규화한다."""
    if isinstance(payload, (bytes, bytearray)):
        try:
            payload = payload.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise UpdateError(f"version.json 인코딩을 읽을 수 없습니다: {exc}")
    if isinstance(payload, str):
        text = payload.strip()
        if not text:
            raise UpdateError("version.json 이 비어 있습니다")
        try:
            payload = json.loads(text)
        except json.JSONDecodeError:
            # "1.2.1" 처럼 버전 문자열만 오는 경우도 받아준다.
            if re.fullmatch(r"v?\d+(\.\d+)*([-+.\w]*)", text):
                payload = {"version": text}
            else:
                raise UpdateError("version.json 을 JSON 으로 읽을 수 없습니다")
    if not isinstance(payload, dict):
        raise UpdateError("version.json 형식이 올바르지 않습니다(객체가 아님)")

    version = _pick(payload, VERSION_KEYS)
    if version is None:
        raise UpdateError("version.json 에 version 항목이 없습니다")
    version = str(version).strip()

    notes = str(_pick(payload, NOTES_KEYS, "") or "")
    base = _base_dir_url(version_url)

    items: List[dict] = []
    raw_files = payload.get("files")
    if isinstance(raw_files, dict):
        for name, spec in raw_files.items():
            items.append(_file_item(str(name), spec, base, payload))
    elif isinstance(raw_files, list):
        for spec in raw_files:
            items.append(_file_item(None, spec, base, payload))
    elif raw_files in (None, "", []):
        url = _pick(payload, URL_KEYS)
        if url:
            name = _pick(payload, NAME_KEYS) or _name_from_url(str(url))
            items.append({"name": str(name), "url": urllib.parse.urljoin(base, str(url)),
                          "sha256": _sha_of(payload)})
        else:
            # url 이 없으면 version.json 옆의 본체 파일을 받는다(해시는 선택).
            items.append({"name": DEFAULT_MAIN_FILE,
                          "url": urllib.parse.urljoin(base, DEFAULT_MAIN_FILE),
                          "sha256": _sha_of(payload)})
    else:
        raise UpdateError("version.json 의 files 형식이 올바르지 않습니다")

    # 이름 중복 제거(뒤 항목 우선) + 안전성 검사
    unique: Dict[str, dict] = {}
    for item in items:
        check_name(item["name"])
        unique[item["name"]] = item
    if not unique:
        raise UpdateError("version.json 에 내려받을 파일이 없습니다")

    return {
        "version": version,
        "notes": notes,
        "files": list(unique.values()),
        "mandatory": bool(payload.get("mandatory", True)),
        "min_version": payload.get("min_version") or payload.get("min_supported"),
    }


def check_name(name: str) -> str:
    """업데이트 파일 이름이 앱 폴더 안의 안전한 상대 경로인지 확인한다."""
    raw = str(name or "").replace("\\", "/").strip()
    if not raw:
        raise UpdateError("파일 이름이 비어 있습니다")
    if raw.startswith("/") or re.match(r"^[a-zA-Z]:", raw) or ":" in raw:
        raise UpdateError(f"허용되지 않는 파일 경로: {name}")
    parts = [p for p in raw.split("/") if p not in ("", ".")]
    if not parts or any(p == ".." for p in parts):
        raise UpdateError(f"허용되지 않는 파일 경로: {name}")
    if not raw.lower().endswith(ALLOWED_SUFFIXES):
        raise UpdateError(f"업데이트할 수 없는 파일 형식: {name}")
    return "/".join(parts)


def safe_target(app_dir: str, name: str) -> str:
    """앱 폴더 밖으로 벗어나지 않는 실제 대상 경로를 만든다."""
    rel = check_name(name)
    base = os.path.realpath(app_dir)
    target = os.path.realpath(os.path.join(base, *rel.split("/")))
    if os.path.normcase(target) == os.path.normcase(base) or \
            not os.path.normcase(target).startswith(os.path.normcase(base) + os.sep):
        raise UpdateError(f"앱 폴더 밖 경로는 쓸 수 없습니다: {name}")
    return target


def verify_python_source(name: str, data: bytes) -> None:
    """`.py` 파일은 ast.parse + compile 로 문법을 검증한다(쓰기 전에)."""
    if not str(name).lower().endswith(".py"):
        return
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise UpdateError(f"{name} 인코딩이 UTF-8 이 아닙니다: {exc}")
    try:
        tree = ast.parse(text, filename=name)
        compile(tree, name, "exec")
    except SyntaxError as exc:
        raise UpdateError(f"{name} 문법 오류 — 업데이트를 취소했습니다 (줄 {exc.lineno}: {exc.msg})")


# ──────────────────────────────────────────────────────────────────────────────
# 적용
# ──────────────────────────────────────────────────────────────────────────────
def apply_updates(app_dir: str, files: List[dict]) -> Tuple[List[str], List[str]]:
    """검증을 마친 파일들을 `.bak` 백업 후 원자적으로 교체한다.

    files: [{"name": str, "data": bytes}, ...]
    반환: (쓴 파일 이름들, 백업 경로들)
    """
    targets = [(safe_target(app_dir, item["name"]), item) for item in files]  # 먼저 전부 검사
    written: List[str] = []
    backups: List[str] = []
    for target, item in targets:
        folder = os.path.dirname(target)
        if folder:
            os.makedirs(folder, exist_ok=True)
        if os.path.exists(target):
            backup = target + ".bak"
            try:
                shutil.copy2(target, backup)
                backups.append(backup)
            except OSError as exc:
                raise UpdateError(f"{item['name']} 백업 실패: {exc}")
        tmp = target + ".new"
        try:
            with open(tmp, "wb") as fh:
                fh.write(item["data"])
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, target)
        except OSError as exc:
            try:
                if os.path.exists(tmp):
                    os.remove(tmp)
            except OSError:
                pass
            raise UpdateError(f"{item['name']} 저장 실패: {exc}")
        written.append(item["name"])
    return written, backups


def _result(status: str, message: str, **extra) -> Dict:
    data = {
        "ok": status in ("up_to_date", "updated", "offline", "disabled", "applied"),
        "status": status,
        "message": message,
        "remote_version": None,
        "current_version": None,
        "applied": [],
        "backups": [],
        "restart_required": False,
        "warnings": [],
        "notes": "",
    }
    data.update(extra)
    return data


def check_and_update(app_dir: str, current_version: str,
                     version_url: str = DEFAULT_VERSION_URL,
                     timeout: float = DEFAULT_TIMEOUT,
                     apply: bool = True,
                     cache_bust: bool = True) -> Dict:
    """버전 확인 → (필요 시)내려받기 → 검증 → 백업·교체. 예외를 밖으로 던지지 않는다."""
    if not version_url:
        return _result("disabled", "업데이트 주소가 설정되지 않았습니다",
                       current_version=current_version)

    # 1) version.json
    try:
        raw = http_get(version_url, timeout=timeout, max_bytes=MAX_MANIFEST_BYTES,
                       cache_bust=cache_bust)
    except UpdateError as exc:
        return _result("error", f"업데이트 확인 실패: {exc}", current_version=current_version)
    except urllib.error.HTTPError as exc:
        return _result("error", f"업데이트 서버 오류 (HTTP {exc.code})",
                       current_version=current_version)
    except (urllib.error.URLError, OSError, TimeoutError) as exc:
        return _result("offline", f"업데이트 서버에 연결할 수 없습니다 ({_short_reason(exc)})",
                       current_version=current_version)
    except Exception as exc:  # pragma: no cover - 예상 밖 예외도 앱을 멈추지 않는다
        return _result("error", f"업데이트 확인 실패: {_short_reason(exc)}",
                       current_version=current_version)

    # 2) 해석
    try:
        manifest = normalize_manifest(raw, version_url)
    except UpdateError as exc:
        return _result("invalid_manifest", str(exc), current_version=current_version)

    remote_version = manifest["version"]
    base = dict(remote_version=remote_version, current_version=current_version,
                notes=manifest.get("notes", ""))
    if not is_newer(remote_version, current_version):
        return _result("up_to_date", f"최신 버전입니다 (v{current_version})", **base)

    # 3) 내려받기 + 검증 (모두 통과해야 쓴다)
    warnings: List[str] = []
    payloads: List[dict] = []
    for item in manifest["files"]:
        name = item["name"]
        try:
            data = http_get(item["url"], timeout=timeout, max_bytes=MAX_FILE_BYTES)
        except urllib.error.HTTPError as exc:
            return _result("error", f"{name} 다운로드 실패 (HTTP {exc.code})", **base)
        except (urllib.error.URLError, OSError, TimeoutError) as exc:
            return _result("offline", f"{name} 다운로드 실패 ({_short_reason(exc)})", **base)
        except UpdateError as exc:
            return _result("error", f"{name} 다운로드 실패: {exc}", **base)
        expected = item.get("sha256")
        if expected:
            actual = sha256_hex(data)
            if actual != expected:
                return _result("verify_failed",
                               f"{name} SHA-256 불일치 — 업데이트를 취소했습니다",
                               **base)
        else:
            warnings.append(f"{name}: 서버에 sha256 이 없어 해시 검증을 건너뜀")
        try:
            verify_python_source(name, data)
        except UpdateError as exc:
            return _result("verify_failed", str(exc), **base)
        payloads.append({"name": name, "data": data})

    if not apply:
        return _result("applied", "새 버전이 있습니다", applied=[p["name"] for p in payloads],
                       restart_required=False, warnings=warnings, **base)

    # 4) 백업 + 교체
    try:
        written, backups = apply_updates(app_dir, payloads)
    except UpdateError as exc:
        return _result("error", str(exc), warnings=warnings, **base)

    return _result("updated", f"v{remote_version} 로 업데이트했습니다",
                   applied=written, backups=backups, restart_required=bool(written),
                   warnings=warnings, **base)


# ──────────────────────────────────────────────────────────────────────────────
# 재시작 (무콘솔 유지)
# ──────────────────────────────────────────────────────────────────────────────
def restart_command(app_dir: str, script_path: Optional[str] = None) -> List[str]:
    """자동 재시작에 쓸 명령. Windows 에서는 pythonw.exe 를 우선해 콘솔을 띄우지 않는다."""
    if getattr(sys, "frozen", False):
        return [sys.executable] + list(sys.argv[1:])

    exe = sys.executable or "python"
    if os.name == "nt":
        for cand in (os.path.join(os.path.dirname(exe), "pythonw.exe"),
                     os.path.join(app_dir, ".venv", "Scripts", "pythonw.exe")):
            if cand and os.path.exists(cand):
                exe = cand
                break
    script = script_path or os.path.join(app_dir, DEFAULT_MAIN_FILE)
    return [exe, script]


def spawn_restart(app_dir: str, script_path: Optional[str] = None) -> bool:
    """새 프로세스를 띄운다(성공 시 True). 부모는 곧 종료해도 된다."""
    try:
        cmd = restart_command(app_dir, script_path)
        kwargs = dict(cwd=app_dir, close_fds=True)
        if os.name == "nt":
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
            flags |= getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
            kwargs["creationflags"] = flags
        subprocess.Popen(cmd, **kwargs)
        return True
    except Exception:
        return False


def find_local_version(app_dir: str) -> Optional[str]:
    """앱 폴더의 본체에서 APP_VERSION 을 읽는다(진단용)."""
    path = os.path.join(app_dir, DEFAULT_MAIN_FILE)
    try:
        with open(path, "r", encoding="utf-8-sig", errors="ignore") as fh:
            text = fh.read(20000)
    except OSError:
        return None
    m = re.search(r'^APP_VERSION\s*=\s*["\']([^"\']+)["\']', text, re.MULTILINE)
    return m.group(1) if m else None
