"""휴대폰 웹 화면 (Flask, :5000): 지금 상태, 지난 수면 기록, 무드등·알람·수면 설정, 압력 보정, 카메라 각도 확인.
비밀번호가 없으므로 같은 와이파이(핫스팟) 안에서만 쓴다."""

import datetime as dt
import json
import time

from flask import Flask, Response, jsonify, request

from . import alarm
from . import state as st
from .camera import cam, snapshot_allowed
from .config import *  # noqa: F401,F403
from .display import lamp_output
from .sensors import sensors, snore_like
from .settings import RULES, calib_needed, mark_dirty, validate
from .sleep import must_leave_bed, tracker


app = Flask(__name__)

PAGE = """<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>수면 무드등</title>
<style>
:root{color-scheme:light}body{font-family:sans-serif;max-width:460px;margin:20px auto;padding:0 16px;background:#fff;color:#222}
fieldset{border:1px solid #ccc;border-radius:8px;margin:12px 0}
label{display:flex;justify-content:space-between;margin:10px 0}
button{padding:8px 14px;margin:4px 4px 0 0}
.g{display:grid;grid-template-columns:auto 1fr;gap:4px 12px;font-size:14px}.g b{font-weight:600}
small{color:#666}canvas{width:100%;height:120px;background:#f4f4f4;border-radius:6px}
.dot{display:inline-block;width:16px;height:16px;border-radius:50%;border:1px solid #888;vertical-align:middle;margin-right:6px}
input[type=range]{width:100%}#snap{width:100%;margin-top:6px}.ring b{color:#d23}
</style>
<h2>수면 무드등</h2>
<fieldset><legend>지금</legend><div class=g id=now>불러오는 중…</div></fieldset>
<fieldset><legend>지난 수면</legend><div class=g id=last>기록 없음</div><canvas id=chart width=400 height=120></canvas>
<small>막대 = 분당 뒤척임(초). 파랑 조용 · 주황 움직임 · 보라 휴대폰 · 빨간 띠 코골이 의심</small></fieldset>
<fieldset><legend>무드등</legend><div class=g id=lamp>-</div>
<label>켜기 <input type=checkbox id=lamp_on onchange="setLamp({lamp_on:this.checked})"></label>
<label>색상 <b id=hue_txt>-</b></label>
<input type=range id=hue min=0 max=1 step=0.01 onchange="setLamp({hue:+this.value,white:false})">
<div id=presets></div>
<label>밝기 <b id=bright_txt>-</b></label>
<input type=range id=bright min=0 max=100 step=1 onchange="setLamp({bright:this.value/100})">
<small>바꾸면 바로 적용 (30분 동안 자동 어둡게·끄기 멈춤). 앱 밝기 100% = LED 최대의 {MAX_PCT}%</small></fieldset>
<fieldset><legend>알람</legend><div class=g id=alarm_now>-</div>
<label>시각 <input type=time id=alarm></label><label>사용 <input type=checkbox id=alarm_on></label>
<div>반복 <span id=days></span></div><small>요일을 모두 끄면 한 번만 울리고 '사용'이 꺼져요</small>
<label>다시 알림 간격(분) <input type=number id=snooze_min min=1 max=30></label>
<label>다시 알림 횟수 <input type=number id=snooze_count min=0 max=10></label>
<label>선라이즈(분) <input type=number id=sunrise_min min=0 max=30></label>
<label>침대에서 일어나야 꺼짐 <input type=checkbox id=bed_off_alarm></label>
<button onclick="post('/api/snooze')">다시 알림</button><button onclick="post('/api/stop')">알람 끄기</button></fieldset>
<fieldset><legend>수면 자동</legend>
<label>누우면 켜고 잠들면 끄기 <input type=checkbox id=auto_sleep></label>
<label>밤 시간대 시작 <input type=time id=night_start></label>
<label>밤 시간대 끝 <input type=time id=night_end></label>
<label>잠듦 판정(조용한 분) <input type=number id=sleep_min min=5 max=40></label>
<button onclick="calibrate('empty')">빈 침대 측정</button><button onclick="calibrate('lying')">누운 상태 측정</button></fieldset>
<fieldset><legend>카메라 · 소리 (저장하지 않아요)</legend>
<label>카메라 사용 <input type=checkbox id=cam_on></label>
<label>소리 감지(코골이) 사용 <input type=checkbox id=mic_on></label>
<button onclick=snap()>카메라 각도 확인</button><small id=snapmsg></small><img id=snap hidden></fieldset>
<button onclick=save()>설정 저장</button>
<script>
const $ = id => document.getElementById(id);
const FORM = ['alarm','alarm_on','snooze_min','snooze_count','sunrise_min','bed_off_alarm',
              'auto_sleep','night_start','night_end','sleep_min','cam_on','mic_on'];
const PRESETS = {PRESETS};
const NAMES = [[15,'빨강'],[40,'주황'],[65,'노랑'],[95,'연두'],[150,'초록'],[185,'청록'],[200,'하늘'],[255,'파랑'],[290,'보라'],[335,'분홍'],[360,'빨강']];
const STATES = {empty:'비어 있음', awake:'누워 있음 (깨어 있음)', asleep:'수면 중', out:'잠시 일어남'};
const colorName = h => NAMES.find(([end]) => h * 360 % 360 < end)[1];
const hsl = h => `hsl(${Math.round(h * 360)},100%,50%)`;
let editingLamp = 0;

// 요일 체크박스와 색 버튼 만들기
'월화수목금토일'.split('').forEach((d, i) => $('days').insertAdjacentHTML('beforeend', `<label style="display:inline"><input type=checkbox id=d${i}>${d}</label> `));
PRESETS.forEach(h => addPreset(colorName(h), hsl(h), {hue:h, white:false, lamp_on:true}));
addPreset('흰색', '#fff', {white:true, lamp_on:true});
function addPreset(name, color, values) {
  const b = document.createElement('button');
  b.innerHTML = `<i class=dot style="background:${color}"></i>${name}`;
  b.onclick = () => setLamp(values);
  $('presets').append(b);
}

function table(el, rows) { el.innerHTML = rows.map(([k, v]) => `<span>${k}</span><b>${v}</b>`).join(''); }

async function setLamp(values) {        // 무드등은 저장 버튼 없이 바로 적용
  editingLamp = Date.now();
  await fetch('/api/state', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(values)});
  editingLamp = 0; load(false);
}

async function load(fillForm) {
  const s = await (await fetch('/api/state')).json(), v = s.live;
  if (fillForm) {
    FORM.forEach(k => { const e = $(k); if (e.type === 'checkbox') e.checked = s[k]; else e.value = s[k]; });
    for (let i = 0; i < 7; i++) $('d' + i).checked = s.alarm_days.includes(i);
  }
  if (Date.now() - editingLamp > 5000) {   // 버튼으로 바뀐 색·밝기도 화면에 반영 (조작 중이면 기다림)
    $('lamp_on').checked = s.lamp_on; $('hue').value = s.hue; $('bright').value = Math.round(s.bright * 100);
    $('hue_txt').textContent = s.white ? '흰색' : colorName(s.hue); $('bright_txt').textContent = Math.round(s.bright * 100) + '%';
  }
  const L = v.lamp;
  table($('lamp'), [['지금 나오는 빛', L.mode], ['색', `<i class=dot style="background:${L.swatch}"></i>${L.name}`], ['밝기', L.bright_pct + '%']]);
  const a = v.alarm;
  $('alarm_now').classList.toggle('ring', a.ringing);
  table($('alarm_now'), [['상태', a.ringing ? '울리는 중' : a.snooze_at ? `다시 알림 ${a.snooze_at}` : '대기'],
    ['다음 알람', a.next ? `${a.next} · ${a.repeat}` : '꺼짐'], ['남은 다시 알림', a.snooze_left + '회']]);
  const c = v.cam, snd = v.sound;
  table($('now'), [['기기 시각', v.now], ['상태', STATES[v.state] + (v.phone ? ' · 휴대폰 보는 중' : '')],
    ['압력', v.p === null ? '읽기 실패' : `${v.p} · 조용한 분 ${v.quiet} / ${s.sleep_min}`],
    ['카메라', c.ok ? `밝기 ${c.level} · 화면 빛 ${c.screen ? '있음' : '없음'} · 움직임 ${c.move ? '있음' : '없음'}` : (c.err || '꺼짐')],
    ['소리', !s.mic_on ? '꺼짐' : snd.level === null ? '읽기 실패' : `${snd.level} dB (배경 ${snd.floor} dB) · 최근 1분 소리 ${snd.count_1min}번 · 코골이 ${snd.snore_1min ? '같음' : '아님'}`],
    ['온습도', v.temp === null ? '-' : `${v.temp}°C · ${v.hum}%`],
    ['조도', v.light_pct === null ? '-' : `${v.light_pct}% · ${{room_on:'방 불 켜짐', dark:'어두움', day:'낮(밝음)'}[v.light_state]}`],
    ...(v.calib_needed ? [['압력 보정', '필요해요 (빈 침대·누운 상태 측정)']] : [])]);
  drawLast(s.last);
}

function drawLast(L) {
  if (!L) return;
  const f = x => x == null ? '-' : x;
  table($('last'), [['날짜', L.date], ['누움 → 잠듦', `${L.bed_in} → ${f(L.sleep_onset)} (${f(L.latency_min)}분)`],
    ['침대 벗어남', `${L.out_count}회 (마지막 ${f(L.out_time)})`], ['수면 추정', `${Math.floor(L.asleep_est_min / 60)}시간 ${L.asleep_est_min % 60}분`],
    ['밤중에 깸', L.wake_ups + '회'], ['누워서 휴대폰', f(L.phone_min) + '분'], ['코골이 의심', f(L.snore_min) + '분'],
    ['불 켠 채 누운 시간', f(L.light_on_min) + '분'], ['방 온습도', L.temp ? `평균 ${L.temp[0]}°C · ${L.hum}%` : '-']]);
  const g = $('chart').getContext('2d'), w = 400 / Math.max(1, L.minutes.length);
  g.clearRect(0, 0, 400, 120);
  L.minutes.forEach((sec, i) => {
    g.fillStyle = L.phone[i] ? '#9b59d0' : sec <= 3 ? '#4a6fd1' : '#e8892b';
    const h = Math.min(60, sec) / 60 * 100 + 2;
    g.fillRect(i * w, 120 - h, Math.max(1, w - 0.5), h);
    if (L.snore[i]) { g.fillStyle = '#d23'; g.fillRect(i * w, 4, Math.max(1, w - 0.5), 5); }
  });
}

async function post(url, body) {
  const r = await fetch(url, {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body || {})});
  const e = await r.json().catch(() => ({}));
  if (e.message) alert(e.message);
  if (e.errors) alert(JSON.stringify(e.errors));
  return r.ok && e.ok;
}

async function save() {
  const b = {};
  FORM.forEach(k => { const e = $(k); b[k] = e.type === 'checkbox' ? e.checked : e.type === 'number' ? +e.value : e.value; });
  b.alarm_days = [0, 1, 2, 3, 4, 5, 6].filter(i => $('d' + i).checked);
  if (await post('/api/state', b)) load(true);
}

async function calibrate(which) { if (await post('/api/calibrate', {which})) load(true); }

async function snap() {
  const r = await fetch('/api/snapshot');
  if (!r.ok) { $('snapmsg').textContent = ' ' + await r.text(); return; }
  $('snap').src = URL.createObjectURL(await r.blob()); $('snap').hidden = false;
  $('snapmsg').textContent = ' 베개와 얼굴이 가운데 오게 맞춰 주세요';
}

load(true); setInterval(() => load(false), 3000);
</script>""".replace("{MAX_PCT}", str(round(MAX_BRIGHT * 100))).replace("{PRESETS}", json.dumps(COLOR_PRESETS))


