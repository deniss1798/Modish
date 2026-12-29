import unittest

from app.evaluation.embedding_providers import Document, OfflineIndex, Space, HashFallback


class ProviderTests(unittest.TestCase):
    def test_batch_identity_and_fallback(self):
        class Images:
            space = Space('fixture', '1', 'raw', 2, 'image')
            def encode(self, batch):
                if any(doc.image == b'corrupt' for doc in batch):
                    raise ValueError('invalid')
                return [[1., 0.] for doc in batch]
        index = OfflineIndex()
        docs = [Document('p', 'shirt', b'data'), Document('q', 'dress', b'data2')]
        self.assertTrue(index.rebuild(docs, Images(), batch_size=1))
        previous = index.rows['p']
        self.assertTrue(index.rebuild(docs, Images()))
        self.assertIs(index.rows['p'], previous)
        self.assertFalse(index.rebuild([Document('p', 'shirt', b'corrupt')], Images()))
        self.assertIs(index.rows['p'], previous)
        self.assertEqual(index.rebuild_or_fallback([Document('p', 'shirt')], Images()), HashFallback.space)
        with self.assertRaises(ValueError):
            previous.similarity(index.rows['p'])
        old = index.rows['p'].digest
        self.assertTrue(index.rebuild([Document('p', 'trousers')], HashFallback()))
        self.assertNotEqual(index.rows['p'].digest, old)
