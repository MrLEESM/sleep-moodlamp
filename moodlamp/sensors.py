"""센서 값 읽기: 압력(A1)은 초당 10번, 조도(A0)는 2초, 온습도(D4)는 30초마다.
소리(코골이)는 웹캠 내장 마이크를 0.25초마다 dB로 잰다 (녹음 파일 없이 크기 숫자만).
읽은 값은 sensors 객체에 들어 있고, 수면 판정(sleep.py)·웹(web.py)이 가져다 쓴다."""

import array
import math
import subprocess
import time

from . import hardware as hw
from . import state as st
from .config import *  # noqa: F401,F403

MIC_CHUNK = 16000 // 4 * 2  # 0.25초 분량 (16kHz, 16비트 = 2바이트)


def pressure_from_raw(raw):
    """압력센서 값(0~1023) → 압력 지수 0(안 누름)~100(세게 누름).
    회로: 5V ─ FSR ─ A1 ─ 470Ω ─ GND → FSR 저항 = 470 x (1023 - 값) ÷ 값, 이를 로그 눈금으로 0~100에 맞춤"""
    if raw <= 0:
        return 0.0
    if raw >= 1023:
        return 100.0
    r = PRESS_R_FIXED * (1023 - raw) / raw
    index = 100 * math.log(PRESS_R_MAX / r) / math.log(PRESS_R_MAX / PRESS_R_MIN)
    return max(0.0, min(100.0, index))


def loudness_db(data):
    """마이크 소리 조각(16비트 숫자들) → 크기(dB). 0 dB = 가장 큰 소리, 조용할수록 크게 음수"""
    samples = array.array("h", data)
    rms = math.sqrt(sum(x * x for x in samples) / len(samples))
    return 20 * math.log10(rms / 32768 + 1e-6)


def open_mic():
    """웹캠 마이크를 엶: arecord가 소리 숫자를 계속 내보냄 (파일로 저장하지 않음)"""
    return subprocess.Popen(
        ["arecord", "-D", MIC_DEVICE, "-f", "S16_LE", "-r", "16000", "-c", "1", "-t", "raw", "-q"],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)


def snore_like(times):
    """1분 동안 소리가 시작된 시각들이 코골이처럼 규칙적인가: 횟수가 6~30번이고 간격이 숨 쉬듯 고르면 True"""
    if not SNORE_MIN_COUNT <= len(times) <= SNORE_MAX_COUNT:
        return False
    gaps = [b - a for a, b in zip(times, times[1:])]
    mean = sum(gaps) / len(gaps)
    sd = (sum((g - mean) ** 2 for g in gaps) / len(gaps)) ** 0.5
    return SNORE_GAP_MIN_SEC <= mean <= SNORE_GAP_MAX_SEC and sd / mean < SNORE_GAP_EVEN


class Sound:
    """소리 크기(dB)로 '소리가 시작된 순간'을 기록.
    배경(floor)보다 MIC_LOUD_DB 크면 소리 시작, 배경 + 절반 아래로 SOUND_QUIET_SEC 있으면 끝"""

    def __init__(self):
        self.level, self.floor, self.loud = None, None, False
        self.quiet_since = None
        self.loud_since = None  # 지금 소리가 시작된 시각
        self.times = []  # 지난 60초 동안 소리가 시작된 time.monotonic()들

    def update(self, level, now=None):
        now = time.monotonic() if now is None else now
        self.level = level
        if self.floor is None:
            self.floor = level
        if level < self.floor:  # 배경이 내려가는 것은 바로 따라감
            self.floor = 0.9 * self.floor + 0.1 * level
        if not self.loud:
            if level > self.floor + MIC_LOUD_DB:
                self.loud, self.quiet_since, self.loud_since = True, None, now
                self.times = [t for t in self.times if t > now - 60] + [now]
            elif level > self.floor:  # 배경이 오르는 것은 조용할 때만 천천히
                self.floor = 0.995 * self.floor + 0.005 * level
        elif now - self.loud_since >= SOUND_MAX_SEC:  # 너무 길다 = 배경 소음이 커진 것: 지금 값을 배경으로
            self.floor, self.loud, self.quiet_since = level, False, None
        elif level < self.floor + MIC_LOUD_DB / 2:
            if self.quiet_since is None:
                self.quiet_since = now
            elif now - self.quiet_since >= SOUND_QUIET_SEC:
                self.loud = False
        else:
            self.quiet_since = None

    def last_minute(self, now=None):
        """지난 60초 동안 소리가 시작된 시각들"""
        now = time.monotonic() if now is None else now
        return [t for t in self.times if t > now - 60]


class Sensors:
    def __init__(self):
        self.press_raw = None  # 압력센서 원값 (실패하면 None)
        self.p = None  # 압력 지수 0~100 (실패하면 None)
        self.light_pct = None  # 조도 0~100%
        self.temp = self.hum = None
        self.sound = Sound()
        self._light_at = self._env_at = 0.0

    def read_fast(self):
        """초당 10번: 압력"""
        self.press_raw = hw.grove("analogRead", PRESS_PIN)
        self.p = None if self.press_raw is None else pressure_from_raw(self.press_raw)

    def read_slow(self):
        """조도는 2초, 온습도는 30초마다"""
        now = time.monotonic()
        if now - self._light_at >= LIGHT_READ_SEC:
            self._light_at = now
            raw = hw.grove("analogRead", LIGHT_PIN)
            self.light_pct = None if raw is None else round(raw / 1023 * 100)
        if now - self._env_at >= ENV_READ_SEC:
            self._env_at = now
            result = hw.read_dht()
            if result:
                self.temp, self.hum = result

    def mic_loop(self):
        """마이크 스레드: 0.25초마다 소리 크기(dB)를 Sound에 넣음. 웹에서 소리 감지를 끄면 마이크를 놓아줌"""
        while True:
            if not st.S["mic_on"]:
                self.sound = Sound()  # 소리 감지를 끄면 기록도 비움
                time.sleep(1)
                continue
            mic = open_mic()
            while st.S["mic_on"]:
                data = mic.stdout.read(MIC_CHUNK)
                if len(data) < MIC_CHUNK:  # 마이크가 빠졌거나 arecord가 멈춤
                    break
                self.sound.update(loudness_db(data))
            mic.kill()
            time.sleep(2)

    def light_state(self, now):
        """방 밝기: 'room_on'(밤인데 밝음 = 방 불) / 'day'(낮이고 밝음) / 'dark' / None(값 없음)"""
        if self.light_pct is None:
            return None
        if self.light_pct < LIGHT_ON_PCT:
            return "dark"
        return "room_on" if st.in_night(now) else "day"


sensors = Sensors()
