-- One-time configuration repair for legacy Admitad imports. Keep URLs in
-- PostgreSQL. Never print tokens or touch availability, sync times or IDs.
BEGIN;
SET LOCAL lock_timeout = '1s';
SET LOCAL statement_timeout = '10s';
DO $upgrade$
DECLARE
  src record;
  feed_ids constant jsonb := '{"baon":"19982","shoppinglive":"25461","serginnetti":"26417","postmeridiem":"25200"}';
  scanned integer := 0;
  changed integer := 0;
BEGIN
  IF (SELECT count(*) FROM alembic_version WHERE version_num = '20261028_0029') <> 1
      OR NOT pg_try_advisory_xact_lock(20261028, 17)
      OR EXISTS (SELECT FROM catalog_refresh_runs WHERE status = 'running') THEN
    RAISE EXCEPTION 'expected idle schema 0029';
  END IF;
  FOR src IN SELECT id, code, feed_url FROM product_sources
      WHERE feed_ids ? code ORDER BY code FOR UPDATE NOWAIT
  LOOP
    scanned := scanned + 1;
    IF src.feed_url IS NULL OR length(src.feed_url) > 8192 OR src.feed_url !~
        ('^https?://export[.]admitad[.]com/ru/webmaster/websites/[0-9]+/products/export_adv_products/[?]' ||
         'user=[A-Za-z0-9._~+%=-]+&code=' || '[A-Za-z0-9._~+%=-]+&feed_id=' ||
         (feed_ids ->> src.code) || '&format=csv$') THEN
      RAISE EXCEPTION 'unexpected saved catalogue source configuration';
    END IF;
    IF src.feed_url LIKE 'http://%' THEN
      UPDATE product_sources SET feed_url = 'https' || substr(src.feed_url, 5)
        WHERE id = src.id AND feed_url = src.feed_url;
      IF NOT FOUND THEN RAISE EXCEPTION 'source changed concurrently'; END IF;
      changed := changed + 1;
    END IF;
  END LOOP;
  IF scanned <> 4 THEN RAISE EXCEPTION 'expected four saved sources'; END IF;
  RAISE NOTICE 'verified % sources, upgraded % to TLS', scanned, changed;
END
$upgrade$;
COMMIT;
