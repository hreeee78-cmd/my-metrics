# 지표 사전 — 5주차 목업

온라인 쇼핑몰 판매 회사(주문 · 출고 · 정산)의 지표를 **정의서 한 장**마다 카드 하나로 보여 줍니다. 카드는 정의서대로만 값을 계산합니다.
정의서(`metrics/` 폴더의 JSON)를 고치거나 새로 넣으면 코드를 고치지 않아도 카드가 바뀝니다.

## 돌려보기 · 올리기

```
python -m http.server 8000
```

처음 열 때 데이터 엔진(DuckDB-WASM)을 jsdelivr 에서 받습니다. 테이블은 SQL에 나올 때 그 테이블만 받습니다.
올릴 때는 이 폴더를 GitHub 저장소로 만들고 Vercel → Import → Application Preset: Other → Deploy. 서버 함수도 API 키도 없습니다.

## 파일

| 파일 | 하는 일 |
|---|---|
| `metrics/*.json` | ★ **정의서** — 여섯 요소(분자 · 분모 · 기간 · 거르기 · 제외 · 최소 표본), 계산 SQL, 출처(계보), 버린 정의와 이유, 답할 수 없는 것. **사람이 정한다** |
| `metrics/index.json` | 카드로 보여 줄 정의서 파일 이름 목록. 정의서를 새로 만들면 여기에도 한 줄 더한다 |
| `dashboard.json` | 대시보드 탭에 둘 지표 — `top`(위 큰 카드) · `trend`(아래 월별 추이)에 지표 **id**만 적는다. 숫자는 카드와 같은 계산을 그대로 쓰고 SQL을 따로 돌리지 않는다. 비율(%)은 0–100% 고정 축의 선 + 달마다 분모, 개수 · 합계는 막대로 그린다 |
| `app.js` · `index.html` · `style.css` | 화면. 지표 이름도 «무엇을 셀지»도 들어 있지 않다 |
| `data/*.parquet` · `schema.json` | 쇼핑몰 판매 회사 합성 데이터 5개 테이블(아래 «데이터»)과 테이블마다 한 줄이 무엇인지(grain) |
| `docs/데이터_사전.md` | 컬럼 뜻 · 회사 규칙(출고 · 정산 소요일, 쇼핑몰 수수료율) · 실제 데이터를 확인한 결과 |
| `erd.html` | 테이블 관계도 |
| `tools/duckdb_mcp.py` · `.mcp.json` | Claude Code가 이 폴더의 데이터에 직접 SQL을 돌리는 연결 (읽기 전용, 배포 제외) |
| `tools/check_metrics.py` | 정의서를 파이썬으로 다시 계산해 화면의 숫자와 맞춰 본다 (배포 제외) |
| `.claude/skills/my-finance-data/` | Claude Code용 데이터 맥락 스킬 — 조인 키 · 확정 매출 · 신입이 하는 실수 (배포 제외) |

## 데이터

쇼핑몰 다섯 곳(자사몰 · 오픈마켓A · 오픈마켓B · 소셜커머스 · 종합몰)에서 생활용품 · 식품 · 뷰티 · 건강기능식품 · 주방 · 반려동물 상품을 파는 회사의 **합성 데이터**입니다. 기간은 **2024-07-01 ~ 2025-12-31**(18개월)입니다.

| 테이블 | 한 행 = | 행 수 | 키 |
|---|---|---:|---|
| `products` | 상품 1개 (단품 120 + 세트 24) | 144 | sku |
| `set_components` | 세트 1개의 구성 단품 1개 | 71 | set_sku + component_sku |
| `mall_orders` | 쇼핑몰 주문의 항목 1개 (주문 한 건에 여러 행) | 57,530 | order_no + line_no |
| `shipments` | 주문 항목 하나에 대한 출고 1건 | 54,407 | ship_id |
| `mall_settlements` | 출고 한 건에 대한 쇼핑몰 입금 1건 | 53,570 | settle_id |

