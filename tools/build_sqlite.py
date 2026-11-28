"""data/*.parquet 를 읽어 프로젝트 루트에 SQLite 파일 my_data.db 를 새로 만든다.

    python tools/build_sqlite.py

- data/ 폴더와 앱 코드는 건드리지 않는다. 앱은 계속 data/*.parquet 를 읽는다.
- 매번 처음부터 다시 만든다. 임시 파일에 다 만든 뒤 검사를 통과하면 my_data.db 를 바꿔 끼운다.
- 날짜는 'YYYY-MM-DD' 문자열(TEXT), 금액 · 수량은 정수(INTEGER, 원)다.
- 끝나면 테이블마다 원본 행 수 · DB 행 수 · 외래 키 위반 행 수를 출력하고,
  하나라도 어긋나면 my_data.db 를 바꾸지 않고 실패(종료 코드 1)한다.
"""
import os
import sqlite3
import sys
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUT = ROOT / "my_data.db"
TMP = ROOT / "my_data.db.tmp"

MALLS = "('자사몰','오픈마켓A','오픈마켓B','소셜커머스','종합몰')"
CATEGORIES = "('건강기능식품','반려동물','뷰티','생활용품','식품','주방')"
# 'YYYY-MM-DD' 형식이고 실제 있는 날짜. 없는 날짜면 date() 가 NULL 이라 '=' 는 통과해 버리므로 IS 로 비교한다
DATE_OK = "CHECK ({c} IS date({c}))"

# 부모 → 자식 순서. 넣는 순서도 이 순서다.
DDL = {
    "products": f"""
CREATE TABLE products (
  sku          TEXT    NOT NULL PRIMARY KEY,
  product_name TEXT    NOT NULL,
  category     TEXT    NOT NULL CHECK (category IN {CATEGORIES}),
  list_price   INTEGER NOT NULL CHECK (list_price > 0),
  unit_cost    INTEGER          CHECK (unit_cost > 0),   -- 세트는 NULL (구성 단품으로 환산)
  is_set       INTEGER NOT NULL CHECK (is_set IN (0, 1)),
  CHECK ((is_set = 1) = (unit_cost IS NULL))
) STRICT""",
    "set_components": """
CREATE TABLE set_components (
  set_sku       TEXT    NOT NULL REFERENCES products (sku),
  component_sku TEXT    NOT NULL REFERENCES products (sku),
  qty           INTEGER NOT NULL CHECK (qty > 0),
  PRIMARY KEY (set_sku, component_sku)
) STRICT""",
    "mall_orders": f"""
CREATE TABLE mall_orders (
  order_no          TEXT    NOT NULL,
  line_no           INTEGER NOT NULL CHECK (line_no > 0),
  mall              TEXT    NOT NULL CHECK (mall IN {MALLS}),
  order_date        TEXT    NOT NULL {DATE_OK.format(c="order_date")},
  mall_product_name TEXT    NOT NULL,
  sku               TEXT    NOT NULL REFERENCES products (sku),
  qty               INTEGER NOT NULL CHECK (qty > 0),
  unit_price        INTEGER NOT NULL CHECK (unit_price > 0),
  sales_amount      INTEGER NOT NULL,
  payment_amount    INTEGER NOT NULL,
  PRIMARY KEY (order_no, line_no)
) STRICT""",
    "shipments": f"""
CREATE TABLE shipments (
  ship_id   TEXT    NOT NULL PRIMARY KEY,
  order_no  TEXT    NOT NULL,
  line_no   INTEGER NOT NULL,
  sku       TEXT    NOT NULL REFERENCES products (sku),
  ship_date TEXT    NOT NULL {DATE_OK.format(c="ship_date")},
  ship_qty  INTEGER NOT NULL CHECK (ship_qty > 0),
  UNIQUE (order_no, line_no),                                        -- 주문 항목 1 : 출고 0~1
  FOREIGN KEY (order_no, line_no) REFERENCES mall_orders (order_no, line_no)
) STRICT""",
    "mall_settlements": f"""
CREATE TABLE mall_settlements (
  settle_id      TEXT    NOT NULL PRIMARY KEY,
  order_no       TEXT    NOT NULL,
  line_no        INTEGER NOT NULL,
  mall           TEXT    NOT NULL CHECK (mall IN {MALLS}),
  settle_date    TEXT    NOT NULL {DATE_OK.format(c="settle_date")},
  deposit_amount INTEGER NOT NULL,
  UNIQUE (order_no, line_no),                                        -- 출고 1 : 정산 0~1
  FOREIGN KEY (order_no, line_no) REFERENCES shipments (order_no, line_no)
) STRICT""",
}

INDEXES = [
    "CREATE INDEX ix_set_components_component ON set_components (component_sku)",
    "CREATE INDEX ix_mall_orders_sku ON mall_orders (sku)",
    "CREATE INDEX ix_mall_orders_order_date ON mall_orders (order_date)",
    "CREATE INDEX ix_shipments_sku ON shipments (sku)",
    "CREATE INDEX ix_shipments_ship_date ON shipments (ship_date)",
    "CREATE INDEX ix_mall_settlements_settle_date ON mall_settlements (settle_date)",
]

