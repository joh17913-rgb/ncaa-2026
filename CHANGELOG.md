# 변경 이력

## DATA-GOLD-v0.5-001 — 2026-08-15

- 변경 사유: Notion v0.5의 DATA-10과 GOLD-10이 고정한 Representative-20을 최초 구현했습니다.
- 버전 변경: `policy-v0.5` 유지, DB 없음 → `db-v0.5`, TestCase 없음 → `testcase-v0.5`.
- 영향 사례: `G-001`~`G-020` 전체 신규 생성.
- Gold 변경: 기존 v0.5 Gold 없음 → 20개 신규 DecisionResult. 변경 근거는 GOLD-10의 고정 시나리오와 REG-20 우선순위입니다.
- 파일 SHA-256:
  - `data/shop.db`: `a2f44ec02c3eac40dd25cb105521970b9d7649d67c1d3eb2fa93ba99145b39db`
  - `data/test_cases.json`: `576fcdd05a374f35df784077dcc4fc2902a2f76ab36c72e1595323e13da7e523`
  - `data/agent_cases.json`: `044e2381ccc9e48c09550bbfc1e2cc781fa0f601a199f7f1be77fc49780c8654`
  - `data/answer_key.db`: `c12cc686b02480bf008400427a15fd07273d1e9ee7b1b1c82cf45c1a8f52a4be`
- 검토 결과: Oracle 결과와 GOLD-10의 사례별 최종 판정·대표 조항 교차 확인 통과. 별도 사람 검토는 아직 완료되지 않았으므로 baseline 상태는 `CANDIDATE_PENDING_INDEPENDENT_HUMAN_REVIEW`입니다.
