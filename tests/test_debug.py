import os
import socket
import subprocess
import sys
import threading
import time
import unittest

os.environ.setdefault("COLUMNS", "100")
os.environ.setdefault("LINES", "40")

sys.path.insert(0, os.path.dirname(__file__))

from test_native import build_world, snapshot

from ttyengine import debug

SHAPES = ["O", "#", "##", "##\n##"]


class Sink:
    def __init__(self):
        self.frames = []

    def sendall(self, data):
        self.frames.append(data.decode("utf-8"))

    def close(self):
        pass


def attach(sc):
    dbg = debug.Debugger(sc)
    dbg._conn = Sink()
    dbg._proc = None
    sc._debugger = dbg
    return dbg


def wait_for(test, condition, seconds=5):
    end = time.time() + seconds
    while time.time() < end:
        if condition():
            return
        time.sleep(0.005)
    test.fail("timed out")


class StateTests(unittest.TestCase):
    def test_running_frames_always_run(self):
        dbg = debug.Debugger()
        self.assertTrue(dbg.frame())
        dbg.command("over")
        self.assertTrue(dbg.frame())

    def test_pause_blocks_frames_until_a_step_is_asked_for(self):
        dbg = debug.Debugger()
        dbg.command("toggle")
        self.assertTrue(dbg.paused)
        self.assertFalse(dbg.frame())
        dbg.command("over")
        self.assertTrue(dbg.frame())
        self.assertFalse(dbg.frame())
        dbg.command("toggle")
        self.assertTrue(dbg.frame())
        self.assertTrue(dbg.frame())

    def test_step_into_opens_the_gates_for_one_frame(self):
        dbg = debug.Debugger()
        dbg.command("toggle")
        dbg.command("into")
        self.assertFalse(dbg.gating)
        self.assertTrue(dbg.frame())
        self.assertTrue(dbg.gating)
        dbg.endframe()
        self.assertFalse(dbg.gating)
        self.assertTrue(dbg.paused)
        self.assertFalse(dbg.frame())

    def test_status_line(self):
        dbg = debug.Debugger()
        self.assertEqual(dbg.status(), "RUNNING")
        dbg.command("toggle")
        self.assertEqual(dbg.status(), "PAUSED")
        dbg.gating, dbg.where = True, "physics 1/2 obj"
        self.assertEqual(dbg.status(), "STOPPED AT physics 1/2 obj")

    def test_keys_are_mapped(self):
        dbg = debug.Debugger()
        dbg._conn = Sink()
        calls = []
        dbg.command = calls.append
        sock_a, sock_b = socket.socketpair()
        sock_a.settimeout(0.5)
        dbg._conn = sock_a
        thread = threading.Thread(target=dbg._listen, args=(sock_a,), daemon=True)
        thread.start()
        sock_b.sendall(b"pNSoq?")
        wait_for(self, lambda: len(calls) == 5)
        self.assertEqual(calls, ["toggle", "over", "into", "out", "close"])
        dbg._conn = None
        thread.join(2)
        sock_a.close()
        sock_b.close()


