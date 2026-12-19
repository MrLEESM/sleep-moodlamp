"""웹캠(OpenCV): 휴대폰 화면 빛과 움직임을 0.5초마다 판단. 영상은 저장하지 않음"""

import colorsys
import threading
import time

import cv2  # OpenCV (apt: python3-opencv)
import numpy as np

from . import state as st
from .config import *  # noqa: F401,F403
from .sensors import sensors


def lamp_is_bluish():
    """무드등이 파랑·보라로 켜져 있나 (이때는 '푸르스름하면 휴대폰' 판단이 틀리므로 쉼)"""
    if max(st.lamp_rgb) < 3:
        return False
    hue = colorsys.rgb_to_hsv(*(c / 255 for c in st.lamp_rgb))[0]
    return 0.45 <= hue <= 0.85


def snapshot_allowed():
    """카메라 각도 확인 사진은 앱 시작 후 SNAPSHOT_WINDOW_MIN분 동안만 (사생활)"""
    return time.monotonic() - st.START_TIME < SNAPSHOT_WINDOW_MIN * 60


class Camera:
    def __init__(self):
        self.ok, self.err = False, ""
        self.level = 0.0  # 화면 평균 밝기
        self.move = False  # 움직임 있음
        self.screen = False  # 휴대폰 화면 빛 있음
        self.dark_level = None  # 불 꺼진 방의 평소 밝기
        self.noise = 1.0  # 가만히 있을 때의 프레임 차이
        self.prev = None  # 이전 프레임 밝기
        self.last_frame = None  # 각도 확인용 마지막 프레임 (허용 시간 안에서만 가지고 있음)

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()

    def _open(self):
        """웹캠을 320×240, 자동 노출·화이트밸런스 끄고 엶 (밝기 비교가 정확해짐)"""
        cap = cv2.VideoCapture(CAM_INDEX, cv2.CAP_V4L2)
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 320)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 240)
        cap.set(cv2.CAP_PROP_AUTO_WB, 0)
        cap.set(cv2.CAP_PROP_AUTO_EXPOSURE, 1)  # V4L2: 1 = 수동
        cap.set(cv2.CAP_PROP_EXPOSURE, CAM_EXPOSURE)
        return cap

    def _run(self):
        cap = None
        while True:
            if not st.S["cam_on"]:  # 사생활 스위치: 카메라를 놓아줌
                if cap is not None:
                    cap.release()
                    cap = None
                self.ok, self.move, self.screen, self.last_frame = False, False, False, None
                time.sleep(1)
                continue
            if cap is None:
                cap = self._open()
            ok, frame = cap.read()
            if not ok:
                self.ok, self.err = False, "카메라 읽기 실패 (USB 연결 확인)"
                cap.release()
                cap = None
                time.sleep(3)
                continue
            self.ok, self.err = True, ""
            self.analyze(frame)
            self.last_frame = frame if snapshot_allowed() else None
            time.sleep(1 / CAM_FPS)

    def analyze(self, frame):
        small = cv2.resize(frame, (80, 60), interpolation=cv2.INTER_AREA).astype(np.float32)
        b, g, r = small[..., 0], small[..., 1], small[..., 2]
        y = 0.114 * b + 0.587 * g + 0.299 * r  # 밝기
        flat = y.ravel()
        top = np.argsort(flat)[-len(flat) // 10:]  # 가장 밝은 10% (휴대폰 빛을 받은 얼굴·손)
        top_level = float(flat[top].mean())
        blue_ratio = (b / (b + g + r + 1e-3)).ravel()
        bluer = float(blue_ratio[top].mean() - blue_ratio.mean())  # 밝은 곳이 평균보다 얼마나 푸른가
        motion = float(np.abs(y - self.prev).mean()) if self.prev is not None else 0.0  # 앞 프레임과 밝기 차이
        self.level = float(flat.mean())
        self.prev = y

        if time.monotonic() - st.lamp_changed_at < CAM_IGNORE_AFTER_LAMP_SEC:
            self.move = self.screen = False  # 무드등이 막 바뀜: 불빛 변화를 움직임으로 착각하지 않게
            return
        # ① 움직임: 평소 잡음의 3배를 넘으면
        self.move = motion > max(CAM_MOVE_MIN, 3 * self.noise)
        if not self.move:
            self.noise = 0.95 * self.noise + 0.05 * motion
        # ② 휴대폰 화면 빛
        lamp_off = max(st.lamp_rgb) < 3
        room_bright = sensors.light_pct is not None and sensors.light_pct >= LIGHT_ON_PCT
        if lamp_off and room_bright:  # 방 불이 켜져 있으면 판단을 쉼 (조도센서)
            self.screen = False
        elif lamp_off:  # 불 꺼진 방: 평소 어둠보다 밝아지면
            if self.dark_level is None:
                self.dark_level = top_level
            self.screen = top_level > self.dark_level + CAM_LIGHT_MARGIN
            if not self.screen:
                self.dark_level = 0.98 * self.dark_level + 0.02 * top_level
        elif lamp_is_bluish():  # 무드등이 파랑·보라면 판단을 쉼
            self.screen = False
        else:  # 주황빛 무드등: 밝은 곳만 푸르스름하면
            self.screen = bluer > CAM_BLUE_MARGIN and top_level > 30

    def snapshot_jpeg(self):
        if self.last_frame is None:
            return None
        ok, buf = cv2.imencode(".jpg", self.last_frame, [cv2.IMWRITE_JPEG_QUALITY, 70])
        return buf.tobytes() if ok else None


cam = Camera()
