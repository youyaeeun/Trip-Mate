# Trip Mate Material 3 디자인 참고

## 목표

전국 여행의 조건 수집, 일정 확인, 지도 탐색, 과거 여행 조회를 모바일에서 자연스럽게 연결한다. Compose 화면은 Android의 Material 3 컴포넌트를 사용한다. Apple HIG의 시각적 위계와 접근성 원칙을 화면 구성에 적용한다.

## 화면 구성

| 화면 | 구성과 동작 |
| --- | --- |
| 로그인·회원가입 | 흰 배경, Trip Mate 위의 비행기 아이콘, 이메일·비밀번호 입력, 하늘색 주요 버튼 |
| 홈 | 상단 여행 사진, 새 여행 시작, 다가오는 여행 또는 최근 여행 |
| 여행 계획 | Gemini 질문과 사용자 답변의 대화, 답변 선택 칩, 조건 요약 확인 |
| 일정 | 날짜 선택, 방문 번호와 시간순 장소 목록, 이동 시간, 하루 비용과 일행 총비용 |
| 지도 | Leaflet과 OpenStreetMap, 일정과 같은 방문 번호 마커, 지도 아래 장소 목록 |
| 장소 상세 | 하단 시트에서 주소가 제공된 경우 표시하고 정보 출처, 조회 시각, 운영시간, 방문 완료·고정을 확인 |
| 변경 확인 | 변경 이유, 전후 일정, 확정 버튼 |
| 여행 기록 | 여행 연도·지역 필터, 저장된 확정 일정과 버전 이력 |
| 설정 | 로그인 이메일과 로그아웃 |

하단 메뉴는 홈, 여행 계획, 여행 기록, 설정이다. 선택한 메뉴의 벡터 아이콘을 하늘색 원으로 표시한다. 홈의 새 여행 버튼은 여행 계획으로 이동한다. 여행 상세에서는 일정, 지도, 일정 수정, 변경 기록을 전환한다. 변경안 확정처럼 중요한 작업은 화면당 하나의 주요 버튼으로 표시한다.

## 시각 체계

- MaterialTheme의 colorScheme, typography, shapes를 공통으로 사용한다. 직접 지정한 색은 테마 토큰으로 이동한다.
- 흰 배경과 하늘색(#0877AB)의 단일 라이트 테마를 사용한다. 하늘색은 주요 버튼, 선택된 메뉴, 지도 방문 번호에 적용한다. 오류·미확인·조회 실패 상태는 문구로 표시한다.
- 홈 사진은 첨부 순서대로 지리산 연못, 지리산 단풍, 경주를 보여 준다. 앱을 다시 열면 다음 사진으로 바뀌며, 메뉴 이동이나 화면 재구성 중에는 현재 사진을 유지한다.
- 화면 제목은 headlineMedium, 영역 제목은 titleLarge, 방문 장소명은 titleMedium을 사용한다. 본문, 출처와 조회 시각은 정보 위계에 맞춰 bodyLarge, bodyMedium, bodySmall로 표시한다.
- 화면 좌우 여백은 20dp, 주요 요소 사이 간격은 16dp를 프로젝트 기본값으로 제안한다. 숫자는 Material 3 의무 규격이 아닌 프로젝트 선택이다.
- 동적 글자 크기와 긴 한국어 지명에 대응한다. 주요 버튼과 선택 영역은 최소 48dp 터치 영역을 확보한다.

## 컴포넌트 적용

- Scaffold와 TopAppBar로 상태 표시줄·내비게이션 영역을 처리한다.
- Surface는 요약 영역에 쓰고 ListItem은 여행 기록과 방문 순서를 반복해서 표시하는 데 사용한다.
- Android 날짜·시간 선택기로 여행 조건을 편집한다. FilterChip은 여행 일자, 관심사, 예산 기준과 연도 필터를 표시한다.
- ModalBottomSheet로 지도에서 선택한 장소를 표시한다.
- 상단 선형 진행 표시와 단계 텍스트로 검색·생성·검증 진행을 표현한다.
- 화면 내 배너에 요청 실패와 오프라인 상태를 표시한다.

## 확인 기준

Pixel 10 AVD의 1080×2424 화면과 420dpi를 기준으로 삼는다. 글자 크기 확대, 키보드 표시, 긴 장소명, 로딩·빈 목록·오프라인 상태를 확인한다. 지도에는 제공자 표기와 이용약관에 필요한 출처를 유지한다. 시연 데이터와 실제 조회 데이터는 사용자가 식별할 수 있게 표시한다.

## 적용한 로컬 Apple HIG

- 정보 위계와 화면 폭 대응은 [Layout](../skills/apple-design-skill-main/references/hig/layout.md#visual-hierarchy)을 참고했다.
- 흰 글자와 하늘색 주요 버튼의 대비는 4.96:1이다.
- 하단 메뉴의 이동 역할은 [Tab bars](../skills/apple-design-skill-main/references/hig/tab-bars.md#best-practices)를 참고했다.
- 장소 상세의 닫기·저장 동작은 [Sheets](../skills/apple-design-skill-main/references/hig/sheets.md#best-practices)를 참고했다.

## 공식 참고

- [Material Design 3](https://m3.material.io/)
- [Material 3 Compose](https://developer.android.com/develop/ui/compose/designsystems/material3)
- [Material 3 컴포넌트](https://m3.material.io/components)
- [Material 3 색상](https://m3.material.io/styles/color/overview)
- [Material 3 타이포그래피](https://m3.material.io/styles/typography/overview)