# 외래 키로 못 거는 값 일치 검사 (0 이어야 한다)
CONSISTENCY = {
    "shipments.sku = 주문 항목 sku": """SELECT COUNT(*) FROM shipments s JOIN mall_orders o
        ON o.order_no = s.order_no AND o.line_no = s.line_no WHERE s.sku <> o.sku""",
    "mall_settlements.mall = 주문 항목 mall": """SELECT COUNT(*) FROM mall_settlements st JOIN mall_orders o
        ON o.order_no = st.order_no AND o.line_no = st.line_no WHERE st.mall <> o.mall""",
    "set_components.set_sku 가 세트": """SELECT COUNT(*) FROM set_components sc JOIN products p
        ON p.sku = sc.set_sku WHERE p.is_set <> 1""",
    "set_components.component_sku 가 단품": """SELECT COUNT(*) FROM set_components sc JOIN products p
        ON p.sku = sc.component_sku WHERE p.is_set <> 0""",
}

# 원본과 DB 가 같은 숫자를 내는지 — 2025-12 월 출고 매출(monthly_shipped_revenue)
REVENUE_SQL = """SELECT SUM(s.ship_qty * o.unit_price) FROM shipments s JOIN mall_orders o
    ON o.order_no = s.order_no AND o.line_no = s.line_no
    WHERE s.ship_date BETWEEN {d1} AND {d2}"""


def source_select(con, table):
    """parquet 컬럼을 SQLite 컬럼 순서대로, 날짜는 문자열로 바꿔 읽는다."""
    desc = con.execute(f"DESCRIBE {table}").fetchall()  # (이름, 타입, ...)
    cols = [r[0] for r in desc]
    exprs = [f"strftime({r[0]}, '%Y-%m-%d') AS {r[0]}" if r[1] == "DATE" else r[0] for r in desc]
    return cols, f"SELECT {', '.join(exprs)} FROM {table}"


def main():
    src = duckdb.connect()
    for t in DDL:
        path = (DATA / f"{t}.parquet").as_posix().replace("'", "''")
        src.execute(f"CREATE VIEW {t} AS SELECT * FROM read_parquet('{path}')")

    if TMP.exists():
        TMP.unlink()
    db = sqlite3.connect(TMP)
    # 넣을 때는 외래 키를 끈다 — 위반 행이 있어도 멈추지 않고 아래 foreign_key_check 로 센다.
    # 파일을 여는 쪽에서 PRAGMA foreign_keys = ON 을 켜면 이후 변경부터 강제된다.
    db.execute("PRAGMA foreign_keys = OFF")

    with db:
        for t, ddl in DDL.items():
            db.execute(ddl)
            cols, sql = source_select(src, t)
            rows = src.execute(sql).fetchall()
            ph = ", ".join("?" * len(cols))
            db.executemany(f"INSERT INTO {t} ({', '.join(cols)}) VALUES ({ph})", rows)
        for ix in INDEXES:
            db.execute(ix)

    ok = True
    print(f"{'테이블':<18}{'원본 행 수':>12}{'DB 행 수':>12}{'외래 키 위반':>14}")
    for t in DDL:
        n_src = src.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        n_db = db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        n_fk = len(db.execute(f"PRAGMA foreign_key_check({t})").fetchall())
        ok &= n_src == n_db and n_fk == 0
        print(f"{t:<18}{n_src:>12,}{n_db:>12,}{n_fk:>14,}")

    print("\n값 일치 검사 (0 이어야 함)")
    for name, sql in CONSISTENCY.items():
        n = db.execute(sql).fetchone()[0]
        ok &= n == 0
        print(f"  {name}: {n}")

    rev_src = src.execute(REVENUE_SQL.format(d1="DATE '2025-12-01'", d2="DATE '2025-12-31'")).fetchone()[0]
    rev_db = db.execute(REVENUE_SQL.format(d1="'2025-12-01'", d2="'2025-12-31'")).fetchone()[0]
    ok &= rev_src == rev_db
    print(f"\n2025-12 월 출고 매출: 원본 {rev_src:,} / DB {rev_db:,}")

    integrity = db.execute("PRAGMA integrity_check").fetchone()[0]
    ok &= integrity == "ok"
    print(f"integrity_check: {integrity}")

    db.close()
    if not ok:
        TMP.unlink()
        print("\n검사 실패 — my_data.db 를 바꾸지 않았습니다.", file=sys.stderr)
        sys.exit(1)
    os.replace(TMP, OUT)
    print(f"\n만들었습니다: {OUT} ({OUT.stat().st_size / 1024 / 1024:.1f} MB)")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    try:
        main()
    finally:
        if TMP.exists():  # 중간에 실패하면 임시 파일을 남기지 않는다
            TMP.unlink()
