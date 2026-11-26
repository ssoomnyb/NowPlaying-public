Now Playing Display

지금 재생 중인 곡을 화면에 띄우는 프로젝트. 음악 소스(Spotify 등)와 화면(Tab5, 웹 등)을 따로 바꿔 끼울 수 있게 만든다. 전체 설계: https://claude.ai/artifact/FycqAYn6v8yXAMBqs5xD7j

구조
core/ — 공용 코드. PC의 CPython 3.12와 Tab5의 MicroPython(UiFlow2)에서 둘 다 돌아야 한다.
model.py: NowPlaying dict 만들기·비교
engine.py: 조회 주기, 곡 변경 감지, 429·재시도, 토큰 갱신
layout.py: 1280×720 논리 좌표로 화면 배치
sources/: 음악 소스. base.py의 Source를 구현한다
targets/pc/ — PC 전용(CPython). 어댑터, 로컬 허브(웹서버)
targets/tab5/ — Tab5 전용(MicroPython). main.py, 어댑터, 렌더러
web/ — 허브가 제공하는 화면(PC 브라우저, iPhone Safari 공용)
tools/ — PC에서만 쓰는 도구(인증, 배포)
tests/ — pytest
core/ 작성 규칙 (가장 중요)
import는 json, time과 core 내부 모듈만 쓴다. typing, dataclasses, abc, pathlib, datetime, logging, requests는 쓰지 않는다.
네트워크, 파일, 시간, 화면은 직접 부르지 않고 주입받은 어댑터(http, store, clock, renderer)로 부른다.
데이터는 클래스 대신 dict로 다룬다. NowPlaying은 core/model.py의 함수로만 만든다.
HTTP 응답에서 필요한 필드만 꺼내고 원본은 버린다(기기 메모리 절약).
예외는 Exception으로 잡고, 화면에 보일 짧은 문구로 바꾼다.
core/를 고쳤으면 MicroPython에서도 도는지 직접 확인하고, 안 되는 문법은 없는지 답변에 적는다.
NowPlaying 필드

source, state(playing·paused·idle·error), track_id, title, artist, album, art_url, progress_ms, duration_ms, fetched_at(초), error

새 음악 소스 추가

core/sources/<id>.py에 Source를 구현한다: id, auth_kind, is_ready(), fetch(), refresh_auth(). 브라우저 로그인이 필요하면 tools/auth_<id>.py로 따로 만든다. 기기는 저장된 토큰만 쓴다. PC에서만 돌 수 있는 소스(예: Windows 미디어 세션)는 targets/pc/에 둔다.

명령
powershell
.venv\Scripts\activate
pytest                                         # 테스트
python -m targets.pc.hub --source fake         # 가짜 곡으로 허브 실행
python -m targets.pc.hub --source spotify      # 실제 Spotify로 실행
python tools\auth_spotify.py                   # PKCE 로그인, refresh token 저장

허브 화면은 http://localhost:8000 에서 본다(포트는 코드에 맞게 수정).

보안 (반드시 지킬 것)
secrets\ 폴더의 파일은 읽거나, 출력하거나, 커밋하지 않는다.
토큰과 client secret을 로그, 화면, 웹 응답에 넣지 않는다.
Spotify 권한(scope)은 user-read-currently-playing, user-read-playback-state만 쓴다.
허브는 읽기 전용 주소만 연다. 설정을 바꾸는 웹 주소는 만들지 않는다.
작업 방식
한 번에 한 단계씩 진행한다. 단계마다 pytest를 돌리고 완료 기준을 확인한 뒤 커밋한다.
새 기능을 만들 때는 fake 소스와 PC 허브에서 먼저 확인한다.
Tab5 업로드(tools\deploy_tab5.ps1)와 펌웨어 작업은 직접 실행하지 말고, 실행할 명령만 알려준다.
사용자 PC는 Windows다. 경로와 명령은 PowerShell 기준으로 쓴다.
현재 단계

1단계: 폴더 뼈대, fake 소스, PC 허브, 웹 화면 (Tab5는 11/27~12/1 도착 예정)