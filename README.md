# AI 체스 코치 (살아있는 체스 책)

Windows PC 로컬 환경에서 **Stockfish + Maia-2 + Gemini API**를 결합해, 내 체스 수준(`초보 / 중수 / 고수` 및 체스닷컴 600~2200 레이팅 맞춤)에 맞춰 **체스 책처럼 오프닝 아이디어와 전략적 플랜을 설명**해 주고, 탐구한 라인을 바로 **오프닝 레퍼토리**에 저장해 **SM-2 드릴 + Maia-2 스파링**으로 복습하는 개인용 체스 학습 앱입니다.

---

## 가장 쉬운 실행 방법 — Windows 포터블 패키지 (추천)

`main` 브랜치가 업데이트될 때마다 GitHub Actions가 **포터블 Python 3.12 + 백엔드 + 빌드된 웹 UI + 공식 Windows Stockfish**를 한 번에 묶어 **GitHub Releases (`latest`)**에 자동 업로드합니다.

1. GitHub 저장소의 **Releases → `latest`**에서 `ai-chess-coach-windows.zip`을 내려받아 압축을 풉니다.
2. 최초 1회 `.env.example`을 `.env`로 복사하고 [Google AI Studio](https://aistudio.google.com/apikey)에서 발급받은 `GEMINI_API_KEY`를 입력합니다.
3. *(선택)* Maia-2 인간 예측·스파링을 쓰려면 동봉된 **`install_maia.bat`**을 한 번 더블클릭합니다.
4. **`start.bat`**을 더블클릭하면 **자동으로 최신 버전을 확인·업데이트**한 뒤 브라우저가 `http://127.0.0.1:8000`으로 열립니다.

> **자동 업데이트 안내:**
> - 앞으로는 새 zip을 직접 받을 필요 없이 `start.bat` 실행 시 자동으로 업데이트됩니다. (수동 강제 업데이트는 `update.bat` 더블클릭, 자동 확인 끄기는 `.env`에 `AUTO_UPDATE=false`)
> - 업데이트 시 **`.env`**, **내 레퍼토리 DB(`data/chess_coach.db`)**, 그리고 의존성이 바뀌지 않은 경우 **설치된 Maia-2 런타임**까지 모두 그대로 유지됩니다.
> - *(Maia-2까지 아예 zip에 포함된 올인원 빌드가 필요하면 GitHub Actions → `Build & Release Windows Portable App` → `Run workflow`에서 `include_maia: true`를 선택해 실행할 수 있습니다.)*

---

## 개발자용 수동 설치 (소스에서 직접 실행)

### 1. Python 백엔드 설치 (Python 3.10~3.12)
```powershell
cd backend
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev]"
```
- Maia-2 추가 설치(선택): `pip install maia2`

### 2. Stockfish 실행 파일 배치
1. [Stockfish 공식 다운로드](https://stockfishchess.org/download/windows/)에서 Windows용 `.exe`를 내려받습니다.
2. 프로젝트 루트의 `bin/stockfish.exe` 경로에 넣거나 `.env`의 `STOCKFISH_PATH`에 경로를 지정합니다.

### 3. 프론트엔드 빌드 및 실행
```powershell
cd frontend
npm install
npm run build
cd ..
.\start.bat
```

---

## 주요 기능

- **내 수준 맞춤 설정 (상단 바):** `초보(900)` / `중수(1200)` / `고수(1700)` 프리셋 또는 체스닷컴 점수(600~2200) 직접 입력 → Gemini 해설 깊이, Maia-2 대상 Elo, 리체스 클럽 통계 구간, 자동 생성 챕터 깊이가 함께 연동되며 SQLite에 자동 저장됩니다.
- **Lichess Study 스타일 챕터 연구실 (3컬럼):** 왼쪽 사이드바에서 연구(Study)별 챕터를 목록으로 관리하고, 가운데 보드에서 키보드 `←`/`→` 및 클릭 가능한 체스 책 기보·주석 노트를 넘겨보며 학습할 수 있습니다. (기존 v1 DB는 실행 시 자동으로 `기본 챕터`로 안전하게 마이그레이션됩니다.)
- **대화형 AI 레퍼토리 설계 (2단계 자동 생성):** 오른쪽 `레퍼토리 설계` 탭에서 원하는 오프닝과 스타일을 대화로 상담하면 AI가 선택지와 상대 대응을 비교하고 **챕터 설계안(체크리스트)**을 제안합니다. 원하는 챕터만 선택해 **`선택한 챕터 자동 생성`**을 누르면 `python-chess` + Stockfish + Maia-2로 합법 라인과 현실적인 사이드라인을 확장한 뒤, 체스 책 스타일 한국어 해설과 보드 화살표를 자동으로 채워줍니다.
- **포지션 코치 & 엔진 분석:** 보드 아래 콤팩트 Stockfish/Maia 요약 바(클릭 시 상세 확장), **"사람이 속기 쉬운 함정 수"** 감지, 원클릭 AI 코치 버튼 4종(`이 포지션 플랜`, `후보수 비교`, `자주 나오는 전술·함정`, `책 스타일 요약 만들기`) 및 자유 질문.
- **챕터별 드릴 연습 & Maia 스파링:** 사이드바의 **`이 챕터 드릴하기`** 또는 드릴 탭의 연구/챕터 필터로 원하는 챕터만 집중 복습할 수 있습니다. SM-2 간격 반복, 대안 수 감점 없음, 오답 시 저장된 아이디어 노트 우선 표시 + `왜 내 수가 아쉬운지 AI에게 묻기`, 라인 완료 후 `여기서 Maia와 이어두기`.
