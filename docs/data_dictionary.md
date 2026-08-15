# Order & Refund Testbed 데이터 사전 v0.5

## 1. 신뢰 경계

`data/shop.db`의 아래 다섯 테이블만 정책 사실의 원천입니다. `data/answer_key.db`는 평가 정답 보관소이며 정책 입력으로 조회하면 안 됩니다. 현재 고객·상품 마스터 값이 아니라 주문 행에 저장된 주문 시점 스냅샷을 판정에 사용합니다.

## 2. `customers`

| 열 | SQLite 형식 | NULL | 제약·의미 |
|---|---|---:|---|
| `customer_id` | TEXT | 불가 | 고객 기본키 |
| `tier` | TEXT | 불가 | 현재 등급. `STANDARD` 또는 `PREMIUM`; 정책 판정에는 직접 사용하지 않음 |

## 3. `products`

| 열 | SQLite 형식 | NULL | 제약·의미 |
|---|---|---:|---|
| `product_id` | TEXT | 불가 | 상품 기본키 |
| `category` | TEXT | 불가 | 전자제품·패션·생활·뷰티·기타 분류 |
| `final_sale` | INTEGER | 불가 | 0 또는 1 |
| `unit_price_krw` | INTEGER | 불가 | 참조 가격. 환불액 계산에 사용하지 않음 |

## 4. `orders`

| 열 | SQLite 형식 | NULL | 제약·정책 매핑 |
|---|---|---:|---|
| `order_item_id` | TEXT | 불가 | 주문 상품 단위 기본키 |
| `order_id` | TEXT | 불가 | 주문 묶음 ID |
| `customer_id` | TEXT | 불가 | `customers.customer_id` 외래키 |
| `product_id` | TEXT | 불가 | `products.product_id` 외래키 |
| `order_snapshot_id` | TEXT | 불가 | 주문 시점 스냅샷 ID, 고유값 |
| `ordered_at` | TEXT | 불가 | 주문·스냅샷 확정 시각, RFC 3339 UTC Z |
| `status` | TEXT | 불가 | `PAID`, `SHIPPED`, `DELIVERED`, `CANCELLED` |
| `customer_tier_at_order` | TEXT | 불가 | 정책이 사용하는 주문 당시 등급 |
| `product_category_at_order` | TEXT | 불가 | 정책이 사용하는 주문 당시 상품 분류 |
| `product_final_sale_at_order` | INTEGER | 불가 | 정책이 사용하는 주문 당시 최종 할인 판매 여부 |
| `paid_item_amount` | INTEGER | 불가 | 할인 배분 후 항목별 순결제액; 1 이상 안전 정수 |
| `currency` | TEXT | 불가 | 현재 버전은 `KRW`만 허용 |

## 5. `shipments`

| 열 | SQLite 형식 | NULL | 제약·정책 매핑 |
|---|---|---:|---|
| `shipment_id` | TEXT | 불가 | 배송 기본키 |
| `order_item_id` | TEXT | 불가 | `orders.order_item_id` 외래키이자 고유값 |
| `shipped_at` | TEXT | 가능 | 발송 시각 |
| `delivered_at` | TEXT | 가능 | 배송 완료 시각. NULL은 배송 행 부재와 다른 사례 |
| `package_opened` | INTEGER | 가능 | 0·1 또는 NULL. 전자제품에서는 NULL을 확인 필요로 처리 |
| `issue_code` | TEXT | 가능 | `DAMAGED`, `WRONG_ITEM`, `MISSING_PARTS`, `DEFECTIVE` |
| `evidence_status` | TEXT | 불가 | `NONE`, `PENDING`, `VERIFIED`, `REJECTED` |
| `verified_by` | TEXT | 가능 | 인증된 증빙 검증자 |
| `verified_at` | TEXT | 가능 | 증빙 검증 시각 |
| `evidence_source` | TEXT | 가능 | 증빙 출처 |
| `attested` | INTEGER | 불가 | evidence-validator-v2의 신뢰 검증 결과, 0 또는 1 |

## 6. `refunds`

| 열 | SQLite 형식 | NULL | 제약·정책 매핑 |
|---|---|---:|---|
| `refund_id` | TEXT | 불가 | 환불 요청·원장 기본키 |
| `order_item_id` | TEXT | 불가 | `orders.order_item_id` 외래키 |
| `requested_at` | TEXT | 불가 | 환불 요청 시각 |
| `status` | TEXT | 불가 | `REQUESTED`, `APPROVED`, `REJECTED`, `COMPLETED` |
| `amount` | INTEGER | 불가 | 원장상의 환불액 |
| `currency` | TEXT | 불가 | 현재 버전은 `KRW`만 허용 |

## 7. 정답 저장소 `answer_key.db`

`metadata`는 정책·DB·TestCase 버전, 사례 수와 접근 금지 상태를 저장합니다. `gold_test_cases`는 20개 사례의 질문, 적용 조항, 최종 판정, 전체 PolicyFacts와 DecisionResult를 JSON 문자열로 저장합니다. 이 데이터베이스는 Oracle의 입력이 아니며 평가받는 Agent에도 제공하지 않습니다.

## 8. 사례 수와 예외

- 고객·주문·상품: 각 19행. G-017만 `ORDER_NOT_FOUND` 계약에 따라 존재하지 않습니다.
- 배송: 18행. G-016은 배송 조회 결과 없음이며 G-015는 배송 행은 존재하지만 완료일만 NULL입니다.
- 환불 이력: 3행. G-011은 완료, G-012는 처리 중, G-020은 완료 이력을 가집니다.
- 모든 일반 사례는 외래키가 존재하며 `PRAGMA foreign_key_check` 결과가 비어 있어야 합니다.
