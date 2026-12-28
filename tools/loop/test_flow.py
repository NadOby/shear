import unittest
from flow import dispatch, promote

brief = 'REPRO parity mismatch\nTRIED reduce input\nQUESTION explain lowering'

class Flow(unittest.TestCase):
    def setUp(self):
        self.s = {}
        dispatch(self.s, {'number':1}, 'old', 'routine')

    def test_infrastructure(self):
        for reason in ('Git mount read-only','quota exhausted','CI pending','network timeout','permission denied','index.lock'):
            self.assertFalse(promote(self.s, brief.replace('parity mismatch',reason), 'old'))
        self.assertFalse(promote(self.s, 'stuck', 'old'))

    def test_retry_and_stale(self):
        self.assertTrue(promote(self.s, brief, 'old'))
        for _ in range(2):
            self.assertEqual(dispatch(self.s, {'number':1}, 'old', 'routine'),'complex')
        self.assertEqual(dispatch(self.s, {'number':1}, 'new', 'routine'),'routine')
        self.assertNotIn('pending',self.s)

    def test_budget(self):
        self.s['used']=['complex','expert']
        self.assertFalse(promote(self.s,brief,'new'))
        dispatch(self.s, {'number':2}, 'new', 'complex')
        self.assertTrue(promote(self.s,brief,'new'))
        dispatch(self.s, {'number':2}, 'new', 'complex')
        self.assertFalse(promote(self.s,brief,'new'))
