"""런처: 공식 마크 런처에 '낚시 매크로 26.3' 프로필을 만들어 줌 (로더 설치 + 전용 게임 폴더 + 낚시 연결 모드).

로그인은 공식 런처가 함 (이 프로그램은 계정에 손 안 댐). 사용자는 공식 런처에서 Play 만 누르면 됨.
로더마다 게임 폴더가 따로라서 패브릭·포지·네오포지 모드가 안 섞임.
"""
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

MC_VERSION = "26.3"
LOADERS = {"fabric": "패브릭", "forge": "포지", "neoforge": "네오포지"}
FABRIC_LOADER = "0.20.1"            # 못 받아오면 이 버전
FORGE_VERSION = "26.3-66.1.11"
NEOFORGE_VERSION = "26.3.0.119"
UA = {"User-Agent": "minecraft-fishing-macro"}

HERE = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))
REPO_MODS = Path(__file__).resolve().parent.parent / "fabric_bridge"


class LauncherError(Exception):
    pass


# ---------- 위치 ----------
def mc_dir():
    return Path(os.environ.get("APPDATA", "")) / ".minecraft"


def game_dir(loader):
    return mc_dir() / "profiles" / f"fishmacro-{loader}-{MC_VERSION}"


def mods_dir(loader):
    return game_dir(loader) / "mods"


def profile_name(loader):
    return f"낚시 매크로 {MC_VERSION} ({LOADERS[loader]})"


def bundled_jar(loader):
    """exe 안에 같이 넣은 낚시 연결 모드 jar (소스로 돌릴 땐 빌드 폴더)."""
    name = {"fabric": "fishbridge-mc", "forge": "fishbridge-forge-mc", "neoforge": "fishbridge-neoforge-mc"}[loader]
    dirs = [HERE / "mods", REPO_MODS / "build" / "libs", REPO_MODS / "forge" / "build" / "libs",
            REPO_MODS / "neoforge" / "build" / "libs"]
    found = [p for d in dirs if d.is_dir() for p in d.glob(name + MC_VERSION + "-*.jar") if "sources" not in p.name]
    if not found:
        raise LauncherError(f"{LOADERS[loader]}용 낚시 연결 모드 파일이 프로그램 안에 없어")
    return max(found, key=lambda p: p.stat().st_mtime)


# ---------- 로더 설치 ----------
def _get(url, timeout=30):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read()


def find_java():
    """마크 26.3 이 쓰는 자바(공식 런처가 받아 둔 것) -> 포지·네오포지 설치기를 돌릴 때 씀."""
    comp = "java-runtime-epsilon"
    try:
        comp = json.loads((mc_dir() / "versions" / MC_VERSION / f"{MC_VERSION}.json").read_text("utf-8"))["javaVersion"]["component"]
    except Exception:
        pass
    roots = [Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Minecraft Launcher" / "runtime",
             Path(os.environ.get("LOCALAPPDATA", "")) / "Packages" / "Microsoft.4297127D64EC6_8wekyb3d8bbwe"
             / "LocalCache" / "Local" / "runtime",
             mc_dir() / "runtime"]
    for r in roots:
        exe = r / comp / "windows-x64" / comp / "bin" / "java.exe"
        if exe.is_file():
            return str(exe)
    if os.environ.get("JAVA_HOME") and (Path(os.environ["JAVA_HOME"]) / "bin" / "java.exe").is_file():
        return str(Path(os.environ["JAVA_HOME"]) / "bin" / "java.exe")
    return shutil.which("java")


def install_fabric(say):
    try:
        loaders = json.loads(_get(f"https://meta.fabricmc.net/v2/versions/loader/{MC_VERSION}"))
        ver = next(x["loader"]["version"] for x in loaders if x["loader"].get("stable"))
    except Exception:
        ver = FABRIC_LOADER
    vid = f"fabric-loader-{ver}-{MC_VERSION}"
    vdir = mc_dir() / "versions" / vid
    if not (vdir / f"{vid}.json").is_file():
        say(f"패브릭 로더 {ver} 받는 중...")
        prof = _get(f"https://meta.fabricmc.net/v2/versions/loader/{MC_VERSION}/{ver}/profile/json")
        vdir.mkdir(parents=True, exist_ok=True)
        (vdir / f"{vid}.json").write_bytes(prof)
        (vdir / f"{vid}.jar").write_bytes(b"")      # 패브릭 설치기와 같게 빈 jar (공식 런처가 찾음)
    return vid


