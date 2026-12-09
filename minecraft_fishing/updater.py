"""앱 업데이트·다운그레이드 (GitHub 릴리즈).

REPO 런처처럼: 켤 때와 켜져 있는 동안 새 버전을 확인해서 받아 두고, 낚시를 안 할 때 새 exe 로 바꿔 켬.
버전마다 exe 이름이 달라서(MinecraftFishingMacro-v1.11.0.exe) 같은 폴더에 새 exe 를 받고 그걸 켠 뒤 옛 exe 는 닫음.
옛 exe 파일은 새 exe 가 켜지고 나서 지움(설정 update_cleanup). config.json·기록은 같은 폴더라 그대로 이어짐.
받은 파일은 GitHub 이 주는 SHA-256 과 크기가 맞을 때만 씀.
"""
import hashlib
import json
import re
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

REPO = "noahimdung-max/claude"
API = f"https://api.github.com/repos/{REPO}/releases?per_page=100"
PAGE = f"https://github.com/{REPO}/releases"
EXE_RE = re.compile(r"^MinecraftFishingMacro-v(\d+(?:\.\d+)*)\.exe$")
FIRST_WITH_UPDATER = (1, 11, 0)           # 이 버전부터 앱 안에서 업데이트·다운그레이드가 됨
CHECK_EVERY = 30 * 60                     # 켜져 있는 동안 확인 간격(초)
UA = "MinecraftFishingMacro-updater"


class UpdateError(Exception):
    pass


def vkey(v):
    """'1.10.0' -> (1, 10, 0). 숫자가 아니면 ()."""
    try:
        return tuple(int(x) for x in str(v).split("."))
    except ValueError:
        return ()


def current_exe():
    """지금 실행 중인 exe (소스 실행이면 None)."""
    return Path(sys.executable) if getattr(sys, "frozen", False) else None


def parse_releases(data):
    """GitHub releases API 답 -> 새 버전부터 [{version, tag, date, url, name, size, sha256, notes, has_updater}].
    exe 가 없거나 초안·사전 릴리즈인 건 뺌."""
    out = []
    for r in data or []:
        if r.get("draft") or r.get("prerelease"):
            continue
        for a in r.get("assets") or []:
            m = EXE_RE.match(a.get("name") or "")
            if not m:
                continue
            digest = a.get("digest") or ""
            out.append({"version": m.group(1), "tag": r.get("tag_name"), "date": (r.get("published_at") or "")[:10],
                        "url": a.get("browser_download_url"), "name": a["name"], "size": int(a.get("size") or 0),
                        "sha256": digest[7:].lower() if digest.startswith("sha256:") else None,
                        "notes": (r.get("body") or "")[:4000],
                        "has_updater": vkey(m.group(1)) >= FIRST_WITH_UPDATER})
            break
    out.sort(key=lambda x: vkey(x["version"]), reverse=True)
    return out


def fetch_releases(timeout=10):
    req = urllib.request.Request(API, headers={"User-Agent": UA, "Accept": "application/vnd.github+json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as res:
            return parse_releases(json.loads(res.read().decode("utf-8")))
    except (OSError, ValueError) as e:
        raise UpdateError(f"버전 목록을 못 받았어 ({e.__class__.__name__})")


def newer_than(releases, version):
    """version 보다 새 것 중 가장 새 것 (없으면 None)."""
    cur = vkey(version)
    if not cur:
        return None
    for r in releases:
        if vkey(r["version"]) > cur:
            return r
        break                                   # 새 것부터 정렬돼 있음
    return None


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def download(rel, folder, progress=None, stop=None, opener=urllib.request.urlopen):
    """rel 의 exe 를 folder 에 받음 -> 경로. 이미 받은 게 해시까지 맞으면 그대로 씀.
    progress(받은 바이트, 전체) / stop: threading.Event (켜지면 그만 받음)."""
    if not rel.get("sha256"):
        raise UpdateError("이 버전은 GitHub 에 해시 정보가 없어서 안전하게 받을 수 없어")
    folder = Path(folder)
    dest = folder / rel["name"]
    if dest.exists() and dest.stat().st_size == rel["size"] and sha256_file(dest) == rel["sha256"]:
        return dest
    part = folder / (rel["name"] + ".part")
    h, got = hashlib.sha256(), 0
    req = urllib.request.Request(rel["url"], headers={"User-Agent": UA})
    try:
        with opener(req, timeout=30) as res, open(part, "wb") as f:
            while True:
                if stop is not None and stop.is_set():
                    raise UpdateError("받기 멈춤")
                chunk = res.read(1 << 16)
                if not chunk:
                    break
                f.write(chunk)
                h.update(chunk)
                got += len(chunk)
                if progress:
                    progress(got, rel["size"])
    except OSError as e:
        part.unlink(missing_ok=True)
        raise UpdateError(f"받다가 끊겼어 ({e.__class__.__name__})")
    except UpdateError:
        part.unlink(missing_ok=True)
        raise
    if got != rel["size"] or h.hexdigest() != rel["sha256"]:
        part.unlink(missing_ok=True)
        raise UpdateError("받은 파일이 GitHub 의 해시와 달라서 버림 (다시 시도해줘)")
    part.replace(dest)
    return dest


def launch(path):
    """새 exe 를 이 앱과 따로 켬 (이 앱이 꺼져도 안 꺼지게)."""
    flags = 0x00000008 | 0x00000200            # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    return subprocess.Popen([str(path)], cwd=str(Path(path).parent), creationflags=flags, close_fds=True)


def count_windows(title):
    """제목이 title 인 보이는 창 수 (새 exe 가 화면을 띄웠는지 보려고)."""
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    n = [0]

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            buf = ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(hwnd, buf, 256)
            if buf.value == title:
                n[0] += 1
        return True

    user32.EnumWindows(cb, 0)
    return n[0]


def wait_new_window(title, before, timeout=45.0, proc=None):
    """새 창이 뜰 때까지 기다림 (exe 하나짜리라 처음 켤 때 몇 초 풀어야 함). 떴으면 True."""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if count_windows(title) > before:
            return True
        if proc is not None and proc.poll() not in (None, 0):
            return False                        # 새 exe 가 오류로 꺼짐
        time.sleep(0.3)
    return False


def remove_later(path, tries=60, gap=1.0, on_done=None):
    """옛 exe 지우기 (옛 앱이 완전히 꺼질 때까지 잠겨 있어서 될 때까지 다시 해봄). 백그라운드."""
    def run():
        p = Path(path)
        for _ in range(tries):
            try:
                p.unlink(missing_ok=True)
                if not p.exists():
                    break
            except OSError:
                pass
            time.sleep(gap)
        if on_done:
            on_done(not p.exists())
    t = threading.Thread(target=run, daemon=True)
    t.start()
    return t
