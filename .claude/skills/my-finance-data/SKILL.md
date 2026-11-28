---
name: my-finance-data
description: "이 폴더(my-metrics)의 온라인 쇼핑몰 판매 회사 재무 데이터(주문 · 출고 · 정산 · 상품 · 세트 구성, DuckDB + data/*.parquet)를 조회할 때 쓰는 데이터 맥락 스킬. 테이블 한 줄의 뜻, 조인 키(order_no + line_no), 확정 매출(출고일 기준 출고 매출), 마진율 · 입금률 계산, 신입이 자주 하는 실수를 담는다. 매출 · 출고 · 미출고 · 정산 · 입금 · 수수료 · 원가 · 마진 · 세트 상품 · 쇼핑몰별 비교를 묻거나 mall_orders · shipments · mall_settlements · products · set_components 에 SQL을 쓸 때 사용."
---

# my-finance-data — 쇼핑몰 판매 회사 재무 데이터

합성 데이터입니다. 쇼핑몰 다섯 곳(자사몰 · 오픈마켓A · 오픈마켓B · 소셜커머스 · 종합몰)에서 상품을 파는 회사의 **주문 → 출고 → 정산** 흐름을 담고 있습니다. 기간은 **2024-07-01 ~ 2025-12-31**입니다.

자세한 원문은 이 파일 말고 아래에 있습니다. 둘이 다르면 **원문이 맞습니다**.
- 컬럼 설명, 회사 규칙, 실제 데이터 확인 결과: `docs/데이터_사전.md`
- 지표 정의서: `metrics/*.json` (목록은 `metrics/index.json`)
- 테이블 grain과 컬럼 형식: `schema.json`

---

## 먼저 지킬 것 — 지표 정의

`CLAUDE.md` 규칙을 그대로 따릅니다.

1. 지표를 세 달라는 요청을 받으면 세기 전에 `metrics/`의 정의서를 찾아 읽고, 그 정의대로 셉니다.
2. 답의 첫 줄에 따른 정의서의 **id**를 적습니다.
3. 정의서가 없는 지표는 세지 않습니다. 정해야 할 암묵적 가정을 먼저 묻습니다.

| 자주 묻는 지표 | 정의서 | 상태 |
|---|---|---|
| 월 출고 매출 | `metrics/월_출고_매출.json` (id `monthly_shipped_revenue`) | 있음. 이 정의대로 셉니다 |
| 마진율 | 없음 | 사전에 «마진» 정의만 있습니다. 세기 전에 분모 · 기간 기준 · 세트 처리를 묻습니다 (아래 참고) |
| 입금률 | 없음 | 사전에 정의 한 줄만 있습니다. 세기 전에 기간 기준 · 마감 컷오프 · 수수료 기준을 묻습니다 (아래 참고) |

---

## SQL 방언: DuckDB

- 연결: `.mcp.json`의 `edata9-data` MCP 서버(`tools/duckdb_mcp.py`)를 씁니다. 도구는 `list_tables` · `describe_table` · `query`입니다. 이 서버는 **읽기만** 하므로 SELECT/WITH 한 문장만 돌릴 수 있고, 결과도 **앞 20행까지만** 돌려줍니다. 그래서 집계해서 묻습니다.
- 테이블은 `data/*.parquet` 파일마다 같은 이름의 view로 열립니다. 파이썬에서 직접 열 때는 `CREATE VIEW mall_orders AS SELECT * FROM read_parquet('data/mall_orders.parquet')`처럼 만듭니다.
- 날짜 리터럴은 `DATE '2025-12-01'`, 월 문자열은 `strftime(ship_date, '%Y-%m')`, 월 첫날은 `date_trunc('month', ship_date)`로 씁니다.
- 날짜 빼기는 `MAX(ship_date) - INTERVAL 10 DAY`로 씁니다.
- 정수끼리 `/`로 나누면 결과가 소수(DOUBLE)로 나옵니다. 정수 나눗셈이 필요할 때만 `//`를 씁니다.
- 조건부 집계는 `COUNT(*) FILTER (WHERE …)`, 그룹은 `GROUP BY ALL`을 쓸 수 있습니다.
- 금액은 전부 정수(원) BIGINT입니다.

---

## 엔티티와 식별자

**«주문»은 `mall_orders`의 주문 항목 한 행입니다.** 주문 한 건(`order_no`)에 상품이 여러 행(`line_no`)으로 들어 있습니다. 주문 번호는 43,648개이고 항목은 57,530행입니다. «주문 몇 건»이라는 질문을 받으면 주문 번호 수를 묻는 것인지 항목 수를 묻는 것인지 먼저 확인합니다.

