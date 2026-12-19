"""가짜 하드웨어로 moodlamp를 확인하는 테스트.  실행: python -m unittest discover -s tests
(Pi에서 돌릴 때는 앱을 먼저 끈다. 이 테스트는 진짜 grovepi 대신 가짜를 쓰지만 같은 폴더의 settings를 건드리지 않도록 임시 폴더를 씀)"""
import datetime as dt
import json
import os
import sys
import tempfile
import types
import unittest
from unittest import mock

# ───────── 가짜 grovepi (import 전에 넣어 둠) ─────────
fake = types.ModuleType("grovepi")
fake.analog, fake.digital, fake.calls = {}, {}, []
fake.analogRead = lambda pin: fake.analog.get(pin, 0)
fake.digitalRead = lambda pin: fake.digital.get(pin, 0)
fake.dht = lambda pin, kind: [24.0, 40.0]
for name in ("pinMode", "digitalWrite", "fourDigit_init", "fourDigit_brightness", "fourDigit_score",
             "fourDigit_segment", "fourDigit_off", "write_i2c_block"):
    setattr(fake, name, (lambda n: lambda *a: fake.calls.append((n, a)))(name))
sys.modules["grovepi"] = fake


class FakeBus:
    """가짜 smbus.SMBus: LCD에 쓴 바이트를 기록"""
    def __init__(self, n):
        self.writes = []

    def write_byte_data(self, addr, reg, value):
        self.writes.append((addr, reg, value))


sys.modules["smbus"] = types.SimpleNamespace(SMBus=FakeBus)
sys.modules["cv2"] = types.ModuleType("cv2")   # 카메라 영상은 테스트하지 않음 (import만 되게)

DATA = tempfile.mkdtemp()
os.environ["MOODLAMP_DATA_DIR"] = DATA
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from moodlamp import alarm, buttons, display, settings, sensors as sens, sleep, web   # noqa: E402
from moodlamp import hardware as hw, state as st                                     # noqa: E402
from moodlamp.config import LOG_FILE, SETTINGS_FILE                                   # noqa: E402

DEFAULTS = json.loads(json.dumps(st.S))