- 주문 · 출고 · 정산은 **`order_no` + `line_no` 둘 다로** 잇습니다. `order_no`만으로 이으면 행이 불어납니다.
- 상품은 `sku`로 잇습니다. 쇼핑몰 상품명(`mall_product_name`)은 몰마다 표기가 달라 키로 쓰지 않습니다.
- 회사의 확정 매출은 **출고일 기준 출고 매출**(`ship_qty × unit_price`)입니다. 주문일 기준 주문 매출이 아닙니다.
- 데이터가 2025-12-31에서 끝나므로, 그 직전 주문의 «출고 없음»과 직전 출고의 «정산 없음»은 취소가 아니라 아직 출고 · 입금 전이라는 뜻입니다. 자세한 내용은 `docs/데이터_사전.md`의 «실제 데이터 확인 결과»에 있습니다.

## 정의서 한 장의 모양

들어 있는 정의서는 `metrics/월_출고_매출.json`(id `monthly_shipped_revenue`) 하나입니다. 줄이면 이런 모양입니다.

```json
{
  "id": "monthly_shipped_revenue",
  "name": "월 출고 매출",
  "purpose": "무엇을 재려는지 한 문장",
  "kind": "base",
  "unit": "원",
  "elements": {
    "numerator": "…", "denominator": "…", "period": "…", "filter": "…", "exclusion": "…",
    "min_sample": { "value": null, "reason": "…" }
  },
  "sql": "SELECT SUM(s.ship_qty * o.unit_price) AS numerator FROM shipments s JOIN mall_orders o ON o.order_no = s.order_no AND o.line_no = s.line_no WHERE s.ship_date BETWEEN DATE '{month_start}' AND DATE '{month_end}'",
  "sources": ["shipments.ship_qty", "shipments.ship_date", "mall_orders.unit_price", "…"],
  "rejected": [ { "name": "버린 정의", "sql": "…", "reason": "버린 이유" } ],
  "unanswerable": "이 지표로 답할 수 없는 것",
  "decision": null
}
```

- SQL은 `numerator` 열(비율이면 `denominator` 열도)을 돌려줍니다. `{month}` · `{month_start}` · `{month_end}`는 화면의 기준월로 바뀝니다.
- 비율 지표는 `numerator ÷ denominator × 100`으로 계산하고, 분모가 `min_sample` 미만이면 값을 표시하지 않습니다.
- `"kind": "derived"`는 다른 지표를 가져다 씁니다. 예: `"inputs": {"a": "monthly_shipped_revenue", "b": "<다른 지표 id>"}`, `"formula": "a / b"`.
- `decision`에 결정 기록을 적으면 카드 아래에 보입니다.
- 요소가 비어 있으면 카드에 **정의 미완성**이 뜨고, 어느 요소가 비었는지 알려 줍니다.
- 마진율 · 입금률은 아직 정의서가 없습니다. `docs/데이터_사전.md`에 정의 한 줄씩만 있어서, 정의서를 만들기 전에 분모 · 기간 기준 · 컷오프 같은 가정을 먼저 정해야 합니다.

## 지키는 것

- **읽기만 합니다.** SELECT · WITH로 시작하는 한 문장만 실행합니다. 정의서에 바꾸는 명령이 들어 있으면 그 카드만 «계산 오류»가 됩니다.
- 모든 숫자 옆에 SQL이 있습니다(카드의 «SQL 보기»).
- 계산은 브라우저 안에서만 합니다. 데이터는 밖으로 나가지 않습니다.

## 확인한 것

- `tools/check_metrics.py`로 `monthly_shipped_revenue`를 2024-07 ~ 2025-12 18개월 모두 계산했습니다. 2025-12는 289,646,800원입니다.
- 이 데이터로 브라우저 화면의 숫자가 파이썬과 같은지는 아직 맞춰 보지 않았습니다.

시작할 때 들어 있는 카드는 «월 출고 매출» 하나이고, 대시보드 탭에도 이 지표가 위 카드와 월별 추이에 들어 있습니다. 버린 정의 «기간을 주문일로»는 2024-12 · 2025-12에 출고 매출보다 크게 높고(2025-12: 356,307,100원), 바로 다음 달인 2025-01에는 낮습니다(237,353,200원 대 304,395,300원). 연말 프로모션(12/26~말일) 주문이 출고까지 3~8일 걸려 다음 달 출고로 넘어가기 때문입니다.
