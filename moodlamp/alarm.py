"""알람: 정해진 시각에 울리기, 다시 알림(스누즈), 끄기, 요일 반복·한 번만.
소리·깜빡임은 display.py가 st.ringing을 보고 낸다. 상태를 바꾸는 함수는 모두 st.lock 안에서 실행된다."""

import datetime as dt
import time

from . import state as st
from .settings import mark_dirty


DAY_NAMES = "월화수목금토일"


def check(now):
    """main 반복이 0.2초마다 부름: 다시 알림 시각이 됐거나 알람 시각이 되면 울림"""
    with st.lock:
        S = st.S
        if not S["alarm_on"]:
            st.snooze_until = None
            return
        if st.snooze_until is not None:  # 다시 알림
            if time.monotonic() >= st.snooze_until:
                st.snooze_until = None
                start()
            return
        if st.ringing or st.last_fired_date == now.date():
            return
        if now.strftime("%H:%M") == S["alarm"] and due_on(now.date()):
            st.last_fired_date = now.date()
            st.snooze_left = S["snooze_count"]  # 새 알람: 다시 알림 횟수 채우기
            st.once_alarm = not S["alarm_days"]  # 요일이 없으면 '한 번만'
            start()


def start():
    with st.lock:
        if not st.ringing:
            st.ringing = True
            st.ring_started = st.last_ring_at = time.monotonic()


def stop(snooze=False):
    """울림을 멈춤. snooze=True이고 남은 횟수가 있으면 snooze_min분 뒤 다시 울림(True 돌려줌).
    아니면 이번 알람을 끝냄('한 번만' 알람이면 알람 사용을 끔)"""
    with st.lock:
        st.ringing = False
        if snooze and st.snooze_left > 0:
            st.snooze_left -= 1
            st.snooze_until = time.monotonic() + st.S["snooze_min"] * 60
            return True
        st.snooze_until = None
        if st.once_alarm:
            st.once_alarm = False
            st.S["alarm_on"] = False
            mark_dirty()
        return False


def press_snooze(must_leave_bed):
    """[다시 알림] (버튼 A 짧게·웹): 횟수가 남았으면 다시 알림, 다 썼으면 끝냄.
    단 '침대에서 일어나야 꺼짐'인데 누워 있으면 계속 울림.
    돌려줌: 'snoozed' / 'stopped' / 'keep'(계속 울림) / 'idle'(울리는 중 아님)"""
    with st.lock:
        if not st.ringing:
            return "idle"
        if st.snooze_left > 0:
            stop(snooze=True)
            return "snoozed"
        if must_leave_bed:
            return "keep"
        stop()
        return "stopped"


def press_stop(must_leave_bed):
    """[알람 끄기] (버튼 A 길게·웹): 끔. 단 일어나야 꺼지는데 누워 있으면 다시 알림만(남았으면). 꺼졌으면 True"""
    with st.lock:
        if not (st.ringing or st.snooze_until):
            return True
        if must_leave_bed:
            if st.ringing and st.snooze_left > 0:
                stop(snooze=True)
            return False
        stop()
        return True


def due_on(day):
    """그 날짜가 알람 요일인가 ('한 번만'이면 아무 날이나)"""
    days = st.S["alarm_days"]
    return not days or day.weekday() in days


def next_time(now):
    """다음 알람 시각 (고른 요일 중 가장 가까운 날). 지난 1분 안이면 지금 울리는 알람으로 봄"""
    h, m = map(int, st.S["alarm"].split(":"))
    t = now.replace(hour=h, minute=m, second=0, microsecond=0)
    if t <= now - dt.timedelta(minutes=1):
        t += dt.timedelta(days=1)
    for _ in range(7):
        if due_on(t.date()):
            break
        t += dt.timedelta(days=1)
    return t


def status(now):
    """웹 화면용: 울림·다시 알림 시각·남은 횟수·다음 알람"""
    with st.lock:
        snooze_at = None
        if st.snooze_until is not None:
            left = max(0, st.snooze_until - time.monotonic())
            snooze_at = (now + dt.timedelta(seconds=left)).strftime("%H:%M")
        nxt = next_time(now) if st.S["alarm_on"] else None
        return {
            "ringing": st.ringing,
            "snooze_at": snooze_at,
            "snooze_left": st.snooze_left,
            "next": None if nxt is None else f"{nxt.month}/{nxt.day}({DAY_NAMES[nxt.weekday()]}) {nxt:%H:%M}",
            "repeat": "·".join(DAY_NAMES[d] for d in st.S["alarm_days"]) or "한 번만",  # 예: '월·화·수'
        }
