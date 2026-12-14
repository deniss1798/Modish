"""Exercise the operations probe against a disposable PostgreSQL fixture."""
import os
from pathlib import Path
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
HEALTH_SQL = Path(__file__).with_name("catalog_refresh17_health.sql").read_text(encoding="utf-8")


@unittest.skipUnless(os.getenv("MODISH_ISOLATED_PG_RUNTIME"), "requires workspace PostgreSQL")
class MerchantHealthTests(unittest.TestCase):
    def setUp(self):
        sys.path.insert(0, str(ROOT / "backend"))
        self.addCleanup(sys.path.remove, str(ROOT / "backend"))
        sys.path.insert(0, str(ROOT / "backend/tests"))
        self.addCleanup(sys.path.remove, str(ROOT / "backend/tests"))
        from isolated_postgres import create_isolated_postgres
        from sqlalchemy.orm import Session
        from sqlalchemy import func
        from app.models import ProductSource, Product

        fixture = create_isolated_postgres(self, namespace="refresh_health")
        self.conn = fixture.engine.raw_connection()
        self.addCleanup(self.conn.close)
        self.query = HEALTH_SQL.replace(
            "pg_catalog, public", f'pg_catalog, "{fixture.schema}"'
        )
        self.assertIn(fixture.schema, self.query)
        with Session(fixture.engine) as db, db.begin():
            for code in ("baon", "shoppinglive", "serginnetti", "postmeridiem"):
                db.add(ProductSource(id=code, code=code, name=code, network="test",
                                     status="ok", last_sync_at=func.now()))
                db.flush()
                db.add(Product(id=code, source=code, source_id=code, external_id=code,
                               title=code, brand=code, category="tops", image_url="",
                               product_url="", price=1000, currency="RUB", is_active=1,
                               is_available=1, is_deleted_from_feed=0,
                               availability_status="in_stock", last_seen_in_feed_at=func.now()))

    def probe(self, expect_error=False):
        import psycopg
        with self.conn.cursor() as cur:
            if expect_error:
                with self.assertRaises(psycopg.errors.RaiseException):
                    cur.execute(self.query)
            else:
                cur.execute(self.query)
        self.conn.rollback()

    def test_all_four_healthy(self):
        self.probe()

    def test_one_late_source_even_when_its_products_are_fresh(self):
        with self.conn.cursor() as cur:
            cur.execute("UPDATE product_sources SET last_sync_at=now()-interval '25 hours' WHERE code='baon'")
        self.conn.commit()
        self.probe(expect_error=True)

    def test_one_store_without_offers(self):
        with self.conn.cursor() as cur:
            cur.execute("UPDATE products SET is_available=0 WHERE source='postmeridiem'")
        self.conn.commit()
        self.probe(expect_error=True)

    def test_missing_source(self):
        with self.conn.cursor() as cur:
            cur.execute("UPDATE product_sources SET code='unexpected' WHERE code='shoppinglive'")
        self.conn.commit()
        self.probe(expect_error=True)

    def test_future_observation(self):
        with self.conn.cursor() as cur:
            cur.execute("UPDATE product_sources SET last_sync_at=now()+interval '10 minutes' WHERE code='baon'")
        self.conn.commit()
        self.probe(expect_error=True)

    def test_unfinished_publication_cannot_hide_behind_fresh_stock(self):
        with self.conn.cursor() as cur:
            cur.execute("""
                INSERT INTO catalog_refresh_runs
                  (id, snapshot_sha256, operation_count, cursor, finalized_sources,
                   last_batch_sha256, status, counts_json, source_states_json, started_at, updated_at)
                VALUES ('fixture', repeat('0',64), 100, 25, 0,
                        repeat('1',64), 'running', '{}', '{}', now()-interval '10 minutes', now())
            """)
        self.conn.commit()
        self.probe()
        with self.conn.cursor() as cur:
            cur.execute("UPDATE catalog_refresh_runs SET started_at=now()-interval '3 hours'")
        self.conn.commit()
        self.probe(expect_error=True)


if __name__ == "__main__":
    unittest.main()