| 엔티티 | 테이블 | 한 행 = | 식별자 |
|---|---|---|---|
| 주문 항목 | `mall_orders` | 쇼핑몰 주문의 항목 1개(상품 1종) | `order_no` + `line_no` |
| 출고 | `shipments` | 주문 항목 하나에 대한 창고 출고 1건 | `ship_id` (주문과는 `order_no` + `line_no`로 연결) |
| 정산 | `mall_settlements` | 출고 한 건에 대해 쇼핑몰이 입금한 1건 | `settle_id` (주문과는 `order_no` + `line_no`로 연결) |
| 상품 | `products` | 상품 1개 (단품 120개 + 세트 24개) | `sku` |
| 세트 구성 | `set_components` | 세트 하나에 들어가는 구성 단품 1개 | `set_sku` + `component_sku` |

**관계** (2026-11-28 데이터로 확인)
- `mall_orders` 1 : 0~1 `shipments` — `order_no` + `line_no`. 항목 하나에 출고는 많아야 한 건입니다.
- `shipments` 1 : 0~1 `mall_settlements` — 같은 키. 출고 없이 들어온 정산은 0건입니다.
- `mall_orders.sku` → `products.sku`. 주문 항목 57,530행 가운데 17,390행이 세트 상품입니다.
- `set_components.set_sku` → `products.sku` (세트), `component_sku` → `products.sku` (단품).
- `shipments.sku`는 주문 항목의 `sku`와 항상 같습니다.

**«매출»의 뜻 — 회사의 확정 매출은 출고일 기준 출고 매출입니다**

| 말 | 뜻 | 확정 매출인가 |
|---|---|---|
| 출고 매출 | `shipments.ship_qty × mall_orders.unit_price`. **출고일** 기준으로 월을 나눕니다 | **예** (`monthly_shipped_revenue`) |
| 주문 매출 | `mall_orders.sales_amount`의 합. 주문일 기준입니다 | 아니요 |
| 결제금액 | `payment_amount` = 판매 금액 − 쿠폰 할인 | 아니요 |
| 입금액 | `mall_settlements.deposit_amount` = 쇼핑몰이 수수료를 떼고 입금한 돈 | 아니요 |

그냥 «매출»이라고 하면 출고 매출로 셉니다. 답할 때는 이 숫자가 쿠폰과 수수료를 빼기 전 금액이고, 실제로 입금된 돈이 아니라는 점도 함께 적습니다.

---

## 표준 필터

**항상 거르는 행은 없습니다.** 테스트 데이터나 내부 주문 같은 제외 플래그도 없습니다.

대신 **기간 끝 컷오프**는 지표에 따라 적용합니다. 이 데이터는 2025-12-31에서 끝나기 때문에, 마지막 며칠의 주문은 아직 출고 전이고 마지막 며칠의 출고는 아직 입금 전입니다. 관찰된 최대 소요일은 주문→출고 10일, 출고→입금 10일입니다.

| 지표 | 컷오프 |
|---|---|
| 출고 매출 | 없음. 출고된 것만 세므로 영향이 없습니다 |
| 미출고 수량 · 취소율 | 주문일이 데이터 마지막 날보다 10일 이상 앞선 것만 셉니다. 이 데이터에서는 주문일 2025-12-21 이전입니다 |
| 입금률 · 정산 누락 | 출고일이 데이터 마지막 날보다 10일 이상 앞선 것만 셉니다. 이 데이터에서는 출고일 2025-12-21 이전입니다 |

```sql
-- 미출고 · 취소 계열
WHERE o.order_date <= (SELECT MAX(order_date) FROM mall_orders) - INTERVAL 10 DAY
-- 정산 · 입금 계열
WHERE s.ship_date  <= (SELECT MAX(ship_date)  FROM shipments)   - INTERVAL 10 DAY
```

---

## 주요 지표

### 월 출고 매출 — `monthly_shipped_revenue` (정의서 있음)
- **정의**: 그 달 창고에서 실제로 출고된 상품을 판매가로 합한 금액입니다. 회사의 확정 매출입니다.
- **계산식**: `SUM(s.ship_qty * o.unit_price)`, 조인은 `order_no` + `line_no`, 기간은 `s.ship_date`가 그 달 1일~말일
- **SQL**: 정의서의 `sql`을 그대로 쓰고 `{month_start}` · `{month_end}`만 바꿉니다
- **확인값**: 2025-12 = 289,646,800원
- **답할 수 없는 것**: 쇼핑몰이 실제로 입금한 금액, 쿠폰과 수수료를 뺀 순매출, 주문은 들어왔지만 아직 출고되지 않은 매출