class SceneTests(unittest.TestCase):
    def run_ticks(self, native, ticks, mode=None):
        sc = build_world(5, 16, SHAPES, native, False)
        if mode is not None:
            attach(sc).paused = True
        for _ in range(ticks):
            if mode is None:
                sc.tick(True)
            else:
                mode(sc)
        return sc

    def test_step_over_runs_exactly_one_tick(self):
        def over(sc):
            self.assertFalse(sc.debugger.frame())
            sc.debugger.command("over")
            self.assertTrue(sc.debugger.frame())
            sc.tick(True)
        stepped = self.run_ticks(True, 6, over)
        plain = self.run_ticks(True, 6)
        self.assertEqual(snapshot(stepped), snapshot(plain))
        self.assertEqual(stepped._ticks, plain._ticks)

    def test_paused_scene_does_not_advance(self):
        sc = build_world(5, 8, SHAPES, True, False)
        attach(sc).paused = True
        before = snapshot(sc)
        for _ in range(5):
            if sc.debugger.frame():
                sc.tick(True)
        self.assertEqual(snapshot(sc), before)
        self.assertEqual(sc._ticks, 0)

    def stepping(self, native, presses):
        sc = build_world(5, 16, SHAPES, native, False)
        dbg = attach(sc)
        dbg.paused = True
        dbg.command("into")
        self.assertTrue(sc.debugger.frame())
        thread = threading.Thread(target=lambda: sc.tick(True), daemon=True)
        thread.start()
        labels = []
        for press in presses:
            wait_for(self, lambda: dbg._command is None and dbg.where is not None and dbg.where not in labels[-1:])
            labels.append(dbg.where)
            dbg.command(press)
        thread.join(10)
        self.assertFalse(thread.is_alive())
        return sc, dbg, labels

    def test_step_into_stops_at_every_body_and_matches_a_normal_tick(self):
        sc, dbg, labels = self.stepping(True, ["into", "into", "into", "out"])
        self.assertTrue(labels[0].startswith("physics 1/"), labels)
        self.assertTrue(labels[1].startswith("physics 2/"), labels)
        self.assertTrue(labels[2].startswith("physics 3/"), labels)
        self.assertTrue(labels[3].startswith("physics 4/"), labels)
        plain = self.run_ticks(True, 1)
        self.assertEqual(snapshot(sc), snapshot(plain))
        self.assertTrue(dbg.paused)
        self.assertFalse(dbg.gating)
        self.assertIsNone(dbg.where)
        self.assertEqual(sc._ticks, 1)

    def test_step_into_matches_pure_python_too(self):
        sc, _, _ = self.stepping(False, ["out"])
        self.assertEqual(snapshot(sc), snapshot(self.run_ticks(False, 1)))

    def test_every_body_and_joint_is_a_stop(self):
        sc = build_world(5, 6, SHAPES, True, False)
        dbg = attach(sc)
        dbg.paused = True
        dbg.command("into")
        sc.debugger.frame()
        thread = threading.Thread(target=lambda: sc.tick(True), daemon=True)
        thread.start()
        seen = []
        end = time.time() + 20
        while thread.is_alive() and time.time() < end:
            if dbg.where is not None and dbg.where not in seen[-1:] and dbg._command is None:
                seen.append(dbg.where)
                dbg.command("into")
            time.sleep(0.002)
        thread.join(5)
        self.assertFalse(thread.is_alive())
        bodies = [o for o in sc.objs if getattr(o, "physics", None) is not None and o.physics.dynamic]
        self.assertEqual(len([w for w in seen if w.startswith("physics")]), len(bodies))

    def test_resume_while_stopped_finishes_the_tick_and_runs_on(self):
        sc = build_world(5, 8, SHAPES, True, False)
        dbg = attach(sc)
        dbg.paused = True
        dbg.command("into")
        sc.debugger.frame()
        thread = threading.Thread(target=lambda: sc.tick(True), daemon=True)
        thread.start()
        wait_for(self, lambda: dbg.where is not None)
        dbg.command("toggle")
        thread.join(10)
        self.assertFalse(thread.is_alive())
        self.assertFalse(dbg.paused)
        self.assertTrue(sc.debugger.frame())

    def test_closing_releases_a_stopped_tick(self):
        sc = build_world(5, 8, SHAPES, True, False)
        dbg = attach(sc)
        dbg.paused = True
        dbg.command("into")
        sc.debugger.frame()
        thread = threading.Thread(target=lambda: sc.tick(True), daemon=True)
        thread.start()
        wait_for(self, lambda: dbg.where is not None)
        dbg.close()
        thread.join(10)
        self.assertFalse(thread.is_alive())

    def test_normal_ticks_are_unaffected_by_an_attached_running_debugger(self):
        sc = build_world(5, 16, SHAPES, True, False)
        attach(sc)
        for _ in range(5):
            self.assertTrue(sc.debugger.frame())
            sc.tick(True)
        self.assertEqual(snapshot(sc), snapshot(self.run_ticks(True, 5)))

    def test_dinfo_reaches_the_window(self):
        sc = build_world(5, 4, SHAPES, True, False)
        dbg = attach(sc)
        sc.debugger.info = {"fps": 31}
        self.assertIn("fps: 31", dbg._conn.frames[-1])
        self.assertIn("RUNNING", dbg._conn.frames[-1])


