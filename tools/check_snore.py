#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
코골이 판정 점검 (라즈베리파이에서, 앱을 끈 채로 실행)

앱과 같은 코드(moodlamp/sensors.py의 open_mic, loudness_db, Sound, snore_like)로 웹캠 마이크를 읽어
'소리'가 시작된 시각을 하나하나 찍고, 끝에 코골이 판정과 안 된 이유를 보여 준다.
(앱이 켜져 있을 때는 웹 화면 '소리' 줄의 "최근 1분 소리 n번 · 코골이 같음/아님"으로 봐도 된다)

실행
  cd ~/lamp
  python3 tools/check_snore.py 60      # 60초 동안 듣기
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from moodlamp.config import (MIC_LOUD_DB, SNORE_GAP_EVEN, SNORE_GAP_MAX_SEC, SNORE_GAP_MIN_SEC,  # noqa: E402
                             SNORE_MAX_COUNT, SNORE_MIN_COUNT)
from moodlamp.sensors import MIC_CHUNK, Sound, loudness_db, open_mic, snore_like  # noqa: E402


def why_not(times):
    """snore_like가 False인 이유"""
    reasons = []
    if not SNORE_MIN_COUNT <= len(times) <= SNORE_MAX_COUNT:
        reasons.append(f"횟수 {len(times)}번 (필요 {SNORE_MIN_COUNT}~{SNORE_MAX_COUNT})")
    gaps = [b - a for a, b in zip(times, times[1:])]
    if gaps:
        mean = sum(gaps) / len(gaps)
        sd = (sum((g - mean) ** 2 for g in gaps) / len(gaps)) ** 0.5
        if not SNORE_GAP_MIN_SEC <= mean <= SNORE_GAP_MAX_SEC:
            reasons.append(f"간격 평균 {mean:.1f}초 (필요 {SNORE_GAP_MIN_SEC}~{SNORE_GAP_MAX_SEC})")
        if sd / mean >= SNORE_GAP_EVEN:
            reasons.append(f"고른 정도 {sd / mean:.2f} (필요 {SNORE_GAP_EVEN} 미만)")
    return reasons


def main():
    seconds = float(sys.argv[1]) if len(sys.argv) > 1 else 60
    sound, start, mic = Sound(), time.monotonic(), open_mic()
    print(f"{seconds:.0f}초 동안 웹캠 마이크를 듣습니다 (배경 + {MIC_LOUD_DB}dB 넘으면 소리)")
    while time.monotonic() - start < seconds:
        data = mic.stdout.read(MIC_CHUNK)
        if len(data) < MIC_CHUNK:
            print("마이크를 읽지 못함 (웹캠 USB, `arecord -l`에 WEBCAM이 보이는지 확인)")
            break
        db = loudness_db(data)
        count = len(sound.times)
        sound.update(db)
        if len(sound.times) > count:
            t = sound.times[-1] - start
            gap = f"간격 {t - (sound.times[-2] - start):.1f}초" if count else "첫 소리"
            print(f"  {t:5.1f}초 소리 시작  {db:6.1f}dB  배경 {sound.floor:6.1f}dB  {gap}")
    mic.kill()
    times = sound.last_minute()
    print(f"\n지난 60초 소리 {len(times)}번 →", "✅ 코골이 의심" if snore_like(times) else "❌ 아님: " + " / ".join(why_not(times)))


if __name__ == "__main__":
    main()
