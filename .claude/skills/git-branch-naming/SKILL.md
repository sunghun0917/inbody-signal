---
name: git-branch-naming
description: inbody-signal 브랜치 이름 규칙. 새 브랜치나 worktree를 만들 때, Orca 워커를 시작할 때, 브랜치 이름을 검토할 때 사용한다.
---

# 브랜치 이름 규칙

사람이 읽는 정리본은 `docs/git-convention.md`다. 규칙을 바꾸면 이 스킬과 그 문서를 함께 고친다.

## 형식
```
<type>/<scope>/<설명>
```
예: `feat/collector/g2b-bids`, `fix/web/source-link`, `docs/plan/signal-rules`, `chore/agents/git-skills`

- `<type>`: git-commit 스킬의 type과 같다. `feat`, `fix`, `refactor`, `test`, `docs`, `style`, `perf`, `build`, `ci`, `chore`
- `<scope>`: git-commit 스킬의 scope와 같다. `collector`, `signal`, `web`, `data`, `req`, `plan`, `adr`, `research`, `slides`, `agents`
  - 커밋에서는 scope를 생략할 수 있지만 브랜치에서는 반드시 쓴다. 여러 곳에 걸치면 가장 중심이 되는 하나를 쓴다. 예: `ci/collector/test-on-pr`
- `<설명>`: 영어 kebab-case 2~4단어. 무엇을 하는지 드러나게 쓴다.
- 사용자 이름 접두어는 붙이지 않는다.

## 규칙
- 항상 세 단계로 만든다. git은 `feat/web` 브랜치가 있으면 `feat/web/...`를 만들 수 없고, 그 반대도 안 된다.
- 소문자, 숫자, `-`, 단계 구분 `/`만 쓴다. 한글, 공백, `_`는 쓰지 않는다.
- 전체 길이는 60자 이내로 한다.
- 작업 브랜치는 `dev`에서 만든다: `git fetch origin && git switch -c <이름> origin/dev`.
- `dev`와 `main`에 직접 커밋하거나 push하지 않는다. 문서 한 줄 수정도 브랜치와 PR로 한다.
- 브랜치 하나에는 작업 지시서 하나만 담는다. 범위가 커지면 브랜치를 나눈다.

## Orca에서 만들 때
Orca는 기본으로 브랜치 이름에 설정된 접두어를 붙인다. 접두어 없이 만들려면 `--branch`로 이름을 직접 준다.
- worktree: `orca worktree create --name <설명> --branch <type>/<scope>/<설명> --base-branch origin/dev`
- Codex 워커: `orca orchestration worker-start`에는 `--branch`가 없다. 위 명령으로 worktree를 먼저 만들고 `worker-start --worktree branch:<type>/<scope>/<설명>`으로 그 worktree에 띄운다.

## 나쁜 예
| 이름 | 문제 |
|---|---|
| `myname/feat-web-filter` | 사용자 이름 접두어, 단계 구분 없음 → `feat/web/signal-filter` |
| `feat/filter` | scope가 없음 → `feat/web/signal-filter` |
| `feature/web/필터` | type 이름이 다르고 한글 → `feat/web/signal-filter` |
| `fix/web/fix` | 무엇을 고치는지 알 수 없음 |