### 마진율 (정의서 없음 — 세기 전에 묻습니다)
- **사전의 마진 정의**: 마진 = 판매 단가 − 원가 (세트는 환산 원가). 쇼핑몰 수수료는 포함하지 않습니다.
- **세트 환산 원가**: `products.unit_cost`가 세트는 결측입니다. `set_components`의 구성 단품 `unit_cost × qty` 합으로 구합니다.
- **정해야 할 것**:
  - 분모: 출고 매출인지, 주문 매출인지, 결제금액인지
  - 기간 기준: 출고일인지, 주문일인지
  - 수수료를 빼는지: 사전 정의는 빼지 않습니다
  - 쿠폰을 빼는지
- 아래 «출고 기준 마진율» 쿼리는 «분모 = 출고 매출, 출고일 기준, 수수료 · 쿠폰 미포함»이라고 가정한 **초안**입니다. 가정이 확정되기 전에는 이 쿼리로 보고하지 않습니다.

### 입금률 (정의서 없음 — 세기 전에 묻습니다)
- **사전 정의**: 입금액 ÷ 결제금액 중 출고된 분량 = `SUM(st.deposit_amount) / SUM(o.payment_amount * s.ship_qty / o.qty)`
- 쇼핑몰 수수료율만큼 100%보다 낮은 것이 정상입니다. 수수료율은 자사몰 3% · 오픈마켓A 11% · 오픈마켓B 12% · 종합몰 13%입니다.
- **소셜커머스 수수료가 출고일 2025-07-01부터 바뀝니다.** 2025-06-30 출고분까지는 20%(입금률 80%), 2025-07-01 출고분부터는 22.5%(입금률 77.5%)입니다. 경계는 주문일이나 입금일이 아니라 **출고일**입니다. 회사 규칙에는 20%로만 적혀 있고, 수수료가 실제로 바뀐 것인지 데이터 오류인지는 아직 확인하지 않았습니다.
- **정해야 할 것**:
  - 기간 기준: 출고일인지 입금일인지
  - 컷오프: 아직 입금 전인 출고를 빼는지
  - 쇼핑몰별로 나눌지
  - 기준 수수료율: 소셜커머스를 20%로 볼지 22.5%로 볼지

---

## 데이터 최신성

일정 주기로 갱신되지 않는 고정 스냅샷입니다. 세 테이블 모두 2025-12-31에서 끝납니다. `다음달/` 폴더에 2026-01까지 늘어난 같은 이름의 파일이 있다고 사전에 적혀 있습니다.

```sql
SELECT 'mall_orders' AS t, MAX(order_date) AS latest FROM mall_orders
UNION ALL SELECT 'shipments', MAX(ship_date) FROM shipments
UNION ALL SELECT 'mall_settlements', MAX(settle_date) FROM mall_settlements
```

**회사 규칙**
- 출고는 주문 다음 날부터 1~3일 걸립니다. 토 · 일에는 출고하지 않아 월요일로 넘어갑니다. 월말 주문은 다음 달에 출고됩니다.
- 12월 26일~말일은 연말 프로모션 기간이라 출고가 3~8일 걸립니다.
- 정산은 출고일 8일 뒤에 입금되고, 그날이 주말이면 월요일에 입금됩니다.
- 부분 출고가 있습니다. 출고 수량이 주문 수량보다 적은 경우가 311건입니다.

---

## 자주 쓰는 쿼리

아래 쿼리는 모두 2026-11-28에 이 데이터로 실행해서 확인했습니다.

### 월별 출고 매출 (정의서 `monthly_shipped_revenue`와 같은 계산)
```sql
SELECT strftime(s.ship_date, '%Y-%m') AS month,
       SUM(s.ship_qty * o.unit_price) AS shipped_revenue
FROM shipments s
JOIN mall_orders o ON o.order_no = s.order_no AND o.line_no = s.line_no
GROUP BY 1 ORDER BY 1
```

### 세트 환산 원가를 포함한 출고 기준 마진율 (초안 — 가정 확정 전 보고 금지)
```sql
WITH set_cost AS (
  SELECT sc.set_sku, SUM(cp.unit_cost * sc.qty) AS unit_cost
  FROM set_components sc
  JOIN products cp ON cp.sku = sc.component_sku
  GROUP BY sc.set_sku
),
sku_cost AS (
  SELECT p.sku, COALESCE(p.unit_cost, c.unit_cost) AS unit_cost   -- 세트는 unit_cost 가 결측
  FROM products p
  LEFT JOIN set_cost c ON c.set_sku = p.sku
)
SELECT strftime(s.ship_date, '%Y-%m') AS month,
       SUM(s.ship_qty * o.unit_price)                     AS shipped_revenue,
       SUM(s.ship_qty * (o.unit_price - k.unit_cost))     AS margin,
       ROUND(100.0 * SUM(s.ship_qty * (o.unit_price - k.unit_cost))
                   / SUM(s.ship_qty * o.unit_price), 1)   AS margin_pct
FROM shipments s
JOIN mall_orders o ON o.order_no = s.order_no AND o.line_no = s.line_no
JOIN sku_cost k    ON k.sku = o.sku
GROUP BY 1 ORDER BY 1
```

