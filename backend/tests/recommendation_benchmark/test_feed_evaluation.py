import unittest
from datetime import datetime, timedelta, timezone

from app.evaluation.feed_evaluation import action_rates, compare_snapshots, temporal_split
from app.evaluation.ranking_metrics import average_precision_at_k, intra_list_diversity


class FeedEvaluationTests(unittest.TestCase):
    def test_map_and_ild(self):
        self.assertAlmostEqual(average_precision_at_k(['a','a','b','c'], ['a','c'], 3), (1+2/3)/2)
        self.assertEqual(average_precision_at_k(['a'], [], 2), 0)
        self.assertEqual(intra_list_diversity([{'a': 2}, {'b': 1}]), 1)
        self.assertIsNone(intra_list_diversity([{}, {'b': 1}]))

    def test_time_and_delivery(self):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        a,b,c = (start + timedelta(days=i) for i in (1,2,3))
        rows = [dict(user='u', product='p', impression_id='x', at=t, event=e) for t,e in
                [(start,'view'),(a,'view'),(a,'like'),(a,'like'),(b,'skip'),(c,'save')]]
        self.assertEqual(list(map(len, temporal_split(rows,a,b,c))), [1,3,1])
        self.assertEqual(action_rates(rows)['LikeRate'], 1)
        self.assertNotIn('PurchaseConversionRate', action_rates(rows))
        self.assertIsNone(action_rates(rows[-2:])['LikeRate'])
        snapshots = {name: dict(at=t, trained_until=t, catalogue_version='1', dataset_version='fixture',
             eligible={'u': {'p'}}, catalogue={'p': {}}, rankings={'control': {'u': ['p']}})
             for name,t in [('validation',a), ('test',b)]}
        def compare():
            return compare_snapshots(rows, snapshots, validation_start=a, test_start=b, end=c, k=1)
        result = compare()
        self.assertEqual(result['validation']['versions']['control']['MAP@1'], 1)
        self.assertEqual(result['test']['versions']['control']['MAP@1'], 0)
        snapshots['validation']['trained_until'] = b
        with self.assertRaises(ValueError):
            compare()
