"""버튼 A(빨강, D2)·B(파랑, D3): 0.05초마다 읽어 '짧게'·'길게'를 판정하고, 눌렀을 때 할 일을 한다.

  버튼 A 짧게: 알람 중 → 다시 알림 / 굿모닝 백색광 중 → 백색광 끄기 / 평소 → 무드등 켜기·끄기
  버튼 A 길게: 알람 중 → 알람 끄기 (누워 있으면 다시 알림만, FND 'bEd') / 평소 → 자동 수면 켜기·끄기
  버튼 B 짧게: 다음 색 (6색 → 흰색)      버튼 B 길게: 밝기 단계"""

import threading
import time

from . import alarm
from . import hardware as hw
from . import state as st
from .config import *  # noqa: F401,F403
from .settings import mark_dirty
from .sleep import must_leave_bed


class Button:
    """버튼 하나. 같은 값이 2번 연속 읽혀야 눌림·뗌으로 인정 (접점 떨림 무시)"""

    def __init__(self, pin, hold_sec, on_short, on_long):
        self.pin, self.hold_sec = pin, hold_sec
        self.on_short, self.on_long = on_short, on_long
        self.pressed = False
        self.same_count = 0  # 지금 상태와 다른 값이 연속으로 읽힌 횟수
        self.pressed_at = 0.0
        self.long_done = False  # 이번 누름에서 '길게'를 이미 했나

    def update(self, reading, now):
        """digitalRead 값(1 = 눌림, 0 = 안 눌림, 실패면 None)을 넣으면 필요할 때 on_short/on_long을 부름"""
        if reading is None:
            return
        reading = reading == 1
        if reading != self.pressed:
            self.same_count += 1
            if self.same_count < 2:
                return
            self.same_count = 0
            self.pressed = reading
            if reading:  # 막 눌림
                self.pressed_at, self.long_done = now, False
            elif not self.long_done:  # 짧게 눌렀다 뗌
                self.on_short()
        else:
            self.same_count = 0
        if self.pressed and not self.long_done and now - self.pressed_at >= self.hold_sec:
            self.long_done = True
            self.on_long()


# ───────── 눌렀을 때 할 일 ─────────
def a_short():
    with st.lock:
        if st.ringing:
            if alarm.press_snooze(must_leave_bed()) == "keep":
                st.show_overlay("bEd ")  # 다시 알림을 다 씀 + 누워 있음 → 일어나야 꺼짐
        elif time.monotonic() < st.morning_light_until:
            st.morning_light_until = 0.0
            st.S["lamp_on"] = False
        else:
            st.S["lamp_on"] = not st.S["lamp_on"]
            st.manual_until = time.monotonic() + MANUAL_HOLD_MIN * 60


def a_long():
    with st.lock:
        if st.ringing or st.snooze_until:
            if not alarm.press_stop(must_leave_bed()):
                st.show_overlay("bEd ")
        else:
            st.S["auto_sleep"] = not st.S["auto_sleep"]
            st.show_overlay("AUto" if st.S["auto_sleep"] else " OFF")
            mark_dirty()


def b_short():
    with st.lock:
        st.preset_idx = (st.preset_idx + 1) % (len(COLOR_PRESETS) + 1)  # 마지막 번호 = 흰색
        if st.preset_idx == len(COLOR_PRESETS):
            st.S["white"] = True
        else:
            st.S["hue"], st.S["white"] = COLOR_PRESETS[st.preset_idx], False
        st.S["lamp_on"] = True
        st.show_overlay(f"C  {st.preset_idx + 1}")
        mark_dirty()


def b_long():
    with st.lock:
        nearest = min(range(len(BRIGHT_STEPS)), key=lambda i: abs(BRIGHT_STEPS[i] - st.S["bright"]))
        st.S["bright"] = BRIGHT_STEPS[(nearest + 1) % len(BRIGHT_STEPS)]
        st.show_overlay(f"b{round(st.S['bright'] * 100):3d}")
        mark_dirty()


button_a = Button(BUTTON_A_PIN, BUTTON_A_HOLD_SEC, a_short, a_long)
button_b = Button(BUTTON_B_PIN, BUTTON_B_HOLD_SEC, b_short, b_long)


def button_loop():
    buttons = [button_a, button_b] if BUTTON_B_ENABLED else [button_a]
    while True:
        for button in buttons:
            try:
                button.update(hw.grove("digitalRead", button.pin), time.monotonic())
            except Exception as e:
                print("버튼 처리 오류:", e)
        time.sleep(0.05)


def start():
    threading.Thread(target=button_loop, daemon=True).start()
