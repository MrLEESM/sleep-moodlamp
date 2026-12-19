"""실행 중 공유 상태.
S = 웹에서 바꾸는 설정 (settings.json에 저장됨). 아래 변수들 = 실행 중에만 쓰는 값.
여러 스레드가 함께 쓰므로 값을 바꿀 때는 `with lock:` 안에서 바꾼다."""

import threading
import time

from .config import SNOOZE_COUNT, SNOOZE_MIN


lock = threading.RLock()  # S와 아래 값을 바꿀 때 잡는 잠금 하나 (같은 스레드가 다시 잡아도 됨)
START_TIME = time.monotonic()  # 앱을 켠 시각 (카메라 사진 허용 시간 계산용)

S = {
    # 무드등
    "lamp_on": False, "hue": 0.07, "bright": 0.6, "white": False,
    # 알람
    "alarm": "07:00", "alarm_on": True, "alarm_days": [0, 1, 2, 3, 4, 5, 6],  # 요일 0=월 … 6=일, 비우면 '한 번만'
    "sunrise_min": 10, "snooze_min": SNOOZE_MIN, "snooze_count": SNOOZE_COUNT,
    "bed_off_alarm": True,  # 침대에서 일어나야 알람이 꺼짐
    # 수면 자동
    "auto_sleep": True, "night_start": "21:00", "night_end": "06:00", "sleep_min": 15,
    # 사생활 스위치
    "cam_on": True, "mic_on": True,
    # 압력 보정 (웹에서 측정)
    "empty_level": 5.0, "lying_level": 45.0, "calib_empty": False, "calib_lying": False,
}

# 알람
ringing = False  # 지금 울리는 중
ring_started = 0.0  # 울리기 시작한 time.monotonic() (깜빡임·삐 박자 기준)
snooze_until = None  # 다시 알림이 울릴 time.monotonic() (없으면 None)
snooze_left = 0  # 이번 알람에서 남은 다시 알림 횟수
once_alarm = False  # '한 번만' 알람이 울리는 중 (끝나면 알람 사용을 끔)
last_fired_date = None  # 마지막으로 정시 알람이 울린 날짜 (같은 날 두 번 안 울리게)
last_ring_at = None  # 마지막으로 울린 time.monotonic() (일어남 → 백색광 판단)

# 무드등·화면
morning_light_until = 0.0  # 굿모닝 백색광이 꺼질 time.monotonic()
manual_until = 0.0  # 직접 조작 뒤 자동 어둡게·끄기를 멈추는 끝 시각
overlay_text, overlay_until = "", 0.0  # FND에 잠깐 띄우는 글자
preset_idx = 0  # 버튼 B로 고른 색 번호 (6 = 흰색)
lamp_rgb = (0, 0, 0)  # 지금 LED로 내보내는 색
lamp_changed_at = 0.0  # 무드등 색이 마지막으로 바뀐 시각 (카메라가 착각하지 않게)
lamp_mode = "꺼짐"  # 무드등이 지금 하는 일 (웹 표시용)


def in_night(now):
    """지금이 밤 시간대(night_start ~ night_end)인가. 자정을 넘는 구간도 됨
    ('21:00'처럼 두 자리로 맞춘 글자는 크기 비교가 시각 비교와 같음)"""
    cur, start, end = now.strftime("%H:%M"), S["night_start"], S["night_end"]
    return (start <= cur or cur < end) if start > end else (start <= cur < end)


def show_overlay(text, sec=2.0):
    """FND에 글자 4개를 잠깐(sec초) 띄움. 예: 'AUto', 'bEd ', 'C  3'"""
    global overlay_text, overlay_until
    overlay_text, overlay_until = text, time.monotonic() + sec


def manual_hold_active():
    """버튼·웹으로 무드등을 직접 바꾼 뒤 MANUAL_HOLD_MIN분이 안 지났나"""
    return time.monotonic() < manual_until