@app.route("/")
def index():
    return PAGE


@app.route("/api/state", methods=["GET"])
def get_state():
    try:
        with open(LOG_FILE, encoding="utf-8") as f:
            last = json.load(f)[-1]
    except Exception:
        last = None
    now = dt.datetime.now()
    sound_times = sensors.sound.last_minute()
    live = {
        "now": now.strftime("%Y-%m-%d %H:%M"), "state": tracker.state, "phone": tracker.phone_now,
        "p": None if sensors.p is None else round(sensors.p, 1), "quiet": tracker.quiet_streak,
        "cam": {"ok": cam.ok, "err": cam.err, "level": round(cam.level), "move": cam.move, "screen": cam.screen},
        "sound": {"level": None if sensors.sound.level is None else round(sensors.sound.level),
                  "floor": None if sensors.sound.floor is None else round(sensors.sound.floor),
                  "count_1min": len(sound_times), "snore_1min": snore_like(sound_times)},
        "temp": sensors.temp, "hum": sensors.hum,
        "light_pct": sensors.light_pct, "light_state": sensors.light_state(now),
        "calib_needed": calib_needed(), "lamp": lamp_output(), "alarm": alarm.status(now),
    }
    with st.lock:
        return jsonify({**st.S, "last": last, "live": live})


