#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
카메라 빛 판정(OpenCV) 점검: 파이썬에서 OpenCV(cv2)가 열리는지, 앱의 판정 코드(moodlamp/camera.py)가 동작하는지 확인

실행
  python3 tools/check_camera_opencv.py --synthetic   # 웹캠 없이: 만든 영상으로 화면 빛·움직임 판정이 맞는지 자동 확인
  python3 tools/check_camera_opencv.py               # 웹캠으로: 1초마다 밝기·화면 빛·움직임을 출력 (Pi에서, 본 프로그램은 끄고)
  python3 tools/check_camera_opencv.py 20            # 웹캠으로 20번만 읽고 끝

학교 Pi에서는 OpenCV가 libatomic 없이 안 열리므로 앞에 붙임:
  LD_PRELOAD=/usr/lib/arm-linux-gnueabihf/libatomic.so.1 python3 tools/check_camera_opencv.py
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    import cv2
    import numpy as np
except ImportError as e:
    sys.exit(f"OpenCV를 불러오지 못함: {e}\n  Pi: sudo apt install -y python3-opencv python3-numpy "
             "(학교 Pi는 LD_PRELOAD=/usr/lib/arm-linux-gnueabihf/libatomic.so.1 을 앞에 붙여 실행)")

from moodlamp import camera, state as rt  # noqa: E402


def frame(level, patch=None, color=(255, 255, 255), size=(240, 320)):
    """level 밝기의 회색 영상. patch=(y, x, h, w)면 그 자리에 color(B, G, R) 사각형 (휴대폰 화면에 비친 얼굴 흉내)"""
    img = np.full(size + (3,), level, np.uint8)
    if patch:
        y, x, h, w = patch
        img[y:y + h, x:x + w] = color
    return img


def synthetic():
    """만든 영상으로 판정 확인. 실패하면 AssertionError"""
    rt.lamp_changed_at = time.monotonic() - 10           # 무드등 밝기가 방금 바뀐 프레임은 판정을 쉬므로 오래전으로
    cam = camera.Camera()

    rt.lamp_rgb = (0, 0, 0)                              # ① 불 꺼진 방 + 무드등 꺼짐
    for _ in range(5):
        cam.analyze(frame(10))
    assert not cam.screen, "어두운 방인데 화면 빛으로 봄"
    cam.analyze(frame(10, (60, 100, 80, 120), (200, 200, 200)))
    assert cam.screen, "어두운 방에서 밝아진 곳(휴대폰 빛)을 못 잡음"
    print(f"① 불 꺼진 방: 휴대폰 빛 잡음 (가장 밝은 10% 밝기 {cam.dark_level:.0f} → 화면 빛)")

    cam.analyze(frame(10, (60, 100, 80, 120), (200, 200, 200)))   # 같은 영상: 움직임 없음
    assert not cam.move, "같은 영상인데 움직임으로 봄"
    cam.analyze(frame(10, (60, 160, 80, 120), (200, 200, 200)))   # 밝은 곳이 옆으로 이동
    assert cam.move, "움직임을 못 잡음"
    print("② 움직임: 잡음")

    cam = camera.Camera()                                # ③ 주황 무드등 켜짐: 밝은 곳이 푸르스름하면 휴대폰
    rt.lamp_rgb = (102, 40, 0)
    orange = (40, 90, 160)                               # B, G, R
    cam.analyze(frame(60, (0, 0, 240, 320), orange))
    assert not cam.screen, "주황 무드등만 있는데 화면 빛으로 봄"
    cam.analyze(frame(60, (0, 0, 240, 320), orange) | frame(0, (60, 100, 80, 120), (230, 200, 170)))
    assert cam.screen, "주황 조명 속 푸른 화면 빛을 못 잡음"
    print("③ 주황 무드등 켜짐: 푸른 화면 빛 잡음")

    rt.lamp_rgb = (0, 40, 102)                           # ④ 파랑 무드등: 판정 쉼
    cam.analyze(frame(60))
    assert not cam.screen
    print("④ 파랑 무드등: 화면 빛 판단 쉼")
    print(f"OK: OpenCV {cv2.__version__} + numpy {np.__version__}로 판정 코드 동작 확인")


def live(count):
    """웹캠을 앱과 같은 설정(320×240 MJPG, 수동 노출)으로 열고 1초마다 판정 결과를 출력"""
    cam = camera.Camera()
    cap = cam._open()
    if not cap.isOpened():
        sys.exit(f"웹캠을 열지 못함 (CAM_INDEX={camera.CAM_INDEX}). ls /dev/video* 로 연결 확인")
    print("밝기  어두운방기준  → 화면빛 움직임   (무드등 꺼짐 기준. Ctrl+C로 끝)")
    rt.lamp_changed_at = time.monotonic() - 10
    try:
        n = 0
        while count is None or n < count:
            ok, img = cap.read()
            if not ok:
                print("프레임 읽기 실패 (USB 연결 확인)")
                time.sleep(1)
                continue
            cam.analyze(img)
            print(f"{cam.level:5.1f}  {cam.dark_level or 0:12.1f}"
                  f"  → {'있음' if cam.screen else '없음':4} {'있음' if cam.move else '없음'}")
            n += 1
            time.sleep(1)
    finally:
        cap.release()


if __name__ == "__main__":
    if "--synthetic" in sys.argv:
        synthetic()
    else:
        nums = [a for a in sys.argv[1:] if a.isdigit()]
        live(int(nums[0]) if nums else None)
