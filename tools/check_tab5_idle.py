# Tab5 대기 화면(도는 레코드판) 확인 (기기 전용, PC에서는 돌지 않는다).
# 실제 M5.Lcd로 대기 화면을 그리고 20초 동안 앱과 같은 간격(33ms)으로 돌린다.
# fillArc 등 쓰는 함수가 있는지, 한 프레임에 몇 ms 걸리는지 찍는다. 화면도 눈으로 본다.
#
# 실행 (PowerShell, 프로젝트 루트에서. 실행 중인 앱은 멈춘다):
#   .\tools\deploy_tab5.ps1 -Port COM4        # 새 renderer.py, layout.py 먼저 올리기
#   python -m mpremote connect COM4 resume run tools\check_tab5_idle.py
# 끝나면 앱 다시 띄우기: .\tools\run_tab5.ps1 -Port COM4
import sys, time, gc, M5
for k in list(sys.modules):
    if k.split(".")[0] in ("core", "targets"):
        sys.modules.pop(k)   # resume이라 옛 모듈이 남아 있을 수 있다
from core.layout import LAYOUT
from core.model import make
from targets.tab5 import renderer as R

lcd = M5.Lcd
for name in ("fillCircle", "drawCircle", "fillArc"):
    print(name, hasattr(lcd, name))

r = R.Renderer()
r.begin(LAYOUT)
t0 = time.ticks_ms()
r.render(make("fake", "idle", fetched_at=time.time()))
print("first draw ms", time.ticks_diff(time.ticks_ms(), t0))
print("disc", r._disc is not None)

gc.collect()
m0 = gc.mem_free()
draws, total, worst = 0, 0, 0
last = time.ticks_ms()
end = time.ticks_add(last, 20000)
while time.ticks_diff(end, time.ticks_ms()) > 0:
    now = time.ticks_ms()
    ms = min(max(0, time.ticks_diff(now, last)), 100)
    last = now
    a = time.ticks_ms()
    if r.tick(ms):
        d = time.ticks_diff(time.ticks_ms(), a)
        draws += 1
        total += d
        worst = max(worst, d)
    time.sleep_ms(33)
print("draws", draws, "avg ms", (total / draws) if draws else 0, "worst ms", worst)
gc.collect()
print("mem", m0, "->", gc.mem_free())
print("화면: 판이 매끄럽게 도는지, 줄무늬가 지저분하게 남지 않는지 봐 주세요.")
