-- Run with psql -X -v ON_ERROR_STOP=1. No URLs, access tokens or user rows.
-- Check the last completed observations while a new batch may be in flight.
BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY;
SET LOCAL statement_timeout = '15s';
SET LOCAL lock_timeout = '1s';
SET LOCAL TIME ZONE 'UTC';
SET LOCAL search_path = pg_catalog, public;

DO $health$
DECLARE
  src record;
  failed boolean := false;
  reason text;
BEGIN
  FOR src IN
    WITH expected(code) AS (
      VALUES ('baon'), ('shoppinglive'), ('serginnetti'), ('postmeridiem')
    )
    SELECT e.code, s.id, s.status, s.last_sync_at, count(p.id) AS active_in_stock
    FROM expected e
    LEFT JOIN product_sources s ON s.code = e.code
    LEFT JOIN products p ON p.source_id = s.id AND p.source = s.code
      AND p.last_seen_in_feed_at BETWEEN now() - interval '72 hours' AND now() + interval '5 minutes'
      AND p.is_active = 1 AND p.is_available = 1 AND p.is_deleted_from_feed = 0
      AND p.availability_status IN ('in_stock', 'available')
    GROUP BY e.code, s.id, s.status, s.last_sync_at ORDER BY e.code
  LOOP
    reason := CASE
      WHEN src.id IS NULL THEN 'missing_source'
      WHEN src.status IS DISTINCT FROM 'ok' THEN 'source_not_ready'
      WHEN src.last_sync_at IS NULL THEN 'no_observation'
      WHEN src.last_sync_at > now() + interval '5 minutes' THEN 'clock_error'
      WHEN src.last_sync_at < now() - interval '72 hours' THEN 'expired'
      WHEN src.active_in_stock = 0 THEN 'no_available_products'
      WHEN src.last_sync_at < now() - interval '24 hours' THEN 'late'
      ELSE 'ok'
    END;
    RAISE NOTICE '% % observed_at=% active_in_stock=%',
      src.code, reason, src.last_sync_at, src.active_in_stock;
    failed := failed OR reason <> 'ok';
  END LOOP;

  IF EXISTS (SELECT FROM catalog_refresh_runs
             WHERE status = 'running' AND started_at < now() - interval '2 hours') THEN
    RAISE EXCEPTION 'catalogue publication exceeded its deadline';
  END IF;
  IF failed THEN
    RAISE EXCEPTION 'catalogue source needs attention';
  END IF;
END
$health$;
ROLLBACK;