### 쇼핑몰별 입금률 (초안 — 컷오프 적용, 소셜커머스는 기간 분리)
```sql
SELECT o.mall,
       CASE WHEN o.mall = '소셜커머스' AND s.ship_date >= DATE '2025-07-01'
            THEN '2025-07 이후 출고' ELSE '전체' END              AS period,
       COUNT(*)                                                    AS shipped_lines,
       COUNT(st.settle_id)                                         AS settled_lines,
       ROUND(100.0 * SUM(st.deposit_amount)
                   / SUM(o.payment_amount * s.ship_qty / o.qty), 1) AS deposit_pct
FROM shipments s
JOIN mall_orders o           ON o.order_no = s.order_no AND o.line_no = s.line_no
LEFT JOIN mall_settlements st ON st.order_no = s.order_no AND st.line_no = s.line_no
WHERE s.ship_date <= (SELECT MAX(ship_date) FROM shipments) - INTERVAL 10 DAY
GROUP BY ALL ORDER BY 1, 2
```

### 월별 미출고 수량과 출고 없는 항목 비율 (컷오프 적용)
```sql
SELECT strftime(o.order_date, '%Y-%m') AS month,
       SUM(o.qty - COALESCE(s.ship_qty, 0)) AS unshipped_qty,
       ROUND(100.0 * COUNT(*) FILTER (WHERE s.ship_id IS NULL) / COUNT(*), 1) AS no_ship_pct
FROM mall_orders o
LEFT JOIN shipments s ON s.order_no = o.order_no AND s.line_no = o.line_no
WHERE o.order_date <= (SELECT MAX(order_date) FROM mall_orders) - INTERVAL 10 DAY
GROUP BY 1 ORDER BY 1
```

---

## 신입이 자주 하는 실수

1. **`order_no`만으로 조인해서 행을 불린다.** 주문 한 건에 항목이 여러 행이라, 같은 주문의 다른 상품끼리 곱해집니다.
   - 틀림: `JOIN mall_orders o ON o.order_no = s.order_no` → 출고 54,407행이 88,728행으로 늘고, 2025-12 출고 매출이 477,236,900원으로 부풀려집니다.
   - 맞음: `ON o.order_no = s.order_no AND o.line_no = s.line_no` → 289,646,800원
   - 주문 · 출고 · 정산을 잇는 조인은 **항상 두 키 모두**로 합니다.

2. **쇼핑몰 상품명으로 조인한다.** `mall_product_name`은 쇼핑몰마다 표기가 다릅니다. SKU 144개에 상품명이 720가지이고, 한 SKU가 몰마다 다른 이름을 씁니다.
   - 틀림: `JOIN products p ON p.product_name = o.mall_product_name` → 57,530행 중 17,274행만 붙습니다.
   - 맞음: `JOIN products p ON p.sku = o.sku`

3. **데이터 마지막 며칠의 «출고 없음 · 정산 없음»을 취소로 읽는다.** 데이터가 끝나서 아직 출고 · 입금 전인 것입니다.
   - 2025-12-29~31 주문은 100% 출고가 없습니다. 그래서 컷오프 없이 세면 2025-12 출고 없는 비율이 27.5%로 나옵니다. 다른 달은 2.8~4.2%이고, 컷오프를 적용하면 2025-12도 2.4%입니다.
   - 정산 없는 출고 837건은 모두 2025-12-24~31 출고분입니다. 컷오프를 적용하면 0건입니다.
   - 취소 · 품절은 `shipments`에 행이 없는 것으로만 나타나고, 사유 컬럼은 없습니다. 그래서 기간 끝의 «행 없음»은 취소와 구별할 수 없습니다. 위 «표준 필터»의 컷오프를 적용합니다.

4. **주문일 기준 매출을 확정 매출로 읽는다.** `SUM(sales_amount) … WHERE order_date …`는 주문 매출입니다. 취소 · 품절 · 아직 출고 전인 주문이 들어가고, 월말 주문이 출고되기 전 달에 잡힙니다. 확정 매출은 **출고일 기준 출고 매출**입니다.

**그 밖에 주의할 것**
- 출고 금액에는 `sales_amount`가 아니라 `ship_qty × unit_price`를 씁니다. 부분 출고가 있기 때문입니다.
- 세트 상품의 `products.unit_cost`는 결측입니다. 그대로 쓰면 마진이 NULL이 되거나 빠집니다.
- 소셜커머스 수수료를 기간 내내 20%로 보면, 2025-07 이후 정산이 2.5%p씩 덜 들어온 것처럼 보입니다.
