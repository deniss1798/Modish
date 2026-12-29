import unittest
from datetime import datetime, timedelta, timezone

from app.evaluation.learning_readiness import training_evidence, association_counts, item_similarity


class ReadinessTests(unittest.TestCase):
    def test_no_invented_negatives(self):
        now = datetime.now(timezone.utc)
        viewed = [('a','like'), ('b','dislike'), ('c','skip'), ('d','view'), ('e','impression'),
                  ('f','save'), ('f','unsave'), ('g','undone'), ('h','save')]
        rows = [dict(user='u', product=p, id=str(i), event=e, at=now+timedelta(days=i-8))
                for i,(p,e) in enumerate(viewed)]
        evidence = training_evidence(rows + rows, now)
        self.assertEqual(list(evidence.triples()), [('u','a','b')])
        self.assertNotIn(('u','e'), evidence.seen)
        self.assertFalse(evidence.diagnostics()['training_enabled'])
        self.assertIsNone(item_similarity(evidence.matrix,'a','b', min_overlap=2, shrinkage=3))

    def test_session_statistics_and_support(self):
        baskets = {1:{'a','b'}, 2:{'a','b'}, 3:{'a'}, 4:{'c'}}
        rules = list(association_counts(baskets, min_support=2))
        self.assertEqual(len(rules), 2)
        self.assertEqual(rules[0][2], {'support':.5, 'confidence':2/3, 'lift':4/3})
        similarity = item_similarity({'u':{'a':1,'b':1},'v':{'a':1,'b':1}},
                                     'a','b',min_overlap=2,shrinkage=2)
        self.assertEqual(similarity, {'cosine':.5,'jaccard':1.})
