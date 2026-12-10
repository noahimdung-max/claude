"""런처: 내 모드 검사(로더·26.3), 패브릭 설치가 공식 런처 프로필·전용 폴더를 만드는지 (인터넷 없이 가짜 응답)."""
import json
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import launcher  # noqa: E402


def jar(path, files):
    with zipfile.ZipFile(path, "w") as z:
        for n, t in files.items():
            z.writestr(n, t)
    return path


def toml(mc_range, neo=False):
    dep = "type=\"required\"" if neo else "mandatory=true"
    return (f'modLoader="javafml"\n[[mods]]\nmodId="x"\ndisplayName="X Mod"\n[[dependencies.x]]\n'
            f'    modId="minecraft"\n    {dep}\n    versionRange="{mc_range}"\n')


class Versions(unittest.TestCase):
    def test_maven_range(self):
        for r, ok in [("[26.3,26.4)", True), ("[26.3]", True), ("[26.3,)", True), ("[26.3,26.4,)", True),
                      ("[1.21.1]", False), ("[26.4,)", False), ("[26.1,26.3)", False), ("26.3", True)]:
            self.assertEqual(launcher._in_maven_range(r), ok, r)

    def test_fabric_dep(self):
        for d, ok in [("~26.3", True), (">=26.3", True), ("26.3.x", True), ("*", True), (["1.21.1", "26.3"], True),
                      (">=26.1 <26.4", True), ("1.21.x", False), (">=26.4", False), ("~1.21.4", False)]:
            self.assertEqual(launcher._fabric_ok(d), ok, d)


class Mods(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.t = Path(self.tmp.name)
        self.env = mock.patch.dict(os.environ, {"APPDATA": str(self.t / "appdata")})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_add_mods_checks_loader_and_version(self):
        fab = jar(self.t / "good-fabric.jar", {"fabric.mod.json": json.dumps({"name": "Good", "depends": {"minecraft": "~26.3"}})})
        old = jar(self.t / "old-fabric.jar", {"fabric.mod.json": json.dumps({"name": "Old", "depends": {"minecraft": "1.21.x"}})})
        frg = jar(self.t / "forge.jar", {"META-INF/mods.toml": toml("[26.3,26.4)")})
        neo = jar(self.t / "neo.jar", {"META-INF/neoforge.mods.toml": toml("[26.3]", neo=True)})
        junk = jar(self.t / "junk.jar", {"a.txt": "x"})
        added, skipped = launcher.add_mods("fabric", [fab, old, frg, neo, junk])
        self.assertEqual(added, ["Good"])
        why = dict(skipped)
        self.assertIn("26.3", why["old-fabric.jar"])
        self.assertIn("포지", why["forge.jar"])
        self.assertIn("네오포지", why["neo.jar"])
        self.assertIn("아님", why["junk.jar"])
        self.assertEqual(launcher.list_mods("fabric"), ["good-fabric.jar"])
        added, _ = launcher.add_mods("neoforge", [neo])
        self.assertEqual(added, ["X Mod"])
        launcher.remove_mod("fabric", "../../evil.jar")              # 폴더 밖은 안 건드림
        launcher.remove_mod("fabric", "good-fabric.jar")
        self.assertEqual(launcher.list_mods("fabric"), [])

    def test_install_fabric_makes_profile(self):
        mc = self.t / "appdata" / ".minecraft"
        mc.mkdir(parents=True)
        (mc / "launcher_profiles.json").write_text(json.dumps({"profiles": {"keep": {"name": "내 것"}}, "version": 3}), "utf-8")
        (mc / "options.txt").write_text("key_key.use:key.mouse.right\n", "utf-8")
        modjar = jar(self.t / "fishbridge-mc26.3-1.1.0.jar", {"fabric.mod.json": "{}"})

        def fake_get(url, timeout=30):
            if url.endswith("/26.3"):
                return json.dumps([{"loader": {"version": "0.20.1", "stable": True}}]).encode()
            return json.dumps({"id": "fabric-loader-0.20.1-26.3", "inheritsFrom": "26.3"}).encode()
        with mock.patch.object(launcher, "_get", fake_get), mock.patch.object(launcher, "bundled_jar", lambda l: modjar):
            self.assertFalse(launcher.installed("fabric"))
            vid = launcher.install("fabric", say=lambda t: None)
        self.assertEqual(vid, "fabric-loader-0.20.1-26.3")
        prof = json.loads((mc / "launcher_profiles.json").read_text("utf-8"))["profiles"]
        self.assertIn("keep", prof)                                    # 원래 프로필은 그대로
        p = prof["fishmacro-fabric"]
        self.assertEqual(p["lastVersionId"], vid)
        self.assertEqual(Path(p["gameDir"]), launcher.game_dir("fabric"))
        self.assertTrue((launcher.mods_dir("fabric") / modjar.name).is_file())
        self.assertTrue((launcher.game_dir("fabric") / "options.txt").is_file())
        self.assertTrue(launcher.installed("fabric"))

    def test_install_forge_cleans_installer_profile(self):
        mc = self.t / "appdata" / ".minecraft"
        mc.mkdir(parents=True)
        (mc / "launcher_profiles.json").write_text(json.dumps({"profiles": {"keep": {}}}), "utf-8")
        modjar = jar(self.t / "fishbridge-forge-mc26.3-1.1.0.jar", {"META-INF/mods.toml": toml("[26.3,26.4)")})
        vid = "26.3-forge-" + launcher.FORGE_VERSION.split("-", 1)[1]

        def fake_installer(cmd, **kw):                              # 진짜 설치기처럼: 버전 파일 + 자기 프로필 'forge'
            self.assertEqual(cmd[3:], ["--installClient", str(mc)])
            (mc / "versions" / vid).mkdir(parents=True)
            (mc / "versions" / vid / f"{vid}.json").write_text("{}", "utf-8")
            d = json.loads((mc / "launcher_profiles.json").read_text("utf-8"))
            d["profiles"]["forge"] = {"name": "forge"}
            (mc / "launcher_profiles.json").write_text(json.dumps(d), "utf-8")
            return mock.Mock(returncode=0, stdout="", stderr="")
        with mock.patch.object(launcher, "_get", lambda *a, **k: b"jar"),                 mock.patch.object(launcher, "find_java", lambda: "java.exe"),                 mock.patch.object(launcher, "bundled_jar", lambda l: modjar),                 mock.patch.object(launcher.subprocess, "run", fake_installer):
            self.assertEqual(launcher.install("forge", say=lambda t: None), vid)
        prof = json.loads((mc / "launcher_profiles.json").read_text("utf-8"))["profiles"]
        self.assertEqual(sorted(prof), ["fishmacro-forge", "keep"])

    def test_install_without_launcher(self):
        with self.assertRaises(launcher.LauncherError):
            launcher.install("fabric", say=lambda t: None)


if __name__ == "__main__":
    unittest.main()
