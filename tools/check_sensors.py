#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
그로브파이 센서 점검: 온습도(D4)·압력(A1)·조도(A0)를 2초마다 읽어 출력 (라즈베리파이에서, 앱을 끈 채로)

실행
  cd ~/lamp
  LD_PRELOAD=/usr/lib/arm-linux-gnueabihf/libatomic.so.1 python3 tools/check_sensors.py      # Ctrl+C로 끝
  LD_PRELOAD=/usr/lib/arm-linux-gnueabihf/libatomic.so.1 python3 tools/check_sensors.py 5    # 5번만

보는 법 (읽기는 앱과 같은 함수 moodlamp/hardware.py, 압력 지수는 moodlamp/sensors.py를 씀)
  - 압력 원값: 아무것도 안 누르면 0 근처, 누를수록 커져야 한다. 반대면 FSR과 470Ω 위치를 확인
  - 소리(웹캠 마이크)는 tools/check_snore.py로 본다
  - '실패'가 나오면 그 포트의 케이블, 그다음 `sudo i2cdetect -y 1`에 0x04(그로브파이)가 보이는지 확인
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from moodlamp import hardware as hw  # noqa: E402
from moodlamp.config import LIGHT_PIN, PRESS_PIN  # noqa: E402
from moodlamp.sensors import pressure_from_raw  # noqa: E402


def main():
    count = int(sys.argv[1]) if len(sys.argv) > 1 else None
    n = 0
    print("읽기 시작 (Ctrl+C로 끝)")
    try:
        while count is None or n < count:
            n += 1
            env = hw.read_dht()
            press = hw.grove("analogRead", PRESS_PIN)
            light = hw.grove("analogRead", LIGHT_PIN)
            print(" | ".join([
                f"온습도 {env[0]}°C {env[1]}%" if env else "온습도 실패 (D4)",
                f"압력 원값 {press} 지수 {pressure_from_raw(press):.1f}" if press is not None else "압력 실패 (A1)",
                f"조도 {light} ({round(light / 1023 * 100)}%)" if light is not None else "조도 실패 (A0)",
            ]))
            time.sleep(2)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
