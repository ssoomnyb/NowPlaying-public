# Tab5 외부 글꼴(.vlw) 사용 가능 여부 확인 (기기 전용, PC에서는 돌지 않는다).
# M5.Lcd에 loadFont/unloadFont가 있는지, 글꼴 관련 메서드 이름, 기기에 있는 글꼴 파일, 남은 메모리를 찍는다.
# 화면에는 그리지 않는다. 토큰·config.json은 읽지 않는다.
#
# 실행 (PowerShell, 프로젝트 루트에서):
#   python -m mpremote connect COM4 resume run tools\check_tab5_loadfont.py
#   (앱은 멈춘다. 끝나면 .\tools\run_tab5.ps1 -Port COM4)
import gc
import os
import M5

FONT_EXTS = (".vlw", ".bin", ".ttf")
ROOTS = ("/flash", "/system")
MAX_DEPTH = 2   # 시작 폴더 아래 2단계까지 (예: /flash/a/b/x.vlw)
S_IFDIR = 0x4000

lcd = M5.Lcd

# 1. 글꼴 메서드
print("loadFont", hasattr(lcd, "loadFont"))
print("unloadFont", hasattr(lcd, "unloadFont"))
names = [n for n in dir(lcd) if "font" in n.lower()]
print("font 메서드:", ", ".join(sorted(names)) if names else "없음")


# 2. 글꼴 파일
def _is_dir(path):
    try:
        return (os.stat(path)[0] & S_IFDIR) != 0
    except OSError:
        return False


def _size(path):
    try:
        return os.stat(path)[6]
    except OSError:
        return -1


def walk(path, depth, found):
    try:
        entries = os.listdir(path)
    except OSError as e:
        print("  못 읽음:", path, type(e).__name__, e)
        return
    for name in entries:
        full = path + "/" + name
        if _is_dir(full):
            if depth < MAX_DEPTH:
                walk(full, depth + 1, found)
        else:
            low = name.lower()
            for ext in FONT_EXTS:
                if low.endswith(ext):
                    found.append((full, _size(full)))
                    break


for root in ROOTS:
    found = []
    if not _is_dir(root):
        print(root, ": 폴더 없음")
        continue
    walk(root, 0, found)
    print(root, "글꼴 파일:")
    if not found:
        print("  없음")
    for p, sz in found:
        print("  %s  %d bytes" % (p, sz))

# 3. 메모리
gc.collect()
print("mem_free", gc.mem_free())
