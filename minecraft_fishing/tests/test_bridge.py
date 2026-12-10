"""낚시 연결 모드(fishbridge): 가짜 모드 서버로 매크로가 모드를 쓰는지, 끊기면 예전 방식으로 돌아가는지.
(진짜 모드는 개발용 마크 26.3 에서 따로 확인: 마크가 뒤에 있어도 웅크리기·던지기·인벤 정보 됨)"""
import json
import socket
import socketserver
import threading
import time
import unittest

import fakes
import bridge


class FakeMod(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self):
        self.got = []
        self.sneaking = False
        self.bites = None                    # None = 예전 모드(bite 모름), 아니면 [(찌 있음, 물었음), ...] 차례로 (마지막 값 유지)
        self.hook = None                     # True/False 면 진짜 게임처럼: use 마다 찌가 던져졌다 감겼다 함
        super().__init__(("127.0.0.1", 0), Handler)
        self.port = self.server_address[1]
        threading.Thread(target=self.serve_forever, daemon=True).start()


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        for raw in self.rfile:
            line = raw.decode().strip()
            srv = self.server
            srv.got.append(line)
            if line == "ping":
                ans = {"ok": True, "mod": "fishbridge", "ver": "1.0.0", "mc": "26.3"}
            elif line.startswith("sneak"):
                srv.sneaking = line.endswith("1")
                ans = {"ok": True}
            elif line.startswith("inv"):
                ans = {"ok": True, "empty": 30, "map": [True] * 30 + [False] * 6, "sel": 1, "dur": [53, 64]}
            elif line == "use" and srv.hook is not None:
                srv.hook = not srv.hook
                ans = {"ok": True}
            elif line == "bite" and srv.hook is not None:
                ans = {"ok": True, "bobber": srv.hook, "biting": False}
            elif line == "bite":
                if srv.bites is None:
                    ans = {"ok": False, "err": "모르는 명령: bite"}
                else:
                    b, k = srv.bites[0] if len(srv.bites) == 1 else srv.bites.pop(0)
                    ans = {"ok": True, "bobber": b, "biting": k}
            elif line == "state":
                ans = {"ok": True, "focused": False, "screen": None, "paused": False, "inWorld": True}
            else:
                ans = {"ok": True}
            self.wfile.write((json.dumps(ans) + "\n").encode())


def bridged_macro(bites=None, **over):
    sc = fakes.Scene()
    m = fakes.make_macro(sc, background=True, **over)
    m.bg_mode = True
    srv = FakeMod()
    srv.bites = bites
    m.bridge = bridge.Bridge(srv.port)
    m.bridge.connect()
    m.said = []
    m.out = m.said.append
    return m, srv


