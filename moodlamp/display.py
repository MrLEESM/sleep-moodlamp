"""지금 상태에 맞게 무드등 색·부저·FND·LCD 내용을 정해 하드웨어로 보낸다 (main 반복이 0.2초마다 부름)."""

import colorsys
import time

from . import alarm
from . import hardware as hw
from . import state as st
from .config import *  # noqa: F401,F403
from .sensors import sensors
from .sleep import tracker


# ───────── 색 계산 ─────────
def hsv(hue, bright):
    """색상(0~1)·밝기(0~1) → LED에 보낼 (R, G, B). 전류 한계 MAX_BRIGHT를 곱함"""
    r, g, b = colorsys.hsv_to_rgb(hue % 1.0, 1.0, max(0.0, min(1.0, bright)) * MAX_BRIGHT)
    return int(r * 255), int(g * 255), int(b * 255)


def white(bright):
    n = int(255 * max(0.0, min(1.0, bright)) * MAX_BRIGHT)
    return n, n, n


# 색 이름 (색상환 각도의 끝, 이름). 웹 화면 JS에도 같은 표가 있음
COLOR_NAMES = [(15, "빨강"), (40, "주황"), (65, "노랑"), (95, "연두"), (150, "초록"), (185, "청록"),
               (200, "하늘"), (255, "파랑"), (290, "보라"), (335, "분홍"), (360, "빨강")]


def color_name(hue):
    deg = (hue % 1.0) * 360
    return next(name for end, name in COLOR_NAMES if deg < end)


# ───────── 무드등 ─────────
def beep_on():
    """알람 박자: 지금 '삐' 칸인가 (BEEP_PATTERN을 0.2초씩)"""
    step = int((time.monotonic() - st.ring_started) / 0.2) % len(BEEP_PATTERN)
    return BEEP_PATTERN[step] == "1"


def lamp_color(now):
    """우선순위대로 무드등 색과 '하는 일'을 정함 → ((R, G, B), 설명)"""
    S = st.S
    if st.ringing:
        return (hsv(ALARM_BLINK_HUE, 1.0) if beep_on() else (0, 0, 0)), "알람 (깜빡임)"
    if S["alarm_on"] and S["sunrise_min"] > 0:
        left = (alarm.next_time(now) - now).total_seconds()
        if 0 < left <= S["sunrise_min"] * 60:  # 알람 전 선라이즈: 점점 밝게
            p = 1 - left / (S["sunrise_min"] * 60)
            return hsv(SUNRISE_HUE_START + (SUNRISE_HUE_END - SUNRISE_HUE_START) * p, p), "선라이즈 (알람 전)"
    if time.monotonic() < st.morning_light_until:
        return white(MORNING_LIGHT_BRIGHT), "굿모닝 백색광"
    auto = S["auto_sleep"] and not st.manual_hold_active()
    if auto and tracker.state == "out" and st.in_night(now):
        return hsv(NIGHT_LIGHT_HUE, NIGHT_LIGHT_BRIGHT), "야간등 (밤에 일어남)"
    if auto and tracker.state == "asleep":
        return (0, 0, 0), "꺼짐 (수면 중)"
    if not S["lamp_on"]:
        return (0, 0, 0), "꺼짐"
    bright, mode = S["bright"], "켜짐"
    if auto and tracker.state == "awake" and tracker.dim > 0:
        bright, mode = bright * (1 - tracker.dim), "켜짐 (잠들기 전 어둡게 하는 중)"
    return (white(bright) if S["white"] else hsv(S["hue"], bright)), mode


def lamp_output():
    """웹 '지금 나오는 빛': 하는 일, 색 이름, 밝기 %, 견본 색"""
    rgb = st.lamp_rgb
    peak = max(rgb)
    if peak < 1:
        return {"mode": st.lamp_mode, "name": "꺼짐", "bright_pct": 0, "swatch": "#000000"}
    hue, sat, val = colorsys.rgb_to_hsv(*(c / 255 for c in rgb))
    return {"mode": st.lamp_mode, "name": "흰색" if sat < 0.2 else color_name(hue),
            "bright_pct": min(100, round(val / MAX_BRIGHT * 100)),
            "swatch": "#%02x%02x%02x" % tuple(round(c * 255 / peak) for c in rgb)}


# ───────── FND·LCD ─────────
def screens_dark(now):
    """FND·LCD를 끌 때: 잠듦, 또는 밤에 한 번 잠든 뒤 다시 누워 있음 (12-05: 다시 켜진 LCD 빛을
    카메라가 휴대폰 빛으로 착각해 다시 잠들지 못했음, 깬 사람에게도 너무 밝음). 알람 중에는 켬"""
    if st.ringing or not st.S["auto_sleep"]:
        return False
    return tracker.state == "asleep" or (tracker.state == "awake" and tracker.had_slept and st.in_night(now))


def fnd_content(now):
    """('time', 시, 분) 또는 ('text', 글자 4개)"""
    if time.monotonic() < st.overlay_until:
        return "text", st.overlay_text
    if screens_dark(now):
        return "text", "    "  # 잠들면 화면 끔
    return "time", now.hour, now.minute


def lcd_content(now):
    """LCD (1줄, 2줄, 배경색). 1줄 = 시각·상태, 2줄 = 온습도·알람"""
    if st.ringing:
        line1, rgb = "ALARM!", LCD_ALARM
    elif screens_dark(now):
        return "", "", LCD_OFF  # 잠든 사람 눈부심 방지
    elif tracker.state == "awake":
        line1, rgb = f"{now:%H:%M} In bed", LCD_IN_BED
    else:
        line1 = f"{now:%H:%M} Awake"
        rgb = LCD_NIGHT_OUT if tracker.state == "out" and st.in_night(now) else LCD_AWAKE
    temp = f"{round(sensors.temp)}C {sensors.hum}%" if sensors.temp is not None else "--C --%"
    return line1, f"{temp} A{st.S['alarm']}" if st.S["alarm_on"] else f"{temp} A off", rgb


# ───────── 한 번 그리기 ─────────
def update(now):
    with st.lock:
        rgb, mode = lamp_color(now)
        if rgb != st.lamp_rgb:
            st.lamp_changed_at = time.monotonic()
        st.lamp_rgb, st.lamp_mode = rgb, mode
        buzz = st.ringing and beep_on()
        fnd = fnd_content(now)
        lcd = lcd_content(now)
    hw.led.show(rgb)  # 하드웨어로 보내는 것은 잠금 밖에서 (버튼·웹이 기다리지 않게)
    hw.buzzer.set(buzz)
    if fnd[0] == "time":
        hw.fnd.show_time(fnd[1], fnd[2])
    else:
        hw.fnd.show_text(fnd[1])
    hw.lcd.show(*lcd)
