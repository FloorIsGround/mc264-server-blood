"""Cross-check the view-8 scorer using all combinations of two solids and two air states."""
from collections import Counter
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json
import unittest

from bam_holdout import PLAN
from bam_holdout_replay import targets
from bam_holdout_score import AIR, JAVA, PAIRS, ROLES, add_blocks, inspect, packet_rows, range_stats
from bam_schedule_report import comparison
from reference import BUNDLE_DIGEST, digest


class HoldoutScoring(unittest.TestCase):
    def test_replay_keeps_route_order_and_original_defaults(self):
        plan = json.loads(PLAN.read_bytes())
        seed = next(iter(plan['seeds']))
        route = [(*site, tuple(point)) for site, point in
                 zip(plan['route'], plan['seeds'][seed], strict=True)]
        self.assertEqual(list(targets(plan, seed)), route[1:5])
        selected = ['jagged_peaks', 'untargeted']
        self.assertEqual(list(targets(plan, seed, selected)), [route[0], route[3]])
        self.assertEqual(list(targets(plan, seed, ['untargeted'])), [route[0]])

    def test_all_pairs_and_four_reference_controls(self):
        variants = [*sorted(AIR)[:2],1,2]
        self.assertEqual(len(set(variants)),4)
        data = list(product(variants,repeat=6))
        for rows in [data[:100],data[100:1050],data[1050:],[(1,)*6],[(1,)*5+(2,)],data]:
            pairs = [Counter() for _ in PAIRS]
            control = [Counter() for _ in JAVA]
            stable = Counter()
            shared, histogram = packet_rows(list(zip(*rows,strict=True)))
            transitions = dict(java=Counter(),arm=Counter())
            add_blocks(pairs,histogram,shared,stable,control,transitions)
            for role in transitions:
                self.assertEqual(transitions[role].total(),sum(c[role] for c in control))
            for (i,j),pair in zip(PAIRS,pairs,strict=True):
                occupied = [a for a in rows if {a[i],a[j]}-AIR]
                self.assertEqual(pair['different'],sum(a[i]!=a[j] for a in rows))
                self.assertEqual(pair['filled'],len(occupied))
                self.assertEqual(pair['wrong'],sum(a[i]!=a[j] for a in occupied))
            for i in JAVA:
                # Omit Java i explicitly rather than using the scorer's vote count.
                four = [a for a in rows if len(set(a[:i]+a[i+1:5]))==1]
                for kind,which in [('java',i),('arm',5)]:
                    outside = 0
                    for row in four:
                        agreed = row[(i+1)%5]
                        if row[which]!=agreed and {row[which],agreed}-AIR:
                            outside += 1
                    self.assertEqual(control[i][kind],outside)
            self.assertEqual(stable.total(),sum(len(set(a[:5]))==1 and a[0]!=a[5] and bool(set(a)-AIR)
                                                for a in rows))

    @patch('bam_holdout_score.print')
    def test_candidate_is_separate_and_needs_the_frozen_settings(self, _progress):
        plan = json.loads(PLAN.read_bytes())
        seed = int(next(iter(plan['seeds'])))
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            candidate = root/'recheck'
            for role in [*ROLES,'candidate']:
                base = (candidate if role=='candidate' else root)/str(seed)/role
                base.mkdir(parents=True)
                proof = dict(seed=seed,role=role,plan=digest(PLAN),bundle=BUNDLE_DIGEST)
                if role in ('arm','candidate'):
                    proof.update(binary=plan['arm_sha256'] if role=='arm' else 'a'*64,
                                 settings=dict(simulation=plan['simulation'],workers=4),
                                 stats=dict(save_images=dict(failed=0)))
                (base/'complete.json').write_text(json.dumps(proof))
            with patch('bam_holdout_score.read_view') as read, patch('bam_holdout_score.score_site',return_value=dict(unanimous=0)):
                read.return_value = seed,{},{}
                result = inspect(root,seed,candidate)
                self.assertEqual(result['baseline'],plan['arm_sha256'])
                self.assertEqual(result['arm'],'a'*64)
                self.assertEqual(read.call_count,len(plan['route'])*len(ROLES))
                for i,call in enumerate(read.call_args_list):
                    role = ROLES[i%6]
                    expected = candidate/str(seed)/'candidate' if role=='arm' else root/str(seed)/role
                    self.assertEqual(call.args[0],expected)
                proof['settings']['workers']=3
                (base/'complete.json').write_text(json.dumps(proof))
                with self.assertRaises(AssertionError):
                    inspect(root,seed,candidate)

    def test_scheduler_counts_individual_pairs_separately_from_range_overlap(self):
        def site(errors, java=4):
            pairs = [dict(wrong=v, filled=1000, chunks=329, biome_chunks=329, exact=300)
                     for v in [2]*5+[java]*5+errors]
            return dict(world='overworld',center=[0,0],pairs=pairs,unanimous=0)
        previous = site([5,6,7,8,9])
        now = site([1,2,4,6,8])
        row = comparison(previous,now)
        self.assertEqual((row['before_band'],row['before_in_range']),('above',0))
        self.assertEqual((row['after_band'],row['after_in_range']),('overlap',2))
        gap = comparison(previous,site([1,1,5,7,8]))
        self.assertEqual((gap['after_band'],gap['after_in_range']),('overlap',0))
        with self.assertRaises(AssertionError):
            comparison(previous,site([1,2,4,6,8],java=5))

    def test_strict_separation_and_boundary_ties(self):
        def band(value):
            return range_stats(dict(pairs=[dict(wrong=n,filled=1000) for n in [1]*5+[4]*5+value]))['band']
        self.assertEqual(band([4,5,5,5,5]),'overlap')
        self.assertEqual(band([5]*5),'above')
        self.assertEqual(band([0]*5),'below')
        self.assertEqual(band([0,0,0,0,1]),'overlap')


if __name__=='__main__':
    unittest.main()