class SessionTests(unittest.TestCase):
    def make(self):
        from ttyengine.launcher import Session
        session = Session(sound=False, inp=False)
        return session, session.World()

    def test_session_debug_is_the_scenes_debugger(self):
        session, world = self.make()
        self.assertIsNone(session._debug)
        dbg = attach(world.scene)
        self.assertIs(session._debug, dbg)
        session.dinfo = {"a": 1}
        self.assertIn("a: 1", dbg._conn.frames[-1])
        self.assertEqual(world.scene.debugger.info, {"a": 1})
        session.undebug()
        self.assertIsNone(session._debug)

    def test_frozen_frames_skip_the_world_and_forget_catch_up_debt(self):
        session, world = self.make()
        dbg = attach(world.scene)
        dbg.paused = True
        world._frame_t = 123.0
        self.assertEqual(session._debug_gate([world]), [])
        self.assertIsNone(world._frame_t)
        dbg.command("over")
        self.assertEqual(session._debug_gate([world]), [world])
        self.assertEqual(session._debug_gate([world]), [])
        self.assertEqual(session._debug_gate([]), [])

    def open_debug(self, session):
        import re
        clients = []

        def fake_console(script):
            port = int(re.search(r'connect\(\("127.0.0.1", (\d+)\)\)', script).group(1))
            clients.append(socket.create_connection(("127.0.0.1", port)))
            return type("Proc", (), {"kill": lambda self: None})()

        original = debug.spawn_console
        debug.spawn_console = fake_console
        try:
            self.assertTrue(session.debug())
        finally:
            debug.spawn_console = original
        self.addCleanup(lambda: [c.close() for c in clients])
        self.addCleanup(session.undebug)
        return session._debug

    class Mixer:
        def __init__(self, paused=False):
            self.paused = paused
            self.log = []

        def pause(self):
            self.paused = True
            self.log.append("pause")

        def resume(self):
            self.paused = False
            self.log.append("resume")

    class Handle:
        def start(self, scene):
            pass

    def test_pausing_holds_every_handle_clock_and_every_sound_of_every_session(self):
        from ttyengine.launcher import Session, Simulation
        s1, s2 = Session(sound=False, inp=False), Session(sound=False, inp=False)
        sim = Simulation(s1, s2)
        h1 = s1.World().launch(self.Handle)
        h2 = s2.World().launch(self.Handle)
        s1.sound, s2.sound = self.Mixer(), self.Mixer(paused=True)
        dbg = self.open_debug(s1)
        dbg.command("toggle")
        self.assertEqual((h1._holds, h2._holds), (1, 1))
        self.assertEqual((s1.sound.paused, s2.sound.paused), (True, True))
        dbg.command("over")
        self.assertEqual((h1._holds, h2._holds), (1, 1))
        dbg.command("toggle")
        self.assertEqual((h1._holds, h2._holds), (0, 0))
        self.assertEqual((s1.sound.paused, s2.sound.paused), (False, True))
        self.assertEqual(s2.sound.log, ["pause"])

    def test_closing_the_window_while_paused_releases_everything(self):
        session, world = self.make()
        handle = world.launch(self.Handle)
        session.sound = self.Mixer()
        dbg = self.open_debug(session)
        dbg.command("toggle")
        self.assertEqual(handle._holds, 1)
        session.undebug()
        self.assertEqual(handle._holds, 0)
        self.assertFalse(session.sound.paused)

    def test_a_clock_does_not_run_while_paused(self):
        session, world = self.make()
        handle = world.launch(self.Handle)
        dbg = self.open_debug(session)
        dbg.command("toggle")
        before = handle._now()
        time.sleep(0.05)
        self.assertEqual(handle._now(), before)
        dbg.command("toggle")
        self.assertGreater(handle._now(), before)

    def test_runs_normally_without_a_debugger(self):
        session, world = self.make()
        self.assertEqual(session._debug_gate([world]), [world])

    def test_errors_go_to_the_debug_window(self):
        session, world = self.make()
        dbg = attach(world.scene)
        try:
            raise ValueError("boom in the simulation")
        except ValueError:
            session._debug_trace()
        self.assertTrue(dbg.hold)
        self.assertIn("boom in the simulation", dbg._conn.frames[-1])
        self.assertIn("\x1b]777;hold", dbg._conn.frames[-1])
        dbg._conn = None


