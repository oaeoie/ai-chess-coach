# AI 체스 코치 (살아있는 체스 책)

Windows PC 로컬 환경에서 **Stockfish + Maia-2 + Gemini API**를 결합해, 내 체스 수준(`초보 / 중수 / 고수` 및 체스닷컴 600~2200 레이팅 맞춤)에 맞춰 **체스 책처럼 오프닝 아이디어와 전략적 플랜을 설명**해 주고, 탐구한 라인을 바로 **오프닝 레퍼토리**에 저장해 **SM-2 드릴 + Maia-2 스파링**으로 복습하는 개인용 체스 학습 앱입니다.

---

## Windows 초기 설치 (최초 1회)

### 1. Python 백엔드 설치 (Python 3.10~3.12)
```powershell
cd backend
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev]"
```

- **Maia-2 인간 예측 엔진(선택·권장):**
  ```powershell
  pip install maia2
  ```
  *(설치하지 않아도 앱은 정상 실행되며, 설치 시 1100~1900 인간 예측과 드릴 후 Maia 스파링이 활성화됩니다.)*

### 2. Stockfish 실행 파일 배치
1. [Stockfish 공식 다운로드](https://stockfishchess.org/download/windows/)에서 Windows용 `.exe`를 내려받습니다.
2. 프로젝트 루트의 `bin/stockfish.exe` 경로에 넣거나, `.env` 파일의 `STOCKFISH_PATH`에 경로를 지정합니다.

### 3. Gemini API 키 설정
1. `.env.example`을 `.env`로 복사합니다.
2. [Google AI Studio](https://aistudio.google.com/apikey)에서 발급받은 키를 `.env`의 `GEMINI_API_KEY=` 뒤에 입력합니다.
   *(기본 모델은 `gemini-helium`이며 `.env`의 `GEMINI_MODEL`로 언제든 바꿀 수 있습니다.)*

### 4. 프론트엔드 빌드 (이미 `backend/static`이 빌드되어 있다면 생략 가능)
```powershell
cd frontend
npm install
npm run build
```

---

## 실행 방법

프로젝트 루트에서 **`start.bat`**을 더블클릭하거나 PowerShell에서 실행합니다.

```powershell
.\start.ps1
```

브라우저가 자동으로 `http://127.0.0.1:8000`으로 열립니다.

---

## 주요 기능

- **내 수준 맞춤 설정 (상단 바):** `초보(900)` / `중수(1200)` / `고수(1700)` 프리셋 또는 체스닷컴 점수(600~2200) 직접 입력 → Gemini 해설 깊이, Maia-2 대상 Elo, 리체스 클럽 통계 구간이 함께 연동되며 SQLite에 자동 저장됩니다.
- **탐구 보드:** ECO 오프닝 검색, PGN/FEN 불러오기, Stockfish(객관적 최선) + Maia-2(인간 예측) + **"사람이 속기 쉬운 함정 수"** 감지, 원클릭 AI 코치 버튼 4종(`이 포지션 플랜`, `후보수 비교`, `자주 나오는 전술·함정`, `책 스타일 요약 만들기`) 및 자유 질문.
- **레퍼토리 트리:** 1수 시작 오프닝 트리 저장, 한 포지션 내 주 라인/대안 라인 다중 저장 및 순서 변경, 트랜스포지션(같은 포지션) 참고 배지, PGN 가져오기/내보내기.
- **드릴 연습 & Maia 스파링:** SM-2 간격 반복 복습, 저장된 대안 수는 감점 없이 재시도 안내, 오답 시 저장된 아이디어 노트 우선 표시 + `왜 내 수가 아쉬운지 AI에게 묻기`, 라인 완료 후 `여기서 Maia와 이어두기` 및 `탐구 보드에서 분석하기`.
