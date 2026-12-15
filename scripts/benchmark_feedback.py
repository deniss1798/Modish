"""Local handler latency only. No credentials, real catalogue, HTTP or persistent DB."""
from math import ceil
import os
from pathlib import Path
from statistics import median
import sys
from time import perf_counter
from unittest.mock import patch


def main():
    backend = Path(__file__).resolve().parents[1] / 'backend'
    sys.path[:0] = [str(backend), str(backend / 'tests')]
    environment = {key: os.environ[key] for key in ('SYSTEMROOT', 'WINDIR', 'TEMP', 'TMP', 'PATH')
                   if key in os.environ}
    environment.update(DATABASE_URL='sqlite:///:memory:', APP_ENV='test',
                       JWT_SECRET='SYNTHETIC_ISOLATED_JWT', PYTHON_DOTENV_DISABLED='1')
    with patch.dict(os.environ, environment, clear=True), patch('dotenv.load_dotenv'):
        from test_feedback_semantics import FeedbackSemanticsTests
        from app.api.recommendations import EventRequest, recommendations_events

        fixture = FeedbackSemanticsTests()
        fixture.setUp()
        try:
            product_id = fixture.product.id
            fixture.db.commit()
            times = []
            for index in range(65):
                start = perf_counter()
                response = recommendations_events(
                    EventRequest(event_type='like', product_id=product_id,
                                 client_event_id=f'bench-{index:016d}', meta={'surface': 'feed'}),
                    db=fixture.db, credentials=fixture.credentials)
                elapsed = (perf_counter() - start) * 1000
                if response['status'] != 'ok' or response.get('idempotent'):
                    raise RuntimeError(f'Unexpected feedback response at sample {index}')
                if index >= 5:
                    times.append(elapsed)
            p95 = sorted(times)[ceil(.95 * len(times)) - 1]
            print(f'n={len(times)} p50={median(times):.2f}ms p95={p95:.2f}ms errors=0')
        finally:
            fixture.tearDown()


if __name__ == '__main__':
    main()
