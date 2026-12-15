"""Concurrent ASGI runs on independent synthetic catalogues. No sockets or real data."""
from concurrent.futures import ThreadPoolExecutor
from math import ceil
import os
from pathlib import Path
from statistics import median
import sys
from threading import Barrier
from time import perf_counter
from unittest.mock import patch


def main():
    backend = Path(__file__).resolve().parents[1] / 'backend'
    sys.path[:0] = [str(backend), str(backend / 'tests')]
    env = {k: os.environ[k] for k in ('SYSTEMROOT', 'WINDIR', 'TEMP', 'TMP', 'PATH') if k in os.environ}
    env.update(DATABASE_URL='sqlite:///:memory:', APP_ENV='test',
               JWT_SECRET='SYNTHETIC_ISOLATED_JWT', PYTHON_DOTENV_DISABLED='1')
    with patch.dict(os.environ, env, clear=True), patch('dotenv.load_dotenv'):
        from test_outfit_coverage import PROFILES, TasteDeckOutfitCoverageTests
        gate = Barrier(4, timeout=90)

        def run(worker):
            case = TasteDeckOutfitCoverageTests()
            with case.catalogue(PROFILES[worker]):
                case.warmup()
                _, _, first = case.results()
                path = '/shopping-intents'
                samples = {'create': [], 'replay': []}
                gate.wait()
                for n in range(10):
                    payload = {'request_id': f'isolated-journey-{worker}-{n}', 'text': first['text']}
                    for action in samples:
                        start = perf_counter()
                        response = case.request('POST', path, json=payload)
                        duration = perf_counter() - start
                        if action == 'create':
                            original = response
                            case.assertTrue(original['outfits'])
                        else:
                            case.assertEqual(response, original)
                        samples[action].append(duration * 1000)
                return samples

        with ThreadPoolExecutor(max_workers=4) as executor:
            runs = list(executor.map(run, range(4)))
        for action in runs[0]:
            data = sorted(t for row in runs for t in row[action])
            print(f'{action}: workers=4 n={len(data)} p50={median(data):.2f}ms '
                  f'p95={data[ceil(.95 * len(data))-1]:.2f}ms errors=0')


if __name__ == '__main__':
    main()
