import math
import unittest

import weekly_project as lab


class ProjectTests(unittest.TestCase):
    def test_fit_recovers_tissue_time_from_demodulated_adc(self):
        data=lab.experiment({'t2Ms':60,'echoTimesMs':[90,10,30,60]})
        self.assertAlmostEqual(data['fittedMs'],60,places=2)
        for (te,magnitude),samples in zip(data['points'],data['tracesMv']):
            # Ten IF cycles in the gate. Recover both quadratures separately.
            angle=2*math.pi*data['ifKhz']*data['adcIntervalUs']/1000
            i=sum(v*math.cos(angle*n) for n,v in enumerate(samples))
            q=sum(v*math.sin(angle*n) for n,v in enumerate(samples))
            self.assertAlmostEqual(2*math.hypot(i,q)/len(samples),magnitude)
        self.assertAlmostEqual(data['points'][-1][1]/data['points'][0][1],math.exp(-80/60),places=5)
        faster=lab.experiment({'t2Ms':25,'echoTimesMs':[10,30,90]})
        self.assertAlmostEqual(faster['fittedMs'],25,places=2)
        self.assertLess(faster['points'][-1][1],data['points'][-1][1])

    def test_timing_must_allow_fit(self):
        for tes in ([10,10,20],[2,10,20],[10,20],[10,float('nan'),20]):
            with self.assertRaisesRegex(ValueError,'different echo times'):
                lab.experiment({'echoTimesMs':tes})