@unittest.skipIf(sys.platform == "win32", "needs a pseudo terminal")
class WindowTests(unittest.TestCase):
    def setUp(self):
        import pty
        self.server = socket.socket()
        self.server.bind(("127.0.0.1", 0))
        self.server.listen(1)
        self.master, slave = pty.openpty()
        script = debug.receiver_script(self.server.getsockname()[1])
        self.proc = subprocess.Popen([sys.executable, "-c", script], stdin=slave, stdout=slave, stderr=slave, close_fds=True)
        os.close(slave)
        self.server.settimeout(10)
        self.conn, _ = self.server.accept()
        self.conn.settimeout(0.2)
        self.screen = b""

    def tearDown(self):
        self.proc.kill()
        self.proc.wait()
        os.close(self.master)
        self.conn.close()
        self.server.close()

    def drain(self):
        import select
        while select.select([self.master], [], [], 0.05)[0]:
            try:
                data = os.read(self.master, 65536)
            except OSError:
                break
            if not data:
                break
            self.screen += data

    def wait_screen(self, text, seconds=10):
        end = time.time() + seconds
        while time.time() < end:
            self.drain()
            if text in self.screen:
                return
        self.fail("%r not shown: %r" % (text, self.screen[-300:]))

    def test_menu_status_and_frame_are_drawn_and_markers_hidden(self):
        dbg = debug.Debugger()
        dbg._conn = self.conn
        dbg.info = {"hello": "world"}
        dbg.paused = True
        dbg.push()
        self.wait_screen(b"hello: world")
        self.wait_screen(b"[p] pause/resume")
        self.wait_screen(b"PAUSED")
        self.assertNotIn(b"777;status", self.screen)
        dbg._conn = None

    def test_split_markers_are_reassembled(self):
        frame = (debug.format_dinfo("abc") + debug.ansi.osc(debug.STATUS_PREFIX + "SPLIT STATUS")).encode()
        cut = frame.index(b"777") + 3
        self.conn.sendall(frame[:cut])
        time.sleep(0.2)
        self.conn.sendall(frame[cut:])
        self.wait_screen(b"SPLIT STATUS")
        self.assertNotIn(b"status;SPLIT", self.screen)

    def test_keys_typed_in_the_window_reach_the_engine(self):
        self.conn.sendall(debug.format_dinfo("x").encode())
        self.wait_screen(b"[p] pause/resume")
        time.sleep(1.0)
        got = b""
        end = time.time() + 10
        sent = 0
        while len(got) < 3 and time.time() < end:
            if sent < 6:
                os.write(self.master, b"nso"[sent % 3:sent % 3 + 1])
                sent += 1
            try:
                got += self.conn.recv(16)
            except socket.timeout:
                pass
            self.drain()
        self.assertTrue(set(got) <= set(b"nso"), got)
        self.assertGreaterEqual(len(got), 3, (got, self.screen[-300:]))


if __name__ == "__main__":
    unittest.main()