class Clock:
    """time.monotonic 대신 쓰는 시계 (테스트가 시간을 건너뜀)"""
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class Base(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        patcher = mock.patch("time.monotonic", self.clock)
        patcher.start()
        self.addCleanup(patcher.stop)
        st.S.clear()
        st.S.update(json.loads(json.dumps(DEFAULTS)))
        st.ringing, st.snooze_until, st.snooze_left, st.once_alarm = False, None, 0, False
        st.last_fired_date = st.last_ring_at = None
        st.morning_light_until = st.manual_until = st.overlay_until = 0.0
        st.lamp_rgb, st.preset_idx = (0, 0, 0), 0
        sleep.tracker.__init__()
        sens.sensors.__init__()
        fake.calls.clear()
        for f in (LOG_FILE, SETTINGS_FILE):
            if os.path.exists(f):
                os.remove(f)


# ───────── 설정 ─────────
class SettingsTest(Base):
    def test_check_rules(self):
        self.assertEqual(settings.validate({"lamp_on": True, "bright": 0.5, "sleep_min": 8})[1], {})
        bad = {"lamp_on": 1, "bright": 1.5, "sleep_min": 8.0, "hue": float("nan"), "alarm": "7:00", "alarm_days": [7]}
        updates, errors = settings.validate(bad)
        self.assertEqual(updates, {})
        self.assertEqual(set(errors), set(bad))
        self.assertEqual(settings.validate({"alarm_days": [3, 1, 1]})[0], {"alarm_days": [1, 3]})
        self.assertEqual(settings.validate({"unknown": 1}), ({}, {}))

    def test_save_and_load(self):
        st.S.update(alarm="06:30", sleep_min=9, lamp_on=True)
        settings.mark_dirty()
        self.clock.t += 3
        settings.save_if_due()
        st.S.update(alarm="07:00", sleep_min=15, lamp_on=False)
        settings.load()
        self.assertEqual((st.S["alarm"], st.S["sleep_min"], st.S["lamp_on"]), ("06:30", 9, False))  # 무드등은 꺼진 채 시작

    def test_load_calibration_and_bad_pair(self):
        with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump({"empty_level": 1.1, "lying_level": 88.3, "calib_empty": True, "calib_lying": True}, f)
        settings.load()
        self.assertFalse(settings.calib_needed())
        with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump({"empty_level": 50, "lying_level": 52, "calib_empty": True}, f)
        st.S.update(empty_level=5.0, lying_level=45.0, calib_empty=False)
        settings.load()
        self.assertEqual((st.S["empty_level"], st.S["calib_empty"]), (5.0, False))     # 말이 안 되는 보정값은 버림


# ───────── 센서 ─────────
class SensorTest(Base):
    def test_pressure_index(self):
        values = [sens.pressure_from_raw(r) for r in (0, 10, 100, 300, 500, 1023)]
        self.assertEqual(values[0], 0.0)
        self.assertEqual(values[-1], 100.0)
        self.assertEqual(values, sorted(values))                                        # 누를수록 커짐

    def test_snore_like(self):
        self.assertTrue(sens.snore_like([0, 4, 8, 12, 16, 20, 24]))
        self.assertFalse(sens.snore_like([0, 4, 8]))                                    # 너무 적음
        self.assertFalse(sens.snore_like([0, 0.7, 4, 4.6, 8, 8.8, 12, 12.5]))           # 간격이 고르지 않음

    def test_sound_floor_comes_down_even_if_app_started_during_sound(self):
        """11/27 실물: 소리가 나는 중에 앱이 켜지면 배경이 높게 잡혀 코골이를 놓쳤음 → 배경은 언제든 내려감 (마이크 dB)"""
        s = sens.Sound()
        t = 0.0
        for level in [-20] * 2 + [-60] * 20:        # 시작하자마자 큰 소리, 그다음 조용 (0.25초마다)
            s.update(level, t)
            t += 0.25
        self.assertLess(s.floor, -50)
        for beat in range(8):                       # 4초마다 1초 코골이 (배경보다 +20dB)
            for i in range(16):
                s.update(-40 if i < 4 else -60, t)
                t += 0.25
        self.assertEqual(len(s.last_minute(t)), 8)
        self.assertTrue(sens.snore_like(s.last_minute(t)))

    def test_loudness_db_and_mic_loop(self):
        import array
        quiet = array.array("h", [0] * 4000).tobytes()
        loud = array.array("h", [16384, -16384] * 2000).tobytes()          # 최대의 절반 크기
        self.assertLess(sens.loudness_db(quiet), -100)
        self.assertAlmostEqual(sens.loudness_db(loud), -6.0, delta=0.1)
        import io
        mic = types.SimpleNamespace(stdout=io.BytesIO(quiet * 3 + loud + b"x"), kill=lambda: None)
        st.S["mic_on"] = True
        with mock.patch.object(sens, "open_mic", return_value=mic),                 mock.patch.object(sens.time, "sleep", side_effect=StopIteration):
            with self.assertRaises(StopIteration):                         # 마이크 끝 → 2초 쉬려는 곳에서 멈춤
                sens.sensors.mic_loop()
        self.assertEqual(len(sens.sensors.sound.times), 1)                 # 조용 3번 뒤 큰 소리 1번 = 소리 1번

    def test_read_fast_and_slow(self):
        fake.analog.update({1: 500, 0: 512})
        sens.sensors.read_fast()
        sens.sensors.read_slow()
        self.assertAlmostEqual(sens.sensors.p, sens.pressure_from_raw(500))
        self.assertEqual((sens.sensors.light_pct, sens.sensors.temp, sens.sensors.hum), (50, 24.0, 40))
        with mock.patch.object(hw, "grove", return_value=[float("nan"), 40]):
            self.assertIsNone(hw.read_dht())


# ───────── 알람 ─────────
class AlarmTest(Base):
    def at(self, hhmm, day=27):
        h, m = map(int, hhmm.split(":"))
        return dt.datetime(2026, 11, day, h, m, 5)       # 11/27 = 금요일

    def test_rings_once_at_alarm_minute(self):
        st.S.update(alarm="07:00", snooze_count=2)
        alarm.check(self.at("06:59"))
        self.assertFalse(st.ringing)
        alarm.check(self.at("07:00"))
        self.assertTrue(st.ringing)
        self.assertEqual(st.snooze_left, 2)
        alarm.stop()
        alarm.check(self.at("07:00"))
        self.assertFalse(st.ringing)                    # 같은 날 두 번 안 울림

    def test_days(self):
        st.S.update(alarm="07:00", alarm_days=[0, 1, 2, 3])        # 월~목
        alarm.check(self.at("07:00"))
        self.assertFalse(st.ringing)                    # 금요일은 안 울림
        self.assertEqual(alarm.next_time(self.at("08:00")).weekday(), 0)
        self.assertEqual(alarm.status(self.at("08:00"))["repeat"], "월·화·수·목")
        st.S["alarm_days"] = []
        self.assertEqual(alarm.status(self.at("08:00"))["repeat"], "한 번만")

    def test_snooze_then_stop_and_once_alarm(self):
        st.S.update(alarm="07:00", snooze_count=1, snooze_min=1, alarm_days=[])
        alarm.check(self.at("07:00"))
        self.assertEqual(alarm.press_snooze(False), "snoozed")
        self.assertFalse(st.ringing)
        self.clock.t += 61
        alarm.check(self.at("07:01"))
        self.assertTrue(st.ringing)                     # 1분 뒤 다시 울림
        self.assertEqual(alarm.press_snooze(True), "keep")       # 다 썼고 누워 있으면 계속 울림
        self.assertEqual(alarm.press_snooze(False), "stopped")
        self.assertFalse(st.S["alarm_on"])              # '한 번만' 알람은 끝나면 사용이 꺼짐

    def test_press_stop_in_bed_only_snoozes(self):
        st.S["snooze_count"] = 1
        alarm.check(self.at(st.S["alarm"]))
        self.assertFalse(alarm.press_stop(must_leave_bed=True))
        self.assertIsNotNone(st.snooze_until)
        self.assertTrue(alarm.press_stop(must_leave_bed=False))
        self.assertIsNone(st.snooze_until)


# ───────── 수면 판정 ─────────
class SleepTest(Base):
    def feed(self, p, seconds, now):
        for _ in range(int(seconds * 10)):
            self.clock.t += 0.1
            sleep.tracker.feed(p, now)

    def test_lie_down_dim_sleep_and_get_up_with_alarm(self):
        night = dt.datetime(2026, 11, 27, 23, 0)
        st.S.update(empty_level=1.0, lying_level=60.0, sleep_min=8, auto_sleep=True)
        tr = sleep.tracker
        self.feed(60, 4.9, night)
        self.assertFalse(tr.in_bed)
        self.feed(60, 0.2, night)
        self.assertTrue(tr.in_bed)                      # 5초 누르면 누움
        self.assertTrue(st.S["lamp_on"])                # 밤에 누우면 무드등 켜짐
        self.feed(60, 6 * 60 + 1, night)
        self.assertGreater(tr.dim, 0)                   # 조용한 지 6분: 서서히 어둡게
        self.feed(60, 2 * 60, night)
        self.assertEqual(tr.state, "asleep")            # 8분: 잠듦
        self.assertFalse(st.S["lamp_on"])
        st.ringing, st.last_ring_at = True, self.clock.t
        self.feed(0, 2.9, night)
        self.assertTrue(tr.in_bed)
        self.feed(0, 0.2, night)                        # 3초 치우면 일어남
        self.assertFalse(st.ringing)                    # 알람 꺼짐
        self.assertGreater(st.morning_light_until, self.clock.t)    # 굿모닝 백색광
        with open(LOG_FILE, encoding="utf-8") as f:
            log = json.load(f)
        self.assertEqual(log[-1]["bed_in"], "23:00")
        self.assertGreaterEqual(log[-1]["asleep_est_min"], 8)
        self.assertEqual(log[-1]["out_count"], 1)                    # 웹 '침대 벗어남 1회'
        self.assertNotIn("sound_events", log[-1])

    def test_fall_asleep_ends_manual_hold(self):
        night = dt.datetime(2026, 11, 27, 23, 0)
        st.S.update(empty_level=1.0, lying_level=60.0, sleep_min=8, auto_sleep=True)
        self.feed(60, 5.2, night)                       # 누움
        st.S.update(lamp_on=True, bright=0.3)
        st.manual_until = self.clock.t + 30 * 60        # 웹으로 밝기를 바꿈 → 30분 멈춤
        self.feed(60, 8 * 60 + 1, night)
        self.assertEqual(sleep.tracker.state, "asleep")
        self.assertFalse(st.S["lamp_on"])               # 멈춤 중이어도 잠들면 꺼짐
        self.assertFalse(st.manual_hold_active())
        self.assertEqual(display.lamp_color(night)[1], "꺼짐 (수면 중)")

    def test_must_leave_bed(self):
        sleep.tracker.in_bed, sens.sensors.p = True, 50
        self.assertTrue(sleep.must_leave_bed())
        sens.sensors.p = None                           # 압력센서를 못 읽으면 버튼으로 끌 수 있게
        self.assertFalse(sleep.must_leave_bed())


# ───────── 무드등·화면 ─────────
class DisplayTest(Base):
    now = dt.datetime(2026, 11, 27, 12, 0)

    def test_lamp_priorities(self):
        st.S.update(lamp_on=True, hue=0.33, bright=0.5, alarm_on=False)
        rgb, mode = display.lamp_color(self.now)
        self.assertEqual((mode, display.color_name(0.33)), ("켜짐", "초록"))
        st.S["white"] = True
        self.assertEqual(len(set(display.lamp_color(self.now)[0])), 1)      # 흰색 = R·G·B 같음
        st.morning_light_until = self.clock.t + 60
        self.assertEqual(display.lamp_color(self.now)[1], "굿모닝 백색광")
        st.S.update(alarm_on=True, alarm="12:01", sunrise_min=2)
        self.assertEqual(display.lamp_color(self.now)[1], "선라이즈 (알람 전)")
        st.ringing, st.ring_started = True, self.clock.t
        self.assertEqual(display.lamp_color(self.now)[1], "알람 (깜빡임)")
        st.ringing, st.S["alarm_on"], st.morning_light_until = False, False, 0.0
        sleep.tracker.state = "asleep"
        self.assertEqual(display.lamp_color(self.now)[1], "꺼짐 (수면 중)")
        st.manual_until = self.clock.t + 60             # 직접 켜면 30분은 잠들어도 켜진 채
        self.assertEqual(display.lamp_color(self.now)[1], "켜짐")

    def test_lamp_output_and_screens(self):
        st.lamp_rgb = display.hsv(0.07, 1.0)
        out = display.lamp_output()
        self.assertEqual((out["name"], out["bright_pct"]), ("주황", 100))
        self.assertEqual(display.fnd_content(self.now), ("time", 12, 0))
        st.show_overlay("bEd ")
        self.assertEqual(display.fnd_content(self.now), ("text", "bEd "))
        sleep.tracker.state = "asleep"
        self.assertEqual(display.lcd_content(self.now)[2], (0, 0, 0))       # 잠들면 LCD 끔
        sleep.tracker.state = "awake"
        self.assertIn("In bed", display.lcd_content(self.now)[0])
        night = dt.datetime(2026, 12, 5, 3, 50)
        self.assertIn("In bed", display.lcd_content(night)[0])           # 그날 밤 처음 누움: 켬
        st.overlay_until = 0.0                                            # 버튼 안내 글자 지움
        sleep.tracker.had_slept = True                                    # 잠들었다 깨서 다시 누움
        self.assertEqual(display.lcd_content(night)[2], (0, 0, 0))       # 밤에는 LCD 끈 채
        self.assertEqual(display.fnd_content(night), ("text", "    "))
        self.assertIn("In bed", display.lcd_content(self.now)[0])        # 낮(12시)에는 켬
        st.ringing, st.ring_started = True, self.clock.t
        self.assertEqual(display.lcd_content(night)[0], "ALARM!")         # 알람은 보임

    def test_update_sends_to_hardware(self):
        st.S.update(lamp_on=True, hue=0.0, bright=1.0)
        display.update(self.now)
        self.assertIn(("write_i2c_block", ([102, 102, 0, 0],)), fake.calls)
        self.assertIn(("fourDigit_score", (5, 12, 0)), fake.calls)
        self.assertIn((0x3E, 0x40, ord("1")), hw.lcd.bus.writes)            # LCD에 "12:00 Awake" 글자를 씀
        fake.calls.clear()
        display.update(self.now)
        self.assertEqual([c for c in fake.calls if c[0] == "write_i2c_block"], [])  # 같은 색은 다시 안 보냄
        self.clock.t += 11
        display.update(self.now)
        self.assertEqual([c for c in fake.calls if c[0] == "write_i2c_block"], [])        # 시간이 지나도 같은 색이면 안 보냄


# ───────── 버튼 ─────────
class ButtonTest(Base):
    def test_short_long_and_chatter(self):
        events = []
        b = buttons.Button(2, 1.5, lambda: events.append("short"), lambda: events.append("long"))
        for t, v in [(0, 1), (0.05, 1), (0.1, 1), (0.2, 0), (0.25, 0)]:
            b.update(bool(v), t)
        for t, v in [(1, 1), (1.05, 0), (1.1, 1), (1.15, 0), (1.2, 0)]:       # 떨림 → 무시
            b.update(bool(v), t)
        for t in (2, 2.05, 3.6, 3.7):
            b.update(True, t)
        b.update(False, 4)
        b.update(False, 4.05)
        self.assertEqual(events, ["short", "long"])

    def test_actions(self):
        buttons.a_short()
        self.assertTrue(st.S["lamp_on"])
        self.assertGreater(st.manual_until, self.clock.t)
        for _ in range(6):
            buttons.b_short()
        self.assertTrue(st.S["white"])                  # 6색 다음 흰색
        buttons.b_short()
        self.assertFalse(st.S["white"])
        buttons.a_long()
        self.assertEqual(st.overlay_text, " OFF")
        st.ringing, st.snooze_left, st.S["snooze_min"] = True, 1, 5
        buttons.a_short()
        self.assertIsNotNone(st.snooze_until)           # 알람 중 짧게 = 다시 알림


# ───────── 웹 ─────────
class WebTest(Base):
    def setUp(self):
        super().setUp()
        self.client = web.app.test_client()

    def test_state_and_settings(self):
        r = self.client.get("/api/state")
        self.assertEqual(r.status_code, 200)
        self.assertIn("lamp", r.get_json()["live"])
        self.assertEqual(self.client.post("/api/state", json={"bright": 2}).status_code, 400)
        st.S["white"] = True
        self.client.post("/api/state", json={"hue": 0.6, "white": False})   # 웹 색 막대·색 버튼이 보내는 값
        self.assertFalse(st.S["white"])
        self.assertGreater(st.manual_until, self.clock.t)              # 직접 조작 → 30분 자동 멈춤
        st.last_fired_date = dt.date(2026, 11, 27)
        self.client.post("/api/state", json={"alarm": "06:00"})
        self.assertIsNone(st.last_fired_date)                          # 알람 시각을 바꾸면 오늘 다시 울릴 수 있음
        self.assertIn("수면 무드등", self.client.get("/").get_data(as_text=True))

    def test_alarm_buttons_and_calibrate(self):
        self.assertEqual(self.client.post("/api/snooze").get_json()["result"], "idle")
        st.ringing = True
        self.assertTrue(self.client.post("/api/stop").get_json()["stopped"])
        sens.sensors.p = 42.0
        with mock.patch.object(web.time, "sleep"):
            r = self.client.post("/api/calibrate", json={"which": "lying"})
        self.assertEqual((r.get_json()["lying"], st.S["calib_lying"]), (42.0, True))
        self.assertEqual(self.client.post("/api/calibrate", json={"which": "x"}).status_code, 400)


if __name__ == "__main__":
    unittest.main()
