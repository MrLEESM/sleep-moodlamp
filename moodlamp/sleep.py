"""수면 판정: 압력·카메라·소리를 1초·1분 단위로 모아 누움 → 잠듦 → 깸 → 일어남을 정하고,
그때마다 무드등·알람을 바꾸며(누움 이벤트), 하룻밤 기록을 sleep_log.json에 남긴다.

상태(tracker.state): 'empty' 침대 비어 있음 / 'awake' 누워 있음 / 'asleep' 잠듦 / 'out' 밤중에 잠깐 일어남"""

import datetime as dt
import json
import time

from . import alarm
from . import state as st
from .camera import cam
from .config import *  # noqa: F401,F403
from .sensors import sensors, snore_like
from .settings import write_json


# ───────── 누움·잠듦·일어남 때 할 일 ─────────
def on_enter_bed(now):
    """밤에 누우면 무드등 자동 켜기 (그날 밤 처음 누울 때만)"""
    if st.S["auto_sleep"] and st.in_night(now) and not tracker.had_slept:
        st.S["lamp_on"] = True


def on_fall_asleep():
    """잠들면 무드등 끄기. 버튼·웹으로 직접 조작한 뒤 30분 멈춤 중이어도 잠들면 풀고 끔 (12-04)"""
    if st.S["auto_sleep"]:
        st.manual_until = 0.0
        st.S["lamp_on"] = False


def on_leave_bed(now):
    """일어남: 알람이 울리는 중이거나 울린 지 1시간 안이면 알람을 끝내고 굿모닝 백색광 + 기록 저장"""
    ringing_or_snoozing = st.ringing or st.snooze_until is not None
    rang_recently = st.last_ring_at is not None and time.monotonic() - st.last_ring_at <= WAKE_AFTER_ALARM_MIN * 60
    if (st.S["bed_off_alarm"] and ringing_or_snoozing) or rang_recently:
        alarm.stop()
        st.morning_light_until = time.monotonic() + MORNING_LIGHT_MIN * 60
        tracker.close_session(now)


def must_leave_bed():
    """'침대에서 일어나야 꺼짐'을 지켜야 하나: 설정이 켜져 있고, 압력센서가 읽히고, 지금 누워 있음.
    (압력센서를 못 읽으면 일어나도 알 수 없으므로 버튼·웹으로 끌 수 있게 함)"""
    return bool(st.S["bed_off_alarm"] and tracker.in_bed and sensors.p is not None)


