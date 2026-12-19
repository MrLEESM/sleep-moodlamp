"""앱 시작·반복·종료.

동시에 도는 것 (스레드):
  센서 반복  0.1초   압력 읽기 → 수면 판정 (조도 2초·온습도 30초)
  마이크     0.25초  웹캠 마이크 소리 크기 → 코골이용 소리 기록
  버튼 반복  0.05초  버튼 A·B
  카메라     0.5초   휴대폰 화면 빛·움직임
  웹         요청 때  휴대폰 화면 (:5000)
  주 반복    0.2초   알람 확인 → 무드등·부저·FND·LCD 그리기 → 설정 저장 (이 함수가 끝날 때까지 돎)"""

import datetime as dt
import signal
import threading
import time

from . import alarm, buttons, display
from . import hardware as hw
from .camera import cam
from .config import SAMPLE_HZ
from .sensors import sensors
from .settings import load, save_if_due
from .sleep import tracker
from .web import app


def sensor_loop():
    while True:
        try:
            sensors.read_fast()  # 압력 1초에 10번
            sensors.read_slow()  # 조도 2초, 온습도 30초
            tracker.feed(sensors.p, dt.datetime.now())
        except Exception as e:
            print("센서 반복 오류:", e)
        time.sleep(1 / SAMPLE_HZ)  # 0.1초


def main_loop():
    while True:
        # 0.2초 마다 반복 ( 알람, 화면(AL: Blink), 버튼 색 변경, events로 인한 disp 갱신 )
        try:
            now = dt.datetime.now()
            alarm.check(now)
            display.update(now)
            save_if_due()  # 웹이나 버튼으로 바꾼 설정을 settings.json에 저장
        except Exception as e:
            print("주 반복 오류:", e)
        time.sleep(0.2)


def stop(signum, frame):
    raise SystemExit(0)  # kill·Ctrl+C → main_loop를 빠져나가 finally에서 정리


def main():
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    load()  # settings.json 불러오기
    hw.start_outputs()
    cam.start()
    buttons.start()
    threading.Thread(target=sensor_loop, daemon=True).start()
    threading.Thread(target=sensors.mic_loop, daemon=True).start()
    threading.Thread(target=lambda: app.run(host="0.0.0.0", port=5000), daemon=True).start()
    try:
        main_loop()
    except (KeyboardInterrupt, SystemExit):
        pass
    finally:
        hw.all_off()  # LED·부저·FND·LCD 끄기
