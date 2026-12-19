"""설정값 모음. 값을 바꿀 때는 이 파일만 고친다."""

import os


# ───────── 파일 위치 ─────────
DATA_DIR = os.environ.get("MOODLAMP_DATA_DIR") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SETTINGS_FILE = os.path.join(DATA_DIR, "settings.json")  # 웹에서 바꾼 설정
LOG_FILE = os.path.join(DATA_DIR, "sleep_log.json")  # 수면 기록 (최근 30개)

# ───────── 그로브파이 포트 ─────────
LIGHT_PIN = 0  # A0 조도센서
PRESS_PIN = 1  # A1 압력센서(FSR + 470Ω)
BUTTON_A_PIN = 2  # D2 버튼 A (빨강)
BUTTON_B_PIN = 3  # D3 버튼 B (파랑)
DHT_PIN = 4  # D4 온습도 DHT11
FND_PIN = 5  # D5 4자리 FND
LED_PIN = 7  # D7 LED 스틱 (개조 펌웨어)
BUZZER_PIN = 8  # D8 부저
BUTTON_B_ENABLED = True  # D3에 버튼 B가 없으면 False (빈 D3는 가짜로 눌림)
# LCD는 I2C에 꽂음 (글자 칩 0x3e, 배경색 칩 0x62)

# ───────── 무드등 (LED 스틱) ─────────
NUM_LEDS = 10
MAX_BRIGHT = 0.4  # 전류 한계: 앱 밝기 100% = LED 최대의 40%
COLOR_PRESETS = [0.07, 0.12, 0.0, 0.33, 0.60, 0.78]  # 색 버튼: 주황, 노랑, 빨강, 초록, 파랑, 보라 (색상 0~1)
BRIGHT_STEPS = [0.2, 0.4, 0.6, 0.8, 1.0]  # 버튼 B 길게: 밝기 단계

# ───────── 버튼 ─────────
BUTTON_A_HOLD_SEC = 1.5  # 버튼 A를 이만큼 누르고 있으면 '길게'
BUTTON_B_HOLD_SEC = 1.0

# ───────── 알람 소리·화면 ─────────
BEEP_PATTERN = "10101010000"  # 0.2초 칸마다 1 = 삐, 0 = 쉼 (2.2초마다 반복). 알람 LED도 같이 깜빡임
FND_BRIGHT = 3  # FND 밝기 0~7
LCD_AWAKE = (255, 170, 80)  # LCD 배경색: 침대 밖 (주황)
LCD_IN_BED = (120, 90, 255)  # 누워 있음 (보라)
LCD_NIGHT_OUT = (90, 20, 10)  # 밤에 일어남 (어두운 빨강)
LCD_ALARM = (255, 60, 40)  # 알람 (빨강)
LCD_OFF = (0, 0, 0)  # 잠듦 (배경 끔)

# ───────── 센서 ─────────
SAMPLE_HZ = 10  # 압력을 초당 이만큼 읽음
PRESS_R_FIXED = 470  # 압력센서 분압 저항(Ω)
PRESS_R_MAX = 500000  # FSR 저항이 이 이상이면 압력 0
PRESS_R_MIN = 500  # FSR 저항이 이 이하이면 압력 100
LIGHT_ON_PCT = 40  # 조도가 이 % 이상이면 '밝음'
LIGHT_READ_SEC = 2  # 조도 읽는 간격(초)
ENV_READ_SEC = 30  # 온습도 읽는 간격(초)
DHT_TYPE = 0  # 0 = DHT11(파랑), 1 = DHT22(흰색)

# ───────── 소리 (웹캠 내장 마이크, 코골이) ─────────
MIC_DEVICE = "plughw:CARD=WEBCAM,DEV=0"  # arecord -l 의 웹캠 마이크 (카드 번호가 바뀌어도 이름으로 찾음)
MIC_LOUD_DB = 5  # 배경보다 이만큼(dB) 크면 '소리' 시작. 11/27: 입 다문 "흠—"이 +5~7dB라 8이면 못 잡음 (12-04 8→5, 실물에서 보정)
SOUND_MAX_SEC = 5  # 소리 하나가 이보다 길게 이어지면 배경 소음이 커진 것으로 보고 배경을 지금 값으로 다시 잡음
SOUND_QUIET_SEC = 0.5  # 배경 + 절반 아래로 이만큼(초) 있으면 소리 하나가 끝남