# ───────── 수면 판정 ─────────
class SleepTracker:
    def __init__(self):
        self.p = 0.0  # 마지막 압력 지수
        self.in_bed = False
        self.state = "empty"
        self.had_slept = False  # 이번 밤에 한 번이라도 잠들었나
        self.dim = 0.0  # 무드등을 얼마나 어둡게 할지 0~1 (잠들어 갈수록 1)
        self.quiet_streak = 0  # 조용한 분 연속
        self.active_streak = 0  # 깨어 있는 분 연속
        self.phone_now = False  # 이번 분에 휴대폰을 봤나
        self.session = None  # 하룻밤 기록 (누우면 시작, 일어나면 저장)
        self.in_count = self.out_count = 0  # 누움/일어남 기준을 넘은 샘플이 연속 몇 개인가
        self.out_since = None
        self.second_samples = []  # 이번 1초의 압력 샘플
        self.prev_mean = None  # 직전 1초 압력 평균
        self.moving = self.screen = self.cam_move = 0  # 이번 1분 동안 움직인 초 / 화면 빛 초 / 카메라 움직임 초
        self.second_at = self.minute_at = time.monotonic()

    def levels(self):
        """보정값으로 (누움 기준, 일어남 기준, 움직임 기준) 계산"""
        empty, lying = st.S["empty_level"], st.S["lying_level"]
        span = max(5.0, lying - empty)
        return empty + BED_IN_LEVEL * span, empty + BED_OUT_LEVEL * span, max(PRESS_MOVE_MIN, PRESS_MOVE_LEVEL * span)

    def feed(self, p, now):
        """센서 반복이 0.1초마다 부름. p = 압력 지수 (못 읽었으면 None)"""
        with st.lock:
            if p is not None:
                self.p = p
                bed_in, bed_out, _ = self.levels()
                self.in_count = self.in_count + 1 if p > bed_in else 0
                self.out_count = self.out_count + 1 if p < bed_out else 0
                if not self.in_bed and self.in_count >= ENTER_BED_SEC * SAMPLE_HZ:  # 5초 경과(in_bed)
                    self.enter_bed(now)
                elif self.in_bed and self.out_count >= LEAVE_BED_SEC * SAMPLE_HZ:  # 3초 경과(out_bed)
                    self.leave_bed(now)
                self.second_samples.append(p)
            if self.state == "out" and time.monotonic() - self.out_since > RETURN_TO_BED_MIN * 60:
                self.close_session(now)  # 20분 넘게 안 돌아옴 → 기록 저장
            mono = time.monotonic()
            if mono - self.second_at >= 1:
                self.second_at = mono
                self.end_second()
            if mono - self.minute_at >= 60:
                self.minute_at = mono
                if self.in_bed:
                    self.end_minute(now)
                self.moving = self.screen = self.cam_move = 0

    def end_second(self):
        """1초 마감: 압력이 흔들렸나, 카메라에 휴대폰 빛·움직임이 있었나"""
        samples, self.second_samples = self.second_samples, []
        if not samples or not self.in_bed:
            self.prev_mean = None
            return
        _, _, move_level = self.levels()
        mean = sum(samples) / len(samples)
        spread = (sum((x - mean) ** 2 for x in samples) / len(samples)) ** 0.5
        jump = abs(mean - self.prev_mean) if self.prev_mean is not None else 0
        if spread > move_level or jump > 2 * move_level:
            self.moving += 1
        self.prev_mean = mean
        if cam.ok and cam.screen:
            self.screen += 1
        if cam.ok and cam.move:
            self.cam_move += 1

    def end_minute(self, now):
        """1분 판정: 조용한 분 / 깨어 있는 분 → 서서히 어둡게, 잠듦, 밤중에 깸"""
        phone = self.screen >= PHONE_SEC
        quiet = self.moving <= QUIET_SEC and self.screen <= SCREEN_QUIET_SEC and self.cam_move <= CAM_QUIET_SEC
        active = self.moving >= ACTIVE_SEC or phone or self.cam_move >= CAM_ACTIVE_SEC
        self.phone_now = phone
        snore = self.state == "asleep" and snore_like(sensors.sound.last_minute())
        self.quiet_streak = self.quiet_streak + 1 if quiet else 0
        self.active_streak = self.active_streak + 1 if active else 0
        self.record_minute(now, phone, snore)

        sleep_min = st.S["sleep_min"]
        if self.state == "awake":
            fade = (self.quiet_streak - DIM_START_QUIET_MIN) / max(1, sleep_min - DIM_START_QUIET_MIN)
            self.dim = max(self.dim, min(1.0, max(0.0, fade)))  # 한 번 어두워지면 다시 밝아지지 않음
            if (phone or self.active_streak >= UNDIM_ACTIVE_MIN) and not self.had_slept:
                self.dim = 0.0  # 휴대폰 봄·확실히 깨어 있음 → 원래 밝기
            if self.quiet_streak >= sleep_min:
                self.fall_asleep(now)
        elif self.state == "asleep" and self.active_streak >= WAKE_ACTIVE_MIN:
            self.state = "awake"  # 밤중에 깸 (불은 켜지 않음)
            if self.session:
                self.session["wake_ups"] += 1
                self.session["states"][-1] = "awake"

    def fall_asleep(self, now):
        self.state, self.had_slept, self.dim = "asleep", True, 1.0
        s = self.session
        if s and not s["sleep_onset"]:
            onset = max(now - dt.timedelta(minutes=self.quiet_streak), dt.datetime.fromisoformat(s["bed_in_ts"]))
            s["sleep_onset"], s["sleep_onset_ts"] = onset.strftime("%H:%M"), onset.isoformat()
            n = min(self.quiet_streak, len(s["states"]))
            s["states"][-n:] = ["asleep"] * n  # 조용했던 분들을 '잠듦'으로 고침
        on_fall_asleep()

    def record_minute(self, now, phone, snore):
        s = self.session
        if not s:
            return
        s["minutes"].append(self.moving)
        s["states"].append("asleep" if self.state == "asleep" else "awake")
        s["phone"].append(int(phone))
        s["snore"].append(int(snore))
        light = sensors.light_state(now)
        s["light"].append(None if light is None else int(light == "room_on"))
        if len(s["minutes"]) % 5 == 1 and sensors.temp is not None:
            s["env"].append([now.strftime("%H:%M"), sensors.temp, sensors.hum])

    def enter_bed(self, now):
        self.in_bed, self.out_count, self.out_since = True, 0, None
        self.quiet_streak = self.active_streak = 0
        self.moving = self.screen = self.cam_move = 0
        self.minute_at = time.monotonic()  # 누운 때부터 1분을 셈
        if self.session is None:
            self.session = {
                "date": now.strftime("%Y-%m-%d"),
                "bed_in": now.strftime("%H:%M"),
                "bed_in_ts": now.isoformat(),
                "sleep_onset": None,
                "sleep_onset_ts": None,
                "wake_ups": 0,
                "out_count": 0,
                "out_time": None,
                "minutes": [],
                "states": [],
                "phone": [],
                "snore": [],
                "light": [],
                "env": [],
            }
            self.had_slept, self.dim = False, 0.0
        self.state = "awake"
        on_enter_bed(now)

    def leave_bed(self, now):
        self.in_bed, self.in_count, self.out_since = False, 0, time.monotonic()
        self.state, self.phone_now = ("out" if self.session else "empty"), False
        if self.session:
            self.session["out_count"] += 1
            self.session["out_time"] = now.strftime("%H:%M")
        on_leave_bed(now)

    def close_session(self, now):
        """하룻밤 기록을 요약해 sleep_log.json에 추가 (최근 30개)"""
        s = self.session
        if s and s["minutes"]:
            s["total_min"] = len(s["minutes"])
            s["asleep_est_min"] = s["states"].count("asleep")
            s["phone_min"], s["snore_min"] = sum(s["phone"]), sum(s["snore"])
            lights = [v for v in s["light"] if v is not None]
            s["light_on_min"] = sum(lights) if lights else None
            if s["sleep_onset_ts"]:
                wait = dt.datetime.fromisoformat(s["sleep_onset_ts"]) - dt.datetime.fromisoformat(s["bed_in_ts"])
                s["latency_min"] = max(0, int(wait.total_seconds() // 60))
            temps = [e[1] for e in s["env"]]
            if temps:
                s["temp"] = [round(sum(temps) / len(temps), 1), min(temps), max(temps)]
                s["hum"] = round(sum(e[2] for e in s["env"]) / len(s["env"]))
            try:
                with open(LOG_FILE, encoding="utf-8") as f:
                    log = json.load(f)
            except (FileNotFoundError, ValueError):
                log = []
            write_json(LOG_FILE, (log + [s])[-30:])
        self.session, self.state, self.had_slept, self.dim = None, "empty", False, 0.0


tracker = SleepTracker()
