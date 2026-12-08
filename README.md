# SafeWard
요양병원 라운딩 중 낙상 위험 요인 변화 자동 감지 서비스 — 팀 작동은 하조

## 폴더
| 폴더 | 내용 | 담당 |
|---|---|---|
| server/ | Flask API, DB, 녹화·사람 가림 | 김상훈, 김헌 |
| model/ | YOLO 학습 코드, 평가 스크립트 (가중치 .pt는 커밋 금지) | 손선아 |
| data/ | 데이터 설명만 커밋, 원본 이미지는 공유 드라이브 | 김유종 |
| frontend/ | 모바일 웹 화면 | 김나라 |
| docs/ | 기획서·요구사항·화면설계서·API 명세 | 김상훈 |

## 실행
```bash
python -m venv venv
venv\Scripts\activate        # 맥/리눅스: source venv/bin/activate
pip install -r requirements.txt
cd server
python app.py                # http://localhost:5000/api/health → {"ok": true}
```

## 작업 규칙
1. main에 직접 push 금지. 기능마다 브랜치: `feat/frame-api`, `fix/blur` 처럼.
2. 작업 시작 전 `git pull origin main`.
3. 끝나면 Pull Request → 1명 이상 확인 후 merge.
4. 환자·병실 실사진, 녹화 영상, API 키는 절대 커밋하지 않는다.