@app.route("/api/state", methods=["POST"])
def set_state():
    data = request.get_json(force=True, silent=True)
    if not isinstance(data, dict):
        return jsonify(ok=False, errors={"_": "JSON 객체여야 합니다"}), 400
    updates, errors = validate(data, RULES)
    if errors:
        return jsonify(ok=False, errors=errors), 400
    with st.lock:
        S = st.S
        if any(k in updates and updates[k] != S[k] for k in ("lamp_on", "hue", "bright", "white")):
            st.manual_until = time.monotonic() + MANUAL_HOLD_MIN * 60  # 직접 조작: 30분 동안 자동 어둡게·끄기 멈춤
        if "alarm" in updates and updates["alarm"] != S["alarm"]:
            st.last_fired_date = None  # 새 시각이면 오늘 다시 울릴 수 있게
        if updates.get("lamp_on") is False:
            st.morning_light_until = 0.0
        S.update(updates)
        if updates.get("alarm_on") is False:
            alarm.stop()
    mark_dirty()
    return jsonify(ok=True)


@app.route("/api/calibrate", methods=["POST"])
def calibrate():
    """빈 침대 / 누운 상태 압력을 3초 평균으로 저장"""
    which = (request.get_json(force=True, silent=True) or {}).get("which")
    if which not in ("empty", "lying"):
        return jsonify(ok=False, errors={"which": "empty 또는 lying"}), 400
    values = []
    for _ in range(30):
        if sensors.p is not None:
            values.append(sensors.p)
        time.sleep(0.1)
    if len(values) < 15:
        return jsonify(ok=False, message="압력센서 값을 읽을 수 없습니다"), 503
    with st.lock:
        st.S[f"{which}_level"] = round(sum(values) / len(values), 1)
        st.S[f"calib_{which}"] = True
        empty, lying = st.S["empty_level"], st.S["lying_level"]
    mark_dirty()
    result = {"ok": True, "empty": empty, "lying": lying}
    if st.S["calib_empty"] and st.S["calib_lying"] and lying < empty + 5:
        result["message"] = "누운 상태 값이 빈 침대 값보다 충분히 크지 않아요. 다시 측정하세요"
    return jsonify(result)


