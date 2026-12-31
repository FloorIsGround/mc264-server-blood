"""Exercise observation criteria without a running server."""
import unittest

from bam_specialists import CASES
from bam_specialists_report import decision, score


def sample(**updates):
    row = dict(near=8.,far=7.,high=3.,low=0.,signals=[],swings=[],wall_s=None,
               path=[[0,8,3,0],[1,7,3,0]])
    row.update(updates)
    return row


class SpecialistScoring(unittest.TestCase):
    def test_differentiate_beam_and_projectile(self):
        self.assertFalse(decision('guardian_pool',sample(signals=[('fireball',1)])))
        self.assertTrue(decision('guardian_pool',sample(signals=[('beam',1)])))
        self.assertFalse(decision('guardian_hidden',sample(signals=[('beam',1)])))
        self.assertTrue(decision('ghast_level',sample(signals=[('fireball',1),('fireball',4)])))
        self.assertFalse(decision('ghast_level',sample(signals=[('fireball',1),('fireball',1.1)])))

    def test_wall_must_appear_before_the_actor_passes(self):
        row = sample(near=.3,wall_s=2,path=[[0,9,5,0],[1,.3,1,0],[3,7,3,0]])
        self.assertFalse(decision('vex_wall',row))
        self.assertTrue(decision('vex_wall',dict(row,wall_s=.8)))

    def test_keep_split_control_out_of_denominator(self):
        ref = {k:[sample(),sample()] for k in CASES}
        ref['vex_dive'][0] = sample(near=.1)
        records = list(score({'java':('java',ref),'after':('candidate',ref)}))
        skip = [r for r in records if r['match']=='']
        self.assertEqual(len(skip),4)
        self.assertTrue(all(r['case']=='vex_dive' for r in skip))


if __name__=='__main__':
    unittest.main()
