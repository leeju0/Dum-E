# Dum-E

**Dum-E**는 일상 속 궁금증을 간편하게 해결할 수 있는 로컬 AI 챗봇이다.

- 냉장고에 3주 이상 둔 귤, 먹어도 될까?
- 겨울철 난방 온도는 몇 도가 적당하지?

이런 질문이 떠올랐을 때 휴대폰을 켜지 않고도 바로 대화할 수 있는 AI가 필요했다.

## Dum-E?

**Dum-E**라는 이름은 영화 《아이언맨》에서 토니 스타크가 어릴 때 만든 로봇 팔 **Dumb-E**에서 따왔다.

> “If you douse me again, and I’m not on fire, I’m donating you to a city college.”
>
> — 토니 스타크, [《아이언맨》(2008)](https://clip.cafe/iron-man-2008/day-11-test-37-configuration-2-0-for-lack-of-a-better-option-dummy-is-still-on-fire-safety-if-you/)

<img width="500" alt="아버지의 작업실에서 직접 만든 로봇 팔 Dumb-E 옆에 앉은 어린 토니 스타크" src="assets/dum-e.webp" />

<sub>어린 토니 스타크와 Dumb-E · [사진 출처](https://en.namu.wiki/w/%EB%8D%A4-E)</sub>

## 주요 기능

- **실시간 채팅** · 답변이 생성되는 대로 읽을 수 있고, 원할 때 응답을 멈출 수 있다.
- **음성 입력** · 말하는 동안 입력창에서 한국어로 받아쓴 내용을 확인할 수 있다. 2초간 말이 없으면 자동으로 전송하고, 마이크 버튼을 다시 누르면 보내기 전에 수정할 수 있다.
- **웹 검색** · 검색을 켜 두면 최신 정보가 필요할 때 Dum-E가 웹을 검색한다. 답변에 참고한 사이트도 직접 열어 볼 수 있다.
- **장기 기억** · 새 채팅에서도 이전 대화의 요약을 참고해 답한다. 저장된 기억은 설정에서 확인하고 삭제할 수 있다.
- **사용자 정보와 맞춤 답변** · 대화에서 알려 준 이름과 호칭, 직업, 취향과 관심사, 가치관, 일하거나 배우는 방식을 기억한다. 질문과 관련된 정보를 참고하고, 선호하는 말투와 답변 형식에 맞춰 답한다.
- **메시지 대기열** · 답변을 기다리는 동안 다음 질문을 미리 보내고, 대기 중인 질문의 순서를 바꿀 수 있다.
- **이름 설정** · Dum-E를 부를 이름을 직접 정할 수 있다.
- **모델 관리** · 기본 모델을 설치하거나 직접 받은 모델을 선택할 수 있다. 채팅·임베딩·음성 인식 모델을 따로 또는 함께 불러오고 내릴 수 있다.

## 사용 기술

**LLM 에이전트** · Gemma 4를 MLX로 로컬에서 실행한다. 매 대화마다 웹 검색 필요 여부를 판단하고, 최근 대화와 장기 기억, 사용자 정보를 바탕으로 문맥을 구성해 답변을 생성한다.

**메모리 시스템** · 대화를 턴 단위로 요약하고 사용자 정보와 선호를 추출해 SQLite에 저장한다. [DGIST 연구진의 이진 벡터 검색 연구](https://doi.org/10.1109/PACT65351.2025.00039)를 참고해 대화 요약의 E5 임베딩을 HD-Bin으로 압축한다. 해밍 거리로 현재 질문과 관련된 기억을 찾아 [검색 증강 생성(RAG)](https://arxiv.org/abs/2005.11401)에 활용한다.

**음성 인식** · Whisper Large V3 Turbo 4비트 모델을 MLX로 실행한다. 음성은 Mac에서 처리하고 녹음 파일은 저장하지 않는다.

**인앱 브라우저** · Tauri의 `WebviewWindowBuilder`로 화면에 표시되지 않는 시크릿 모드 웹뷰를 생성한다. 웹뷰에서 JavaScript로 Google 검색 결과와 웹페이지 본문을 추출하고, `eval_with_callback`으로 결과를 Rust에 전달한다.

## 실행

Apple Silicon Mac에서 Xcode 명령줄 도구, Rust, Node.js 24와 npm, Python 3.10 이상을 준비한다. 프로젝트 폴더에서 다음 명령을 실행한다.

```sh
npm ci
python3 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt
DUME_PYTHON="$PWD/.venv/bin/python" npm run tauri dev
```
