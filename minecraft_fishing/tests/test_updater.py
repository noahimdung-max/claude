"""업데이트·다운그레이드: 릴리즈 목록 읽기, 새 버전 고르기, 받은 파일 해시 확인 (네트워크 없이)."""
import hashlib
import io
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import updater  # noqa: E402


def rel(tag, exe=True, digest=True, draft=False, pre=False, data=b"x"):
    name = f"MinecraftFishingMacro-v{tag}.exe"
    assets = [{"name": "MacroBobber_lime_26.3.zip", "size": 10, "browser_download_url": "z"}]
    if exe:
        assets.append({"name": name, "size": len(data), "browser_download_url": f"https://x/{name}",
                       "digest": ("sha256:" + hashlib.sha256(data).hexdigest()) if digest else None})
    return {"tag_name": "v" + tag, "draft": draft, "prerelease": pre, "published_at": "2026-12-09T00:00:00Z",
            "body": "notes " + tag, "assets": assets}


class Res(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


class Releases(unittest.TestCase):
    def test_parse_sorts_newest_first_and_skips_non_exe(self):
        rs = updater.parse_releases([rel("1.9.3"), rel("1.10.0"), rel("1.11.0"), rel("1.12.0", draft=True),
                                     rel("1.13.0", pre=True), rel("1.0.0", exe=False)])
        self.assertEqual([r["version"] for r in rs], ["1.11.0", "1.10.0", "1.9.3"])
        self.assertTrue(rs[0]["has_updater"])
        self.assertFalse(rs[1]["has_updater"])                     # 1.10.0 엔 앱 안 업데이트가 없음
        self.assertEqual(len(rs[0]["sha256"]), 64)

    def test_version_numbers_compare_as_numbers(self):
        self.assertGreater(updater.vkey("1.10.0"), updater.vkey("1.9.3"))
        self.assertEqual(updater.vkey("dev"), ())

    def test_newer_than(self):
        rs = updater.parse_releases([rel("1.10.0"), rel("1.11.0")])
        self.assertEqual(updater.newer_than(rs, "1.10.0")["version"], "1.11.0")
        self.assertIsNone(updater.newer_than(rs, "1.11.0"))
        self.assertIsNone(updater.newer_than(rs, "dev"))             # 소스 실행은 업데이트 안 함


class Download(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_good_file_is_kept(self):
        data = b"new exe" * 1000
        r = updater.parse_releases([rel("1.11.0", data=data)])[0]
        p = updater.download(r, self.dir, opener=lambda req, timeout: Res(data))
        self.assertEqual(p.read_bytes(), data)
        self.assertFalse((self.dir / (r["name"] + ".part")).exists())

    def test_wrong_hash_is_thrown_away(self):
        r = updater.parse_releases([rel("1.11.0", data=b"good")])[0]
        with self.assertRaises(updater.UpdateError):
            updater.download(r, self.dir, opener=lambda req, timeout: Res(b"evil"))
        self.assertEqual(list(self.dir.iterdir()), [])

    def test_no_digest_is_refused(self):
        r = updater.parse_releases([rel("1.11.0", digest=False)])[0]
        with self.assertRaises(updater.UpdateError):
            updater.download(r, self.dir, opener=lambda req, timeout: Res(b"x"))

    def test_already_downloaded_is_reused(self):
        data = b"same"
        r = updater.parse_releases([rel("1.11.0", data=data)])[0]
        (self.dir / r["name"]).write_bytes(data)

        def boom(req, timeout):
            raise AssertionError("다시 받으면 안 됨")
        self.assertEqual(updater.download(r, self.dir, opener=boom).read_bytes(), data)


if __name__ == "__main__":
    unittest.main()
