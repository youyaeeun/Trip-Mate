# 구현 상태

2026-11-13 변경 기준이다. 최신 사용자 요청을 원본 기획서의 부산 제한보다 우선한다.

| 요청 | 현재 상태 |
| --- | --- |
| 전국 | 서버 목적지·좌표 제약과 앱 목적지 입력, 카카오 검색에 목적지를 반영했다. 여행 기간은 1~3일이다. |
| 실제 지도 | Leaflet과 OpenStreetMap 타일 지도를 연결했다. 타일 이용 정책을 준수하고 출처를 표시한다. |
| Gemini 일정 | Gemini가 장소 ID·방문 시각·체류시간을 제안하고 서버가 검증한다. 최대 3회 수정한다. 키 설정과 실호출 검증이 필요하다. |
| 디자인 | material3-design.md에 화면별 Material 3 적용 명세를 작성했다. 전체 화면 재디자인은 남아 있다. |
| PostgreSQL | 조사 시 DATABASE_URL이 설정되지 않아 SQLite가 기본 DB였다. 서버 상태 API에서 DB 종류를 표시하고 server/migrate_sqlite.py 이관 도구를 추가했다. 실제 PostgreSQL 실행·이관 검증은 남아 있다. |
| 질문 수집 | 확인된 조건과 추가 답변을 전달하고 Gemini가 누락 정보의 후속 질문을 작성한다. |
| 과거 여행 | 기존 Trip·Version 테이블은 날짜에 따른 자동 삭제 없이 저장한다. 과거 일정 조회 API는 있다. 앱에서 연도와 지역으로 여행을 검색할 수 있다. |
| 장소 검증 | 선택 장소를 카카오에서 이름으로 재검색해 ID·좌표를 대조한다. 독립된 다른 제공자와의 교차검증은 남아 있다. |
| 기획서 평가 | 기존 통합 테스트와 별도로 20건 조건·10건 변경 평가, 실제 API 품질 검증이 남아 있다. |

실제 서비스 키는 server/.env에서 관리한다. GEMINI_API_KEY, GEMINI_MODEL, KAKAO_REST_API_KEY를 사용한다. 키가 없으면 기존 시연 경로가 일부 유지되므로 실제 서비스 완료로 판단하면 안 된다.

기존 README의 OpenAI 설정은 Gemini 설정으로 대체한다. 지도 탭은 실제 지도로 변경되었다. PostgreSQL 연결은 루트 compose.yaml과 DATABASE_URL로 설정하며 기존 SQLite 데이터 이관은 별도 작업이 필요하다.

참고 자료는 [Material 3 디자인 명세](material3-design.md), [Gemini 구조화 출력](https://ai.google.dev/gemini-api/docs/structured-output), [OpenStreetMap 타일 정책](https://operations.osmfoundation.org/policies/tiles/)이다.
