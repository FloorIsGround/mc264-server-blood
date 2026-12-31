"""Check the route comparison without any server or private recordings."""
import unittest

from bam_navigation_report import crossing, geometry, matches, score


def run(points, first=4.0):
    return dict(hit=first is not None, first_s=first, path=points, max_y=0, min_y=0,
                closest=points[-1][1])


class NavigationScoring(unittest.TestCase):
    def test_pause_and_packet_density_do_not_change_geometry(self):
        a = run([(0,10,0,0),(1,8,0,0),(4,2,0,0)])
        b = run([(0,10,0,0),(1,10,0,0),(2,8,0,0),(3,6,0,0),(5,2,0,0)],5)
        self.assertAlmostEqual(geometry(a,b),0)
        result = score('straight',[a],[b])
        self.assertEqual(result['pursuit_mae_s'],0)
        self.assertEqual(result['swing_mae_s'],1)

    def test_switchback_requires_both_crossings_on_one_reference(self):
        a = run([(0,10,0,0),(1,7,0,2),(3,3,0,-3),(4,2,0,-1)])
        b = run([(0,10,0,0),(1,7,0,3),(3,3,0,-2),(4,2,0,-1)])
        mixed = run([(0,10,0,0),(1,7,0,2),(3,3,0,-2),(4,2,0,-1)])
        self.assertEqual(score('switchback',[a,b],[a,b,mixed])['matches'],2)
        self.assertEqual(crossing(a['path'],5),-.5)

    def test_no_swing_does_not_make_a_fall_a_match(self):
        safe = run([(0,10,0,0),(1,7.2,0,0)],None)
        self.assertTrue(matches('chasm',safe,safe))
        self.assertFalse(matches('chasm',safe,dict(safe,min_y=-7)))
        self.assertFalse(matches('chasm',safe,dict(safe,closest=9)))
        self.assertEqual(geometry(safe,safe),0)

    def test_missing_crossing_and_wrong_height(self):
        gate = run([(0,10,0,0),(4,2,0,0)])
        self.assertFalse(matches('gate',gate,dict(gate,max_y=1.25)))
        self.assertFalse(matches('gate',gate,run([(0,10,0,0),(1,6,0,0)])))


if __name__=='__main__':
    unittest.main()
