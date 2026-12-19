#!/usr/bin/env bash
# 노트북(Windows Git Bash)에서 실행: v3 코드를 학교 Pi ~/lamp에 옮기고 앱을 다시 켠다. 비밀번호는 사람이 2번 입력.
#   bash tools/pi_update.sh [Pi주소]      (기본 10.73.140.105 = 휴대폰 핫스팟에서 받은 주소, 바뀌면 적어 줌)
# 1) scp로 ~/lamp_new에 올림  2) ssh로 앱 끄기 → 지금 코드 백업(~/lamp/backup_code_월일_시분.tgz) → 교체 → 앱 켜기
# settings.json·sleep_log.json(설정·기록)과 v1 백업은 건드리지 않는다.
# 11/27에 배운 것: 파일을 ssh 파이프로 넘기면 Git Bash에서 비밀번호 입력이 안 되고,
#   pkill -f "python3 sleep_moodlamp.py"는 이 명령 글자가 든 원격 셸 자신까지 끈다 → 프로그램 이름·인자로만 찾는다.
PI="pi@${1:-10.73.140.105}"
KEYOPT=(); [ -f ~/.ssh/moodlamp_pi ] && KEYOPT=(-i ~/.ssh/moodlamp_pi)   # 11/27 등록한 노트북 키가 있으면 비밀번호 없이
SRC="$(cd "$(dirname "$0")/.." && pwd)"
STAGE="$(mktemp -d)/lamp_new"
cd "$SRC" || exit 1
echo "보낼 코드 지문(Pi 정렬 순서): $(python -c "
import hashlib,glob,os
f=sorted(glob.glob('moodlamp/*.py'),key=lambda p:os.path.basename(p).replace('_','').lower())
print(hashlib.sha1(open('sleep_moodlamp.py','rb').read()+b''.join(open(x,'rb').read() for x in f)).hexdigest())")"
mkdir -p "$STAGE" && cp -r sleep_moodlamp.py moodlamp tools "$STAGE"/ && rm -rf "$STAGE"/moodlamp/__pycache__ "$STAGE"/tools/__pycache__
cd "$STAGE/.." || exit 1
echo
echo "== [1/2] 파일 올리기: Pi 비밀번호를 입력하세요 =="
if ! scp "${KEYOPT[@]}" -o ConnectTimeout=10 -r lamp_new "$PI":/home/pi/; then
  echo "!! 올리기 실패 (비밀번호·연결·Pi 주소 확인). Pi는 바뀌지 않았습니다."; read -p "Enter를 누르면 닫힘 "; exit 1
fi
echo "올리기 완료"
echo
echo "== [2/2] 교체·실행: Pi 비밀번호를 한 번 더 입력하세요 =="
ssh "${KEYOPT[@]}" -o ConnectTimeout=10 "$PI" '
apps() { ps -eo pid=,args= | awk "\$2==\"python3\" && \$3==\"sleep_moodlamp.py\" {print \$1}"; }
NEW=$HOME/lamp_new
cd ~/lamp || exit 1
[ -f "$NEW/sleep_moodlamp.py" ] && [ -d "$NEW/moodlamp" ] || { echo "!! ~/lamp_new가 비어 있음"; exit 1; }
echo "-- 앱 끄기"
for p in $(apps); do kill "$p"; done; sleep 3
[ -z "$(apps)" ] && echo "꺼져 있음" || { echo "!! 아직 실행 중: $(apps)"; exit 1; }
B=backup_code_$(date +%m%d_%H%M).tgz
echo "-- 지금 코드 백업 -> ~/lamp/$B"
tar -czf "$B" sleep_moodlamp.py moodlamp tools && ls -la "$B" sleep_moodlamp_v1_backup.py
echo "-- 새 코드로 교체"
rm -rf ~/lamp/moodlamp ~/lamp/tools          # 옛 모듈이 남지 않게 폴더를 통째로 바꿈 (백업은 위 tgz)
cp -r "$NEW"/sleep_moodlamp.py "$NEW"/moodlamp "$NEW"/tools ~/lamp/ && rm -rf "$NEW"
echo "Pi 코드 지문:                 $(cat sleep_moodlamp.py moodlamp/*.py | sha1sum)"
echo "-- 앱 켜기"
[ -f run.log ] && mv run.log run_prev.log
MOODLAMP_DATA_DIR=$HOME/lamp LD_PRELOAD=/usr/lib/arm-linux-gnueabihf/libatomic.so.1 setsid nohup python3 sleep_moodlamp.py > run.log 2>&1 < /dev/null &
echo $! > app.pid
sleep 10
[ -n "$(apps)" ] && echo "앱 실행 중 (PID $(apps))" || echo "!! 앱이 꺼져 있음"
echo "-- run.log 마지막 20줄"; tail -20 run.log
'
echo
echo "== 끝. 두 지문이 같고 '앱 실행 중'이면 성공 =="
[ -t 0 ] && read -p "Enter를 누르면 창이 닫힙니다 "
