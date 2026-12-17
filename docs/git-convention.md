# git 컨벤션

inbody-signal의 브랜치, 커밋, PR 규칙이다. 사람과 에이전트가 모두 따른다.

- 코디네이터용 절차: `.claude/skills/`의 `git-branch-naming`, `git-commit`, `git-pr` 스킬
- Codex 워커는 구현만 한다. 커밋, push, PR은 코디네이터가 맡는다.
- 규칙을 바꾸면 이 문서와 스킬을 함께 고친다.

## 1. 브랜치

```
작업 브랜치 ──PR(rebase)──▶ dev ──PR(merge commit, 배포할 때)──▶ main
```

| 브랜치 | 역할 | 바꾸는 방법 |
|---|---|---|
| `main` | 배포되는 코드 | `dev → main` PR만. merge commit으로 병합 |
| `dev` | 개발 통합. GitHub 기본 브랜치 | 작업 브랜치 PR만. rebase로 병합 |
| 작업 브랜치 | 작업 하나 | `dev`에서 만든다 |

- `dev`와 `main`에는 직접 커밋·push하지 않는다. `.githooks/pre-push`가 막는다(클론마다 `git config core.hooksPath .githooks`).
- `dev → main`을 rebase로 병합하지 않는다. `main`에 커밋이 새로 만들어져 `dev`와 이력이 갈라진다.
- 병합은 사용자가 요청했을 때만 한다.

### 작업 브랜치 이름

```
<type>/<scope>/<설명>
```

| 예 | 작업 |
|---|---|
| `feat/collector/g2b-bids` | 나라장터 입찰공고 수집 |
| `fix/web/source-link` | 원문 링크가 열리지 않는 버그 |
| `docs/plan/signal-rules` | 판정 기준 문서 |
| `chore/agents/git-skills` | git 스킬 추가 |

- `<type>`, `<scope>`는 아래 커밋 규칙과 같다. 커밋 `feat(web): ...`와 브랜치 `feat/web/...`가 그대로 대응한다.
- 커밋에서는 scope를 생략할 수 있지만 브랜치에서는 반드시 쓴다(예: `ci/collector/test-on-pr`).
- **항상 세 단계로 만든다.** git은 `feat/web` 브랜치가 있으면 `feat/web/...`를 만들 수 없고, 그 반대도 안 된다.
- `<설명>`은 영어 kebab-case 2~4단어다. 소문자, 숫자, `-`만 쓰고 전체 60자 이내로 한다.
- 사용자 이름 접두어는 붙이지 않는다.
- 만들기: `git fetch origin && git switch -c <이름> origin/dev`
- Orca: `orca worktree create --branch <이름> --base-branch origin/dev`로 만든다. `--branch`를 빼면 Orca가 설정된 접두어를 붙인다. Codex 워커는 이 worktree에 `worker-start --worktree branch:<이름>`으로 띄운다.

## 2. 커밋 메시지

```
<type>(<scope>): <한국어 요약>

<본문: 왜 → 무엇>
```

- 요약: 50자 이내, 마침표 없음. "~ 추가", "~ 수정", "~ 변경", "~ 삭제"처럼 끝낸다.
- 본문: 왜 바꿨는지를 먼저, 무엇을 바꿨는지를 다음에 쓴다. 한 줄 72자 이내. 요약만으로 이유가 보이면 생략한다.
- Refs 줄과 서명 줄(`Co-Authored-By` 등)은 붙이지 않는다. 관련 문서는 PR 본문 "관련 문서"에 적는다.
- 하나의 논리적 변경을 커밋 하나로 만든다. 작업 PR은 rebase로 병합하므로 커밋이 그대로 `dev`와 `main`에 남는다.
- "리뷰 반영", "wip", "수정"처럼 내용을 알 수 없는 메시지는 쓰지 않는다.

### type

| type | 언제 쓰나 | 예시 |
|---|---|---|
| `feat` | 사용자가 쓸 수 있는 새 기능을 추가하거나 기능 동작을 바꿀 때 | `feat(collector): 나라장터 사전규격 수집 추가` |
| `fix` | 의도와 다르게 동작하던 버그를 고칠 때 | `fix(web): 발표일이 하루 늦게 보이는 문제 수정` |
| `refactor` | 동작은 그대로 두고 코드 구조만 바꿀 때 | `refactor(signal): 판정 규칙을 별도 모듈로 분리` |
| `test` | 테스트만 추가·수정할 때 | `test(signal): 같은 사업 묶기 테스트 추가` |
| `docs` | 문서만 바꿀 때(계획, AGENTS.md, README) | `docs(plan): 우선순위 판정 기준 추가` |
| `style` | 동작과 관계없는 코드 모양만 바꿀 때(들여쓰기, 포매터 적용) | `style(web): 포매터 적용` |
| `perf` | 성능을 개선할 때 | `perf(collector): 변경된 자료만 다시 파싱하도록 변경` |
| `build` | 빌드 설정, 의존성 | `build(collector): HTML 파서 의존성 추가` |
| `ci` | GitHub Actions 같은 CI 설정 | `ci: PR마다 테스트 실행 추가` |
| `chore` | 위에 없는 잡무(스킬, 훅, 에이전트 설정, `.gitignore`) | `chore(agents): pre-push 훅에 dev 차단 추가` |

