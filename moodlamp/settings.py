"""설정 검사·저장·불러오기 (settings.json)"""

import json
import os
import re
import time

from . import state as st
from .config import SETTINGS_FILE


# 웹에서 바꿀 수 있는 값과 규칙: bool = 참/거짓, (최소, 최대) = 숫자 범위(정수 범위면 정수만), "time" = HH:MM, "days" = 요일 목록
RULES = {
    "lamp_on": bool, "white": bool, "auto_sleep": bool, "alarm_on": bool, "bed_off_alarm": bool,
    "cam_on": bool, "mic_on": bool,
    "hue": (0.0, 1.0), "bright": (0.0, 1.0),
    "sleep_min": (5, 40), "sunrise_min": (0, 30), "snooze_min": (1, 30), "snooze_count": (0, 10),
    "alarm": "time", "night_start": "time", "night_end": "time",
    "alarm_days": "days",
}
# 파일에만 저장하는 값 (압력 보정)
SAVED_ONLY = {"empty_level": (0.0, 100.0), "lying_level": (0.0, 100.0), "calib_empty": bool, "calib_lying": bool}

_changed_at = None  # 설정이 바뀐 time.monotonic() (2초 뒤에 저장)


def check(rule, value):
    """규칙에 맞으면 (값, None), 아니면 (None, 이유)"""
    if rule is bool:
        return (value, None) if isinstance(value, bool) else (None, "true 또는 false")
    if rule == "time":
        ok = isinstance(value, str) and re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", value)
        return (value, None) if ok else (None, "HH:MM 형식")
    if rule == "days":
        ok = isinstance(value, list) and all(type(d) is int and 0 <= d <= 6 for d in value)
        return (sorted(set(value)), None) if ok else (None, "0(월)~6(일) 목록")
    lo, hi = rule
    want_int = isinstance(lo, int)
    ok_type = isinstance(value, int) if want_int else isinstance(value, (int, float))
    if isinstance(value, bool) or not ok_type or not lo <= value <= hi:  # NaN도 여기서 걸림
        return None, f"{lo}~{hi} {'정수' if want_int else '숫자'}"
    return value, None


def validate(data, rules=RULES):
    """data에서 rules에 있는 키만 검사 → (바꿀 값들, 오류들)"""
    updates, errors = {}, {}
    for key, value in data.items():
        if key in rules:
            good, reason = check(rules[key], value)
            if reason:
                errors[key] = reason
            else:
                updates[key] = good
    return updates, errors


def mark_dirty():
    """설정이 바뀜 → 2초 뒤 main 반복이 저장"""
    global _changed_at
    _changed_at = time.monotonic()


def save_if_due():
    global _changed_at
    if _changed_at is None or time.monotonic() - _changed_at < 2:
        return
    _changed_at = None
    with st.lock:
        data = {k: st.S[k] for k in list(RULES) + list(SAVED_ONLY) if k != "lamp_on"}  # 무드등은 꺼진 채 시작
    write_json(SETTINGS_FILE, data)


def write_json(path, value):
    """임시 파일에 쓴 뒤 바꿔치기 (쓰다가 전원이 나가도 파일이 깨지지 않게)"""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(value, f, ensure_ascii=False)
    os.replace(tmp, path)


def load():
    """앱 시작 때 settings.json을 읽어 S에 넣음. 틀린 값은 버리고 기본값 유지"""
    try:
        with open(SETTINGS_FILE, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return
    except Exception as e:
        print("설정 파일을 읽지 못해 기본값으로 시작:", e)
        return
    if not isinstance(data, dict):
        return
    updates, errors = validate(data, {**RULES, **SAVED_ONLY})
    updates.pop("lamp_on", None)
    if updates.get("lying_level", st.S["lying_level"]) < updates.get("empty_level", st.S["empty_level"]) + 5:
        for k in SAVED_ONLY:  # 보정값이 말이 안 되면 다시 재게 함
            updates.pop(k, None)
    with st.lock:
        st.S.update(updates)
    if errors:
        print("설정 파일의 틀린 값은 무시함:", errors)


def calib_needed():
    """압력 보정(빈 침대·누운 상태)을 아직 안 했나"""
    return not (st.S["calib_empty"] and st.S["calib_lying"])
