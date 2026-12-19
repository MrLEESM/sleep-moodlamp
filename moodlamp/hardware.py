"""그로브파이 하드웨어 입출력: 센서 읽기, LED 스틱·FND·LCD·부저 쓰기.
그로브파이는 I2C 선 하나를 여러 스레드가 같이 쓰므로, 모든 호출을 gp_lock 하나로 줄 세운다."""

import threading
import time

import grovepi  # Dexter Industries GrovePi 라이브러리
import smbus  # LCD용 I2C

from .config import *

gp_lock = threading.Lock()


def grove(name, *args):
    """grovepi 함수 하나를 잠금 안에서 부름. 실패하면 None"""
    with gp_lock:
        try:
            return getattr(grovepi, name)(*args)
        except Exception:
            return None


# ───────── 읽기 ─────────
def setup_pins():
    """앱 시작 때 한 번: 버튼은 입력, 부저는 출력"""
    grove("pinMode", BUTTON_A_PIN, "INPUT")
    grove("pinMode", BUTTON_B_PIN, "INPUT")
    grove("pinMode", BUZZER_PIN, "OUTPUT")


def read_dht():
    """(온도, 습도). 실패하거나 nan이면 None"""
    result = grove("dht", DHT_PIN, DHT_TYPE)
    try:
        t, h = float(result[0]), float(result[1])
    except (TypeError, ValueError, IndexError):
        return None
    if t != t or h != h:  # nan은 자기 자신과 같지 않음
        return None
    return round(t, 1), round(h)


# ───────── LED 스틱 (D7, 개조 펌웨어 명령) ─────────
# 101 = 초기화 [101, 핀, 개수, 0], 102 = 한 색으로 채우기 [102, R, G, B]  (firmware/README.md)
class Led:
    def __init__(self):
        self.sent = None  # 마지막으로 보낸 색

    def _command(self, block):
        with gp_lock:
            try:
                grovepi.write_i2c_block(block)
                time.sleep(0.003)  # 펌웨어가 LED 신호를 내보내는 동안 다른 I2C가 끼어들지 않게
                return True
            except Exception:
                return False

    def start(self):
        self._command([101, LED_PIN, NUM_LEDS, 0])

    def show(self, rgb):
        """색이 바뀌었을 때만 보냄"""
        if rgb != self.sent and self._command([102, *rgb]):
            self.sent = rgb


# ───────── FND (D5, TM1637 4자리) ─────────
# 세그먼트 비트: 1=위 2=오른위 4=오른아래 8=아래 16=왼아래 32=왼위 64=가운데
SEGMENTS = {
    "0": 0x3F,
    "1": 0x06,
    "2": 0x5B,
    "3": 0x4F,
    "4": 0x66,
    "5": 0x6D,
    "6": 0x7D,
    "7": 0x07,
    "8": 0x7F,
    "9": 0x6F,
    "A": 0x77,
    "b": 0x7C,
    "C": 0x39,
    "d": 0x5E,
    "E": 0x79,
    "F": 0x71,
    "L": 0x38,
    "n": 0x54,
    "o": 0x5C,
    "O": 0x3F,
    "P": 0x73,
    "r": 0x50,
    "S": 0x6D,
    "t": 0x78,
    "U": 0x3E,
    "u": 0x1C,
    "-": 0x40,
    " ": 0x00,
}


class Fnd:
    def __init__(self):
        self.shown = None  # 지금 보이는 내용

    def start(self):
        grove("fourDigit_init", FND_PIN)  # D5
        grove("fourDigit_brightness", FND_PIN, FND_BRIGHT)  # D5, Brightness: 3

    def show_time(self, hour, minute):
        """시:분 (가운데 콜론 켜짐). 바뀌었을 때만 보냄"""
        if self.shown != ("time", hour, minute):
            grove("fourDigit_score", FND_PIN, hour, minute)
            self.shown = ("time", hour, minute)

    def show_text(self, text):
        """글자 4개 (없는 글자는 빈칸). 빈칸 4개면 화면을 끔"""
        text = (text + "    ")[:4]
        if self.shown == ("text", text):
            return
        if text == "    ":
            grove("fourDigit_off", FND_PIN)
        else:
            for i, ch in enumerate(text):
                grove("fourDigit_segment", FND_PIN, i, SEGMENTS.get(ch, 0))
        self.shown = ("text", text)


# ───────── LCD (Grove LCD RGB Backlight, I2C) ─────────
LCD_TEXT_ADDR, LCD_RGB_ADDR = 0x3E, 0x62  # 글자 칩, 배경색 칩


def fit16(text):
    """LCD 한 줄: ASCII만, 16자로 맞춤 (LCD는 한글을 못 씀)"""
    return str(text).encode("ascii", "replace").decode("ascii")[:16].ljust(16)


class Lcd:
    def __init__(self):
        self.bus = None
        self.ready = False  # 초기화했나
        self.shown = None  # 지금 보이는 내용

    def _write(self, addr, reg, value):
        self.bus.write_byte_data(addr, reg, value)

    def _init(self):
        """공식 라이브러리와 같은 순서: 지우기 → 화면 켜기 → 2줄 모드 → 배경 칩 켜기"""
        if self.bus is None:
            self.bus = smbus.SMBus(1)
        self._write(LCD_TEXT_ADDR, 0x80, 0x01)
        time.sleep(0.05)
        self._write(LCD_TEXT_ADDR, 0x80, 0x0C)
        self._write(LCD_TEXT_ADDR, 0x80, 0x28)
        time.sleep(0.05)
        for reg, value in ((0, 0), (1, 0), (8, 0xAA)):
            self._write(LCD_RGB_ADDR, reg, value)

    def show(self, line1, line2, rgb):
        """2줄 글자와 배경색. 바뀌었을 때만 보냄. 실패하면 다음 번에 초기화부터 다시"""
        want = (fit16(line1), fit16(line2), tuple(rgb))
        if want == self.shown:
            return
        with gp_lock:
            try:
                if not self.ready:
                    self._init()
                    self.ready = True
                for cursor, text in ((0x80, want[0]), (0xC0, want[1])):  # 1줄, 2줄 시작 위치
                    self._write(LCD_TEXT_ADDR, 0x80, cursor)
                    for ch in text.encode("ascii"):
                        self._write(LCD_TEXT_ADDR, 0x40, ch)
                for reg, value in zip((4, 3, 2), want[2]):  # 배경 R, G, B
                    self._write(LCD_RGB_ADDR, reg, value)
                self.shown = want
            except Exception:
                self.ready, self.shown = False, None


# ───────── 부저 (D8) ─────────
class Buzzer:
    def __init__(self):
        self.on = None  # 지금 상태

    def set(self, on):
        """켜짐·꺼짐이 바뀌었을 때만 보냄"""
        if on != self.on:
            grove("digitalWrite", BUZZER_PIN, 1 if on else 0)
            self.on = on


led, fnd, lcd, buzzer = Led(), Fnd(), Lcd(), Buzzer()


def start_outputs():
    """앱 시작 때: 핀 지정, LED·FND 초기화"""
    setup_pins()
    led.start()
    fnd.start()


def all_off():
    """앱을 끌 때: LED·부저·FND·LCD 끄기 (이미 꺼진 것으로 기억하고 있어도 한 번 더 보냄)"""
    led.sent = buzzer.on = fnd.shown = lcd.shown = None
    led.show((0, 0, 0))
    buzzer.set(False)
    fnd.show_text("    ")
    lcd.show("", "", LCD_OFF)