헷갈리는 경우:

| 상황 | type |
|---|---|
| 기능을 만들면서 테스트도 함께 씀 | `feat` (테스트만 바꿀 때만 `test`) |
| 버그를 고치면서 구조도 크게 바꿈 | `fix`와 `refactor` 커밋으로 나눈다 |
| AGENTS.md 글만 바꿈 | `docs(agents)` |
| 스킬, 훅, `settings.json`을 바꿈 | `chore(agents)` |

### scope

| scope | 대상 |
|---|---|
| `collector` | 출처별 수집, 원본 저장 |
| `signal` | 중복 제거, 같은 사업 묶기, 판정 |
| `web` | 사이트 화면과 서버 |
| `data` | 시연 데이터, 원본 샘플 |
| `req` | 요구사항 문서(`docs/requirements/`) |
| `plan` | 계획·설계 문서(`docs/plans/`) |
| `adr` | 결정 기록(`docs/adr/`) |
| `research` | 자료조사(`docs/research/`) |
| `slides` | 발표 자료 |
| `agents` | AGENTS.md, CLAUDE.md, 이 문서, 스킬, 훅, 에이전트 설정 |

여러 곳에 걸치면 가장 중심이 되는 하나를 쓰거나 생략한다.

### 예시

```
feat(signal): 같은 사업을 다룬 자료 묶기 추가

기사 여러 건이 각각 시그널로 떠서 먼저 볼 것을 고르기 어려웠다.
기관과 사업명이 같은 자료를 한 시그널로 묶고
원문 링크는 모두 남긴다.
```

```
docs(plan): 민간 개원 시그널 판정 기준 수정
```

| 나쁜 예 | 문제 |
|---|---|
| `docs(docs): 문서 수정` | 어느 문서인지, 무엇을 했는지 알 수 없음 |
| `fix: 리뷰 반영` | 무엇을 고쳤는지 알 수 없음 |
| `feat(web): 필터 추가.` | 마침표 |

## 3. PR

### 제목
| PR | 형식 | 예 |
|---|---|---|
| 작업 PR (→ `dev`) | 커밋 제목과 같은 형식. 커밋이 여러 개면 전체를 요약 | `feat(collector): 나라장터 입찰·사전규격 수집 추가` |
| 배포 PR (`dev` → `main`) | `release: <YYYY-MM-DD> <요약>` | `release: <날짜> 수집·판정 화면` |

### 본문
`.github/pull_request_template.md`를 따른다. 순서:

1. `## 왜 필요한가`: 이 변경이 왜 필요했는지 2~4개 항목
2. `## 요약`: 무엇을 왜 바꿨는지 1~3줄
3. `## 관련 문서`: 과제 안내문 항목, 계획 문서
4. `## 변경 내용`: 파일이나 영역별 정리
5. `## 검증`: 실제로 실행한 것만
6. `## 리뷰 포인트 / 위험`
7. `## 체크리스트`
8. 마지막 줄: 에이전트가 만든 PR은 `🤖 Generated with [Claude Code](https://claude.com/claude-code)`

- "작업 정보"(구현자·리뷰어) 절은 쓰지 않는다.
- 배포 PR 본문에는 이번에 배포되는 PR 목록(`git log --oneline origin/main..origin/dev`)을 적는다.

### 검증 쓰는 법
"무엇을 확인했는지: 방법(명령) → 결과" 순서로 쓴다. 명령어만 적지 않는다. 이유가 바로 보이지 않는 검사는 아래에 "왜"를 붙인다.

```markdown
- [x] 한글 깨짐 검사: 바꾼 파일마다 "??" 개수를 셈(`grep -c "??" <파일>`) → 모두 0개
  - 왜: 인코딩을 잘못 저장하면 한글이 `??`로 바뀐다. 0개면 깨지지 않았다는 뜻이다.
```

| 나쁜 예 | 좋은 예 |
|---|---|
| `grep -c "??" AGENTS.md → 0` | 한글 깨짐 검사: `AGENTS.md`의 "??" 개수를 셈 → 0개 |
| `<테스트 명령> → OK` | 수집기 테스트: `<테스트 명령>` → 12개 모두 통과 |

### 체크리스트
이번 변경과 관계없는 항목은 체크하지 않고 "(해당 없음)"을 붙인다.

### 병합
| PR | 방식 | 명령 |
|---|---|---|
| 작업 PR → `dev` | rebase | `gh pr merge <번호> --rebase` |
| `dev` → `main` | merge commit | `gh pr merge <번호> --merge` (`--delete-branch` 금지) |

병합 뒤에는 해당 브랜치를 `git pull --ff-only`로 받고, 관련 테스트를 다시 실행한다.
