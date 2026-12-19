# 수면 감지 무드등 (Raspberry Pi)

압력, 조도, 온습도, 소리, 카메라 센서로 수면 상태를 추적하고, 조명·알람·휴대폰 웹 화면을 제어하는 라즈베리파이 무드등입니다.

## 사진
| 완성품 | 센서 배선 | 3D 케이스 |
|---|---|---|
| ![완성품](docs/images/device.png) | ![배선](docs/images/wiring.png) | ![케이스](docs/images/case_3d.png) |

## 구조
```text
python3 sleep_moodlamp.py → moodlamp.main.main()
  ├─ 카메라 스레드 (0.5초)   휴대폰 화면 빛, 움직임
  ├─ 버튼 스레드 (0.05초)    A·B 짧게/길게 누름
  ├─ 센서 스레드 (0.1초)     압력, 조도, 온습도 → 수면 추적
  ├─ 마이크 스레드 (0.25초)  코골이 소리 기록
  ├─ 웹 스레드               휴대폰 화면 :5000 (Flask)
  └─ 주 반복 (0.2초)         알람 → 표시 → 설정 저장
```
- `moodlamp/`: 모듈 12개(약 1,630줄)
- `docs/13_코드설명.md`: 파일별 함수 설명
- `hardware_3d/`: 3D 프린팅용 STL 파일과 출력 가이드
- `sleep-moodlamp.service`: systemd 자동 실행

## 테스트
```bash
pip install flask pytest
python -m pytest -q    # 22 passed (하드웨어 없이 실행)
```

2026-2 IoT 기초설계 팀 프로젝트(늦바람팀)입니다. 내 담당: 하드웨어와 케이스(GrovePi 센서·출력 연결, 압력센서 보정 시험, 3D 케이스 설계), 코드 기능별 1차 분리, 초기 점검과 버그 수정.
