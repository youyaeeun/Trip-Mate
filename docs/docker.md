# Docker 실행 안내

FastAPI와 PostgreSQL을 함께 실행하도록 compose.yaml을 구성했다. 현재 PC에서 Docker 실행 파일을 찾지 못해 실제 컨테이너 실행 검증은 남아 있다.

## 최초 설치

[Docker Desktop Windows 설치 안내](https://docs.docker.com/desktop/setup/install/windows-install/)에 따라 Docker Desktop을 설치한다. WSL 2 구성 및 재부팅이 필요할 수 있다. Docker Desktop에서 Linux containers 엔진을 시작하고 PowerShell을 새로 연다.

## 시작

기존 PowerShell FastAPI를 Ctrl+C로 종료해 8000 포트를 비운다. 프로젝트 루트에서 다음 명령을 실행한다.

~~~powershell
Set-Location -LiteralPath 'C:\Users\Nextop\Documents\여행'
powershell -ExecutionPolicy Bypass -File .\start-docker.ps1
~~~

처음에는 이미지 다운로드와 패키지 설치 시간이 필요하다. 스크립트가 server/.env가 없을 때만 예시 파일을 복사한다. API 키가 없어도 시연 기능을 실행할 수 있다.

상태 확인 주소는 http://127.0.0.1:8000/health이며 database가 postgresql이어야 한다. API 문서는 http://127.0.0.1:8000/docs에서 연다. Android 디버그 앱의 기본 서버 주소는 http://127.0.0.1:8000이다. USB 휴대전화는 `adb -d reverse tcp:8000 tcp:8000`으로 PC의 서버에 연결한다.

PC에서 DB에 직접 연결할 때는 127.0.0.1의 5433 포트를 사용한다. 기존 로컬 PostgreSQL의 일반적인 5432 포트와 충돌을 줄이기 위해 선택했다. DB 이름·사용자는 tripmate, 로컬 개발용 비밀번호는 tripmate_local이다. 컨테이너 내부에서는 postgres의 5432 포트를 사용한다.

## 종료와 관리

~~~powershell
docker compose stop
docker compose start
docker compose ps
docker compose logs --tail 80 api
docker compose logs --tail 80 postgres
~~~

계정과 여행은 Docker 볼륨 tripmate_db에 저장된다. stop과 일반 down은 볼륨을 유지한다. down -v는 DB 볼륨을 삭제하므로 초기화할 때만 사용한다.

키를 나중에 server/.env에 넣은 뒤 docker compose restart api로 반영한다. 코드를 변경하면 시작 스크립트를 다시 실행해 이미지를 빌드한다.

기존 SQLite나 로컬 PostgreSQL의 데이터는 새 Docker DB에 자동 이관되지 않는다. 기존 SQLite에는 server/migrate_sqlite.py를 사용할 수 있다. 로컬 PostgreSQL에 보관한 여행이 있다면 해당 서버의 연결 정보에 맞춰 백업·복원을 수행해야 한다.

[Compose 상태 검사와 시작 순서](https://docs.docker.com/compose/how-tos/startup-order/)