@app.route("/api/snapshot")
def snapshot():
    headers = {"Cache-Control": "no-store"}
    if not snapshot_allowed():
        return Response(f"각도 확인은 앱을 켜고 {SNAPSHOT_WINDOW_MIN}분 동안만 돼요 (사생활 보호)", 403, headers)
    jpg = cam.snapshot_jpeg() if st.S["cam_on"] else None
    if not jpg:
        return Response("카메라 영상이 없어요 (카메라 사용·USB 연결 확인)", 503, headers)
    return Response(jpg, mimetype="image/jpeg", headers=headers)


@app.route("/api/stop", methods=["POST"])
def api_stop():
    if alarm.press_stop(must_leave_bed()):
        return jsonify(ok=True, stopped=True)
    return jsonify(ok=True, stopped=False, message="침대에서 일어나야 꺼져요 (압력센서가 고장이면 알람 '사용'을 끄세요)")


@app.route("/api/snooze", methods=["POST"])
def api_snooze():
    result = alarm.press_snooze(must_leave_bed())
    message = {"snoozed": f"{st.S['snooze_min']}분 뒤 다시 울려요 (남은 다시 알림 {st.snooze_left}회)",
               "stopped": "다시 알림 횟수를 다 써서 알람을 껐어요",
               "keep": "다시 알림 횟수를 다 썼어요. 침대에서 일어나야 꺼져요",
               "idle": "지금 울리는 알람이 없어요"}[result]
    return jsonify(ok=True, result=result, message=message)
