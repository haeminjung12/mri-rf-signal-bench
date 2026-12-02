import math
import unittest
from receiver_lab import experiment, filter_gain


class ReceiverLabTests(unittest.TestCase):
    def test_tone_pad_preamp_filter_and_frequency_conversion(self):
        chain=[experiment(dict(probe=p)) for p in ('source','T2','T3','T4','mixer','IF')]
        self.assertEqual([p['frequencyHz'] for p in chain],[3.3e6]*4+[100e3]*2)
        self.assertEqual(chain[4]['sumHz'],6.5e6)
        for p,db in zip(chain,(0,-60,60,-1,-20*math.log10(2),20*math.log10(2))):
            self.assertAlmostEqual(p['gainDb'],db)
        self.assertAlmostEqual(chain[1]['outputV'],.0015)
        self.assertAlmostEqual(filter_gain(3.5e6),2**-.5)
        self.assertEqual(chain[3]['aliasHz'],300e3)
        moved=experiment(dict(probe='IF',loMHz=3.21))
        self.assertAlmostEqual(moved['frequencyHz'],90e3)
        rejected=experiment(dict(probe='IF',loMHz=2.9))
        self.assertEqual(rejected['outputV'],0)
        coincident=experiment(dict(probe='mixer',rfMHz=3.0,loMHz=2.9))
        self.assertIsNone(coincident['outputV'])
        self.assertIsNone(coincident['gainDb'])

    def test_lo_response_and_zero_drive(self):
        sweep=experiment(dict(probe='mixer'))['driveSweep']
        self.assertEqual(sweep[0][1],0.)
        nominal=sweep[4][1]
        self.assertAlmostEqual(sweep[2][1],nominal/2)
        self.assertGreater(sweep[-1][1],nominal)
        self.assertLess(sweep[-1][1]/nominal,4/math.pi)
        at_zero=experiment(dict(probe='IF',loV=0))
        self.assertEqual(at_zero['traceV'],[0.]*128)
        self.assertIsNone(at_zero['gainDb'])

    def test_noise_floor_and_bandwidth(self):
        source=experiment(dict(source='termination',probe='source'))
        self.assertAlmostEqual(source['noiseRmsV'],.0003/math.sqrt(12),delta=3e-6)
        self.assertLess(abs(source['dcV']),4*source['noiseRmsV']/math.sqrt(source['count']))
        after=experiment(dict(source='termination',probe='T4'))
        self.assertGreater(after['noiseRmsV'],source['noiseRmsV']*8)
        narrow=experiment(dict(source='termination',probe='T3',bandwidthKHz=500))
        wide=experiment(dict(source='termination',probe='T3',bandwidthKHz=2000))
        independent=lambda b: math.sqrt(1.380649e-23*290*50*b*10**(2.5/10)*1000**2+.0003**2/12)
        for observed,bw in ((narrow,500000),(wide,2000000)):
            self.assertAlmostEqual(observed['noiseRmsV']/independent(bw),1.,delta=.04)
        self.assertGreater(wide['noiseRmsV'],narrow['noiseRmsV']*1.9)
        quiet=experiment(dict(source='tone',sourceV=0,probe='T4'))
        self.assertAlmostEqual(quiet['noiseRmsV'],after['noiseRmsV'],delta=1e-8)