def install_forgelike(loader, say):
    if loader == "forge":
        vid = f"{MC_VERSION}-forge-{FORGE_VERSION.split('-', 1)[1]}"
        url = (f"https://maven.minecraftforge.net/net/minecraftforge/forge/{FORGE_VERSION}/"
               f"forge-{FORGE_VERSION}-installer.jar")
        flag = "--installClient"
    else:
        vid = f"neoforge-{NEOFORGE_VERSION}"
        url = (f"https://maven.neoforged.net/releases/net/neoforged/neoforge/{NEOFORGE_VERSION}/"
               f"neoforge-{NEOFORGE_VERSION}-installer.jar")
        flag = "--install-client"
    if (mc_dir() / "versions" / vid / f"{vid}.json").is_file():
        return vid
    java = find_java()
    if not java:
        raise LauncherError("자바를 못 찾았어 -> 공식 런처에서 마크 26.3 을 한 번 켜서 자바를 받게 해줘")
    before = set(_profiles())
    say(f"{LOADERS[loader]} 설치기 받는 중... (처음 한 번만, 1~3분)")
    with tempfile.TemporaryDirectory() as tmp:
        inst = Path(tmp) / "installer.jar"
        inst.write_bytes(_get(url, timeout=120))
        say(f"{LOADERS[loader]} 설치하는 중... (마크 파일을 받아서 시간이 좀 걸려)")
        r = subprocess.run([java, "-jar", str(inst), flag, str(mc_dir())], cwd=tmp, capture_output=True,
                           text=True, encoding="utf-8", errors="replace",
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    _drop_profiles(set(_profiles()) - before)                 # 설치기가 멋대로 만든 'forge'·'NeoForge' 프로필은 지움 (우리 것만 남김)
    if not (mc_dir() / "versions" / vid / f"{vid}.json").is_file():
        tail = "\n".join((r.stdout + r.stderr).strip().splitlines()[-6:])
        raise LauncherError(f"{LOADERS[loader]} 설치 실패 (코드 {r.returncode})\n{tail}")
    return vid


# ---------- 프로필 ----------
def _profiles():
    try:
        return json.loads((mc_dir() / "launcher_profiles.json").read_text("utf-8")).get("profiles", {})
    except (OSError, ValueError):
        return {}


def _save_profiles(data):
    path = mc_dir() / "launcher_profiles.json"
    tmp = path.with_suffix(".json.fishmacro")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf-8")
    os.replace(tmp, path)


def _drop_profiles(keys):
    keys = {k for k in keys if not k.startswith("fishmacro-")}
    if not keys:
        return
    data = json.loads((mc_dir() / "launcher_profiles.json").read_text("utf-8"))
    for k in keys:
        data.get("profiles", {}).pop(k, None)
    _save_profiles(data)


def write_profile(loader, vid):
    data = json.loads((mc_dir() / "launcher_profiles.json").read_text("utf-8"))
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    key = f"fishmacro-{loader}"
    old = data.setdefault("profiles", {}).get(key, {})
    data["profiles"][key] = {**old, "name": profile_name(loader), "type": "custom", "lastVersionId": vid,
                             "gameDir": str(game_dir(loader)), "icon": old.get("icon", "Furnace"),
                             "created": old.get("created", now), "lastUsed": now}   # lastUsed = 런처에서 이 프로필이 골라져 있음
    _save_profiles(data)


def install(loader, say=print):
    """로더 설치 + 전용 폴더 + 낚시 연결 모드 + 공식 런처 프로필. 이미 된 건 건너뜀."""
    if loader not in LOADERS:
        raise LauncherError("모르는 로더: " + str(loader))
    if not (mc_dir() / "launcher_profiles.json").is_file():
        raise LauncherError("공식 마크 런처를 못 찾았어 -> 공식 런처를 한 번 켜서 로그인해 줘")
    vid = install_fabric(say) if loader == "fabric" else install_forgelike(loader, say)
    md = mods_dir(loader)
    md.mkdir(parents=True, exist_ok=True)
    jar = bundled_jar(loader)
    for old in md.glob("fishbridge*.jar"):                     # 예전 낚시 연결 모드는 새 걸로 바꿈
        if old.name != jar.name:
            old.unlink()
    shutil.copy2(jar, md / jar.name)
    for f in ("options.txt", "servers.dat"):                   # 키 설정·서버 목록은 원래 마크에서 가져옴 (처음 한 번)
        if (mc_dir() / f).is_file() and not (game_dir(loader) / f).exists():
            shutil.copy2(mc_dir() / f, game_dir(loader) / f)
    write_profile(loader, vid)
    say(f"설치 끝: 공식 런처에 '{profile_name(loader)}' 프로필을 만들었어")
    return vid


def installed(loader):
    p = mc_dir() / "launcher_profiles.json"
    try:
        prof = json.loads(p.read_text("utf-8"))["profiles"].get(f"fishmacro-{loader}")
    except Exception:
        return False
    return bool(prof) and (mc_dir() / "versions" / prof["lastVersionId"] / f"{prof['lastVersionId']}.json").is_file()


# ---------- 내 모드 ----------
def _in_maven_range(rng, ver=MC_VERSION):
    """포지식 범위 '[26.3,26.4)' '[26.3]' '26.3' 에 ver 가 들어가나. 못 읽으면 None."""
    v = _vkey(ver)
    for part in re.findall(r"[\[(][^\])]*[\])]|[^,\s\[\]()]+", rng.replace(" ", "")):
        if part[0] in "[(":
            lo, _, hi = part[1:-1].partition(",") if "," in part else (part[1:-1], "", part[1:-1])
            ok_lo = not lo or (_vkey(lo) < v or (part[0] == "[" and _vkey(lo) == v))
            ok_hi = not hi or (v < _vkey(hi) or (part[-1] == "]" and _vkey(hi) == v))
            if ok_lo and ok_hi:
                return True
        elif _vkey(part) == v or part.startswith(ver + "."):
            return True
    return False


def _vkey(s):
    return tuple(int(x) for x in re.findall(r"\d+", s)[:3]) or (0,)


def _fabric_ok(dep):
    """fabric.mod.json 의 minecraft 조건('>=26.3', '~26.3', '26.3.x', '*', 목록)에 26.3 이 맞나."""
    if isinstance(dep, list):
        return any(_fabric_ok(d) for d in dep)
    v = _vkey(MC_VERSION)
    for cond in str(dep).split():
        cond = cond.strip()
        if cond in ("*", "") or cond.startswith(MC_VERSION):
            continue
        m = re.match(r"(>=|<=|>|<|=|~|\^)?\s*([\d.x*]+)", cond)
        if not m:
            return False
        op, val = m.group(1) or "=", m.group(2).replace(".x", "").replace(".*", "")
        k = _vkey(val)
        good = {">=": v >= k, "<=": v <= k, ">": v > k, "<": v < k, "~": v[:2] == k[:2], "^": v[:1] == k[:1] and v >= k,
                "=": v[:len(k)] == k}[op]
        if not good:
            return False
    return True


def inspect_jar(path):
    """(로더 집합, 26.3 맞나: True/False/None, 이름)."""
    kinds, fits, name = set(), [], Path(path).stem
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        if "fabric.mod.json" in names:
            kinds.add("fabric")
            try:
                meta = json.loads(z.read("fabric.mod.json").decode("utf-8", "replace"), strict=False)
                name = meta.get("name") or name
                dep = (meta.get("depends") or {}).get("minecraft")
                fits.append(None if dep is None else _fabric_ok(dep))
            except ValueError:
                fits.append(None)
        for toml, kind in (("META-INF/neoforge.mods.toml", "neoforge"), ("META-INF/mods.toml", "forge")):
            if toml in names:
                kinds.add(kind)
                text = z.read(toml).decode("utf-8", "replace")
                m = re.search(r'displayName\s*=\s*"([^"]+)"', text)
                name = m.group(1) if m else name
                dm = re.search(r'modId\s*=\s*"minecraft"[^\[]*?versionRange\s*=\s*"([^"]+)"', text, re.S)
                fits.append(None if not dm else _in_maven_range(dm.group(1)))
    fit = False if fits and all(f is False for f in fits) else (True if any(fits) else None)
    return kinds, fit, name


def add_mods(loader, paths):
    """고른 jar 를 이 로더 폴더로 복사. (넣은 것, 안 넣은 것과 이유) 목록."""
    md = mods_dir(loader)
    md.mkdir(parents=True, exist_ok=True)
    added, skipped = [], []
    for p in paths:
        p = Path(p)
        try:
            kinds, fit, name = inspect_jar(p)
        except (zipfile.BadZipFile, OSError):
            skipped.append((p.name, "모드 파일(jar)이 아님"))
            continue
        if not kinds:
            skipped.append((p.name, "패브릭·포지·네오포지 모드가 아님"))
        elif loader not in kinds:
            skipped.append((p.name, f"{'·'.join(LOADERS[k] for k in sorted(kinds))}용이라 {LOADERS[loader]}에선 못 씀"))
        elif fit is False:
            skipped.append((p.name, f"마크 {MC_VERSION}용이 아님"))
        else:
            shutil.copy2(p, md / p.name)
            added.append(name if fit else f"{name} (버전 표시 없음, 안 되면 빼줘)")
    return added, skipped


def list_mods(loader):
    md = mods_dir(loader)
    return sorted(p.name for p in md.glob("*.jar") if not p.name.startswith("fishbridge")) if md.is_dir() else []


def remove_mod(loader, filename):
    p = mods_dir(loader) / Path(filename).name               # 폴더 밖은 못 지움
    if p.is_file() and not p.name.startswith("fishbridge"):
        p.unlink()


# ---------- 게임 열기 ----------
def open_launcher():
    """공식 마크 런처 열기. 열었으면 True."""
    exe = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Minecraft Launcher" / "MinecraftLauncher.exe"
    if exe.is_file():
        subprocess.Popen([str(exe)], close_fds=True)
        return True
    try:                                                       # 마이크로소프트 스토어판
        subprocess.Popen(["explorer.exe", r"shell:AppsFolder\Microsoft.4297127D64EC6_8wekyb3d8bbwe!Minecraft"], close_fds=True)
        return True
    except OSError:
        return False
