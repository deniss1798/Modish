"""Exercise the local HTTP stack with a shared disposable PostgreSQL schema.

Never consult the app database or its credentials. The workspace PG fixture
checks the loopback port and the server's data directory before creating a
schema. Only generated users and the synthetic outfit coverage catalogue run.
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, ExitStack
from datetime import datetime, timezone
import json
from math import ceil
import os
from pathlib import Path
import socket
from statistics import median
import sys
from threading import Barrier, Thread
from time import perf_counter, sleep
from unittest import TestCase
from unittest.mock import patch


WORKERS = 4
ROUNDS = 10


@contextmanager
def serve(app):
    import uvicorn

    with socket.socket() as listener:
        listener.bind(('127.0.0.1', 0))
        server = uvicorn.Server(uvicorn.Config(app, access_log=False, log_level='warning',
                                               lifespan='off', loop='asyncio'))
        thread = Thread(target=server.run, kwargs={'sockets': [listener]}, daemon=True)
        thread.start()
        try:
            deadline = perf_counter() + 10
            while not server.started:
                if not thread.is_alive() or perf_counter() > deadline:
                    raise RuntimeError('Local benchmark server did not start')
                sleep(.01)
            yield 'http://127.0.0.1:' + str(listener.getsockname()[1])
        finally:
            server.should_exit = True
            thread.join(10)
            if thread.is_alive():
                raise RuntimeError('Local benchmark server did not stop')


def benchmark():
    from fastapi import FastAPI
    import httpx
    from sqlalchemy import func, select
    from sqlalchemy.orm import sessionmaker
    from app.api.deps import create_access_token, get_db
    from app.models import Product, ShoppingIntent, User
    from isolated_postgres import create_isolated_postgres
    from test_outfit_coverage import PROFILES, TasteDeckOutfitCoverageTests, onboarding_router, intents_router

    with ExitStack() as stack:
        checks = TestCase()
        def cleanup():
            if not checks.doCleanups():
                raise RuntimeError('Isolated benchmark cleanup failed')

        stack.callback(cleanup)
        pg = create_isolated_postgres(checks, namespace='shared_load', pool_size=WORKERS + 2)
        sessions = sessionmaker(bind=pg.engine, autoflush=False)
        cases = []
        with sessions.begin() as db:
            for worker in range(WORKERS):
                case = TasteDeckOutfitCoverageTests()
                case.profile = PROFILES[2]  # Identical fit, same SKU pool, different owners.
                case.user_id = f'benchmark-{worker}'
                case.sessions = sessions
                db.add(User(id=case.user_id, email=f'{case.user_id}@example.test', password_hash='unused'))
                case.headers = {'Authorization': 'Bearer ' + create_access_token(case.user_id)}
                cases.append(case)
            seed = cases[0]
            seed.observed_at = datetime.now(timezone.utc)
            seed.ledger = {}
            seed._seed(db)
        with sessions() as db:
            catalogue_size = db.scalar(select(func.count()).select_from(Product))

        def database():
            with sessions() as db:
                yield db

        app = FastAPI()
        app.include_router(onboarding_router)
        app.include_router(intents_router)
        app.dependency_overrides[get_db] = database
        url = stack.enter_context(serve(app))
        for case in cases:
            case.ledger = seed.ledger
            case.client = stack.enter_context(httpx.Client(base_url=url, trust_env=False, timeout=30))
            case.warmup()
            checks.assertTrue(case.request('POST', '/onboarding/complete')['completed'])

        gate = Barrier(WORKERS, timeout=60)

        def run(case):
            samples = {key: [] for key in ('create', 'replay', 'replace')}
            ids = set()

            def timed(action, path, body):
                start = perf_counter()
                response = case.request('POST', path, json=body)
                samples[action].append((perf_counter() - start) * 1000)
                return response

            gate.wait()
            for index in range(ROUNDS):
                # The same public request key across owners must stay isolated.
                payload = {'request_id': f'parallel-intent-{index}', 'text': 'Образ до 10000 без платья'}
                first = timed('create', '/shopping-intents', payload)
                case.assert_outfits(first['outfits'], intent=True)
                ids.add(first['id'])
                original = first['outfits'][0]
                changed = timed('replace', f"/shopping-intents/{first['id']}/outfits/{original['id']}/replace",
                                {'slot': 'shoes', 'expected_version': first['version']})
                checks.assertEqual(changed['version'], first['version'] + 1)
                current = changed['outfits'][0]
                checks.assertNotEqual(current['items']['shoes'], original['items']['shoes'])
                checks.assertEqual(current['items'], {**original['items'], 'shoes': current['items']['shoes']})
                checks.assertLessEqual(current['total_price'], case.profile.budget)
                replay = timed('replay', '/shopping-intents', payload)
                checks.assertEqual(replay, first)
            return samples, ids

        start = perf_counter()
        with ThreadPoolExecutor(max_workers=WORKERS) as executor:
            results = list(executor.map(run, cases))
        elapsed = perf_counter() - start
        expected = WORKERS * ROUNDS
        checks.assertEqual(len(set().union(*(ids for _, ids in results))), expected)
        with sessions() as db:
            for case, (_, ids) in zip(cases, results):
                stored = db.execute(select(ShoppingIntent.id, ShoppingIntent.version)
                                    .where(ShoppingIntent.user_id == case.user_id)).all()
                checks.assertEqual(dict(stored), {key: 2 for key in ids})
        report = {'workers': WORKERS, 'rounds': ROUNDS, 'catalogue_rows': catalogue_size,
                  'distinct_intents': expected, 'elapsed_seconds': round(elapsed, 2),
                  'requests_per_second': round(3 * expected / elapsed, 2)}
        for key in results[0][0]:
            series = sorted(duration for samples, _ in results for duration in samples[key])
            checks.assertEqual(len(series), expected)
            report[key] = {'n': expected, 'p50_ms': round(median(series), 2),
                           'p95_ms': round(series[ceil(.95 * expected) - 1], 2)}
        return report


def main():
    root = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(root / 'backend'), str(root / 'backend' / 'tests')]
    env = {k: os.environ[k] for k in ('SYSTEMROOT', 'WINDIR', 'TEMP', 'TMP', 'PATH') if k in os.environ}
    env.update(APP_ENV='test', DATABASE_URL='sqlite:///:memory:', PYTHON_DOTENV_DISABLED='1',
               JWT_SECRET='SYNTHETIC_ISOLATED_JWT',
               MODISH_ISOLATED_PG_RUNTIME=str(root / '.tmp' / 'alpha12-pg-runtime.json'))
    with patch.dict(os.environ, env, clear=True), patch('dotenv.load_dotenv'):
        print(json.dumps(benchmark(), indent=2))


if __name__ == '__main__':
    main()