class UsesMod(unittest.TestCase):
    def setUp(self):
        fakes.EVENTS.clear()

    def test_click_and_shift_go_to_mod(self):
        m, srv = bridged_macro()
        m.right_click()
        m.set_shift(True)
        time.sleep(0.05)
        self.assertTrue(srv.sneaking)
        m.set_shift(False)
        time.sleep(0.05)
        self.assertFalse(srv.sneaking)
        self.assertIn("use", srv.got)
        names = [e[0] for e in fakes.EVENTS]                 # 진짜 입력·창 메시지는 안 씀
        self.assertNotIn("mouseDown", names)
        self.assertNotIn("keyDown", names)
        self.assertFalse(any(n.startswith("win.post") for n in names))
        m.bridge.close()

    def test_sneak_kept_alive_while_held(self):
        m, srv = bridged_macro()
        m.set_shift(True)
        time.sleep(1.2)                                       # 0.5초마다 다시 알림 (모드는 1.5초 소식 없으면 뗌)
        self.assertGreaterEqual(srv.got.count("sneak 1"), 3)
        m.set_shift(False)
        m.bridge.close()

    def test_inventory_from_mod(self):
        m, srv = bridged_macro(exact_durability=True)
        m.inventory_check()
        self.assertEqual(m.inv_empty, 30)
        self.assertEqual(len(m.inv_map), 36)
        self.assertEqual(m.exact["cur"], 53)
        self.assertNotIn("press e", srv.got)                  # 인벤을 열지 않음
        m.bridge.close()

    def test_falls_back_when_mod_dies(self):
        m, srv = bridged_macro()
        srv.shutdown()
        srv.server_close()
        m.bridge.sock.shutdown(socket.SHUT_RDWR)              # 마크가 꺼짐
        fakes.sys.modules["winapi"].is_foreground = lambda h: False
        try:
            m.right_click()
            m.set_shift(True)
            names = [e[0] for e in fakes.EVENTS]
            self.assertIn("win.post_right_click", names)      # 예전 방식(창 메시지)으로
            self.assertIn("win.post_shift", names)
            self.assertIsNone(m.bridge)
            self.assertTrue(any("연결이 끊겼" in s for s in m.said))
            m.set_shift(False)
            self.assertEqual(fakes.EVENTS[-1][0], "win.post_shift")   # 같은 방식으로 뗌
        finally:
            fakes.sys.modules["winapi"].is_foreground = lambda h: True

    def test_bite_from_mod_needs_no_regions(self):
        seq = [(False, False)] * 3 + [(True, False)] * 5 + [(True, True)]
        m, srv = bridged_macro(bites=seq, bite_mode="both", bobber_roi=None, subtitle_roi=None)
        self.assertIsNone(m.missing_setup())                  # 찌·자막 지정 없어도 시작 가능
        m.screen.grab = lambda *a: self.fail("화면을 보면 안 됨")
        self.assertTrue(m.wait_bite())
        self.assertTrue(any("입질! (모드" in s for s in m.said))
        m.bridge.close()

    def test_mod_bobber_gone_recasts(self):
        m, srv = bridged_macro(bites=[(True, False)] * 3 + [(False, False)], bobber_roi=None)
        self.assertFalse(m.wait_bite())
        self.assertTrue(any("찌가 물에 없음" in s for s in m.said))
        m.bridge.close()

    def test_cycle_keeps_cast_and_reel_in_step(self):
        """멈출 때 찌가 물에 남아 있으면, 다시 시작해서 '던지기'를 누르는 순간 감겨 버려서
        던지기·감기가 계속 엇갈렸음 (v1.12.0 실제 로그: 1초마다 '찌가 물에 없음' 5번 -> 정지)."""
        m, srv = bridged_macro(bites=[], bobber_roi=None, bite_timeout_sec=0.4, recast_delay_sec=0)
        srv.hook = True                                       # 지난번에 던진 찌가 아직 물에 있음
        m.bg_upkeep = m.recover = m.watch_fps = lambda: None
        m.durability_ok = lambda: True
        m.inv_due = False
        m.cycle()                                             # 안 던지고 기다림 -> 시간초과 -> 감기
        self.assertTrue(any("이미 물에" in t for t in m.said))
        self.assertEqual(srv.got.count("use"), 1)
        self.assertFalse(srv.hook)
        srv.hook = None                                       # 던졌는데 찌가 사라짐(끊김) -> 감기 누르면 다시 던져짐
        srv.bites = [(False, False)] * 2 + [(True, False)] * 3 + [(False, False)]
        srv.hook = None
        m.cycle()
        self.assertEqual(srv.got.count("use"), 2)             # 던지기 한 번만 (없는 찌를 '회수'하지 않음)
        m.bridge.close()

    def test_old_mod_still_needs_regions(self):
        m, srv = bridged_macro(bites=None, bite_mode="both", bobber_roi=None, subtitle_roi=None)
        self.assertIn("지정해야", m.missing_setup())
        self.assertIsNotNone(m.bridge)                        # 연결은 그대로 (입력·인벤엔 계속 씀)
        m.bridge.close()

    def test_no_mod_running(self):
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()                                             # 아무도 안 듣는 포트
        self.assertIsNone(bridge.try_connect(port))


if __name__ == "__main__":
    unittest.main()
