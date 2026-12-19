#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
수면 감지 무드등 알람시계 (IoT 기초설계, 팀 늦바람) — Raspberry Pi 3B + GrovePi+

실행 입구. 기능별 코드는 moodlamp/ 폴더에 있고, 설정값은 moodlamp/config.py 한 곳에 있다.
Pi에 옮길 때는 이 파일과 moodlamp/ 폴더를 함께 복사한다 (tools/pi_update.sh).

[하는 일]
  - 압력센서(침대 시트 아래)로 누움·일어남·뒤척임, 웹캠으로 휴대폰 화면 빛·움직임을 보고
    "조용한 분"이 이어지면 잠든 것으로 판단 (압력만 쓰면 누워서 휴대폰 보는 시간을 잠듦으로 잘못 봄)
  - 밤에 누우면 무드등 켜짐 → 조용해질수록 어두워짐 → 잠들면 꺼짐. 밤에 일어나면 붉은 야간등
  - 알람: 요일 반복·한 번만·다시 알림, 알람 전 선라이즈, '침대에서 일어나야 꺼짐', 일어나면 굿모닝 백색광
  - 웹캠 내장 마이크로 코골이 의심(소리 크기만, 녹음 없음), 조도·온습도 기록 → 휴대폰 웹 화면에 하룻밤 리포트
  - 영상·소리는 숫자로만 바꾸고 저장하지 않음. 카메라 각도 확인 사진은 앱 시작 후 10분 동안만

[moodlamp 폴더]
  main.py      시작·반복·종료              config.py   설정값
  state.py     함께 쓰는 상태              settings.py 설정 검사·저장
  hardware.py  그로브파이 입출력 (LED·FND·LCD·부저)
  sensors.py   압력·소리·조도·온습도        camera.py   웹캠
  sleep.py     수면 판정·기록               alarm.py    알람
  buttons.py   버튼 A·B                     display.py  무드등 색·FND·LCD 내용
  web.py       휴대폰 웹 화면

[배선] GrovePi+를 Pi 위에 꽂고 모든 부품을 GrovePi 포트에 (자세히: docs/02, wiring/)
  A0 조도센서   A1 압력센서(FSR + 470Ω 분압, 브레드보드)   (A2는 비움, 코골이는 웹캠 마이크)
  D2 버튼 A(빨강)  D3 버튼 B(파랑) (브레드보드 택트 버튼 + 330Ω 풀다운)   D4 온습도 DHT11
  D5 FND(TM1637)  D7 LED 스틱(개조 펌웨어)  D8 부저   I2C LCD(0x3e·0x62)   USB 웹캠
  LED 스틱은 GrovePi 5V를 같이 쓰므로 밝기 상한 MAX_BRIGHT = 0.4. 전원은 5V 2.5A 어댑터

[설치·실행]
  GrovePi 개조 펌웨어(LED 명령 101·102)를 먼저 굽는다: firmware/RUNBOOK.md (학교 장비라 반납 전 원래대로)
  필요한 것: grovepi 라이브러리, python3-opencv, python3-numpy, python3-smbus, flask
  학교 Pi에서 실행:
      cd ~/lamp
      MOODLAMP_DATA_DIR=$HOME/lamp LD_PRELOAD=/usr/lib/arm-linux-gnueabihf/libatomic.so.1 \\
        nohup python3 sleep_moodlamp.py > run.log 2>&1 & echo $! > app.pid
  끄기: kill $(cat ~/lamp/app.pid)  (LED·부저·FND·LCD가 꺼지고 끝남)
  휴대폰에서 http://<Pi 주소>:5000 (비밀번호 없음 → 같은 핫스팟 안에서만)
  처음 한 번: 웹에서 [빈 침대 측정] → 누워서 [누운 상태 측정] → [카메라 각도 확인]
"""
from moodlamp.main import main

if __name__ == "__main__":
    main()