# ───────── 카메라 ─────────
CAM_INDEX = 0
CAM_FPS = 2
CAM_EXPOSURE = 300  # 수동 노출값 (어두운 방에서 밝기 비교가 정확해짐)
CAM_LIGHT_MARGIN = 25  # 불 꺼진 방: 평소 어둠보다 이만큼 밝으면 '휴대폰 화면 빛'
CAM_BLUE_MARGIN = 0.04  # 무드등이 켜진 방: 밝은 곳이 이만큼 더 푸르면 '휴대폰 화면 빛'
CAM_MOVE_MIN = 2.0  # 프레임 차이가 이보다 크고 평소 잡음의 3배를 넘으면 '움직임'
CAM_IGNORE_AFTER_LAMP_SEC = 1.5  # 무드등이 바뀐 뒤 이 시간 동안은 움직임으로 보지 않음
SNAPSHOT_WINDOW_MIN = 10  # 카메라 각도 확인 사진은 앱 시작 후 이 시간(분) 동안만 (사생활)

# ───────── 수면 판정 (시험하며 자주 바꾸는 값) ─────────
# 잠듦 판정 분(sleep_min)·밤 시간대는 웹 화면에서 바꾼다.
ENTER_BED_SEC = 5  # 압력이 '누움 기준'을 이만큼(초) 넘으면 누움
LEAVE_BED_SEC = 3  # 압력이 '일어남 기준' 아래로 이만큼(초) 있으면 일어남
BED_IN_LEVEL = 0.50  # 누움 기준 = 빈 값 + (누운 값 − 빈 값) × 0.50
BED_OUT_LEVEL = 0.35  # 일어남 기준 = 빈 값 + (누운 값 − 빈 값) × 0.35
PRESS_MOVE_LEVEL = 0.05  # 1초 동안 압력이 (누운 값 − 빈 값) × 0.05 넘게 흔들리면 '움직인 초'
PRESS_MOVE_MIN = 1.5  #   (그 기준의 최솟값)
RETURN_TO_BED_MIN = 20  # 일어난 뒤 이 시간(분) 안에 다시 누우면 같은 밤, 넘으면 기록 저장

QUIET_SEC = 3  # 조용한 분: 압력으로 움직인 초가 이만큼 이하
ACTIVE_SEC = 10  # 깨어 있는 분: 압력으로 움직인 초가 이만큼 이상
CAM_QUIET_SEC = 10  # 조용한 분: 카메라 움직임(초)이 이만큼 이하
CAM_ACTIVE_SEC = 30  # 깨어 있는 분: 카메라 움직임(초)이 이만큼 이상
SCREEN_QUIET_SEC = 5  # 조용한 분: 휴대폰 화면 빛(초)이 이만큼 이하
PHONE_SEC = 20  # 휴대폰 본 분(= 깨어 있는 분): 화면 빛(초)이 이만큼 이상

DIM_START_QUIET_MIN = 5  # 조용한 분이 이만큼 넘게 이어지면 무드등을 서서히 어둡게
UNDIM_ACTIVE_MIN = 3  # 잠들기 전, 깨어 있는 분이 이만큼 연속이면 원래 밝기로
WAKE_ACTIVE_MIN = 2  # 잠든 뒤 깨어 있는 분이 이만큼 연속이면 '밤중에 깸'

SNORE_MIN_COUNT = 6  # 코골이 의심: 1분 동안 소리가 이만큼 이상
SNORE_MAX_COUNT = 30  #   이만큼 이하 (많으면 말소리·잡음)
SNORE_GAP_MIN_SEC = 2  #   소리 사이 간격 평균이 이만큼(초) 이상
SNORE_GAP_MAX_SEC = 8  #   이만큼(초) 이하 (숨 쉬는 간격)
SNORE_GAP_EVEN = 0.45  #   간격이 고른 정도: 표준편차 ÷ 평균이 이보다 작아야

# ───────── 알람·무드등 동작 ─────────
SNOOZE_MIN = 5  # 다시 알림 간격 기본값(분, 웹에서 바꿈)
SNOOZE_COUNT = 3  # 다시 알림 횟수 기본값 (웹에서 바꿈)
WAKE_AFTER_ALARM_MIN = 60  # 알람 뒤 이 시간(분) 안에 일어나면 굿모닝 백색광 + 기록 저장
MORNING_LIGHT_MIN = 10  # 굿모닝 백색광 켜 두는 시간(분)
MORNING_LIGHT_BRIGHT = 0.8 # 굿모닝 백색광 밝기 (0~1)
ALARM_BLINK_HUE = 0.12  # 알람 깜빡임 색 (노랑)
SUNRISE_HUE_START = 0.05  # 선라이즈 시작 색 (붉은 주황) → 끝 색, 밝기 0 → 100%
SUNRISE_HUE_END = 0.10
NIGHT_LIGHT_HUE = 0.02  # 밤에 일어났을 때 야간등 색 (붉은색)
NIGHT_LIGHT_BRIGHT = 0.12  # 야간등 밝기
MANUAL_HOLD_MIN = 30  # 버튼·웹으로 무드등을 직접 바꾸면 이 시간(분) 동안 자동 어둡게·끄기 멈춤
