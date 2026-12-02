"""Independent reference cases for the nominal model; run with unittest."""
import inspect
import math
import unittest

import physics as m
from serve import SOURCES, calculate


def parameters():
    return dict(turns=14, length=15, diam=15.875, te=10, gx=0, lo=3200, gain=60)


def sample_frame(**updates):
    args = dict(params=parameters(), columns=[1]*48, referenceArea=48,
                time=11, probes=['T4','out'], carrier=True)
    args.update(updates)
    return calculate(args)


class PhysicsTests(unittest.TestCase):
    def test_matched_coil_and_gates(self):
        feed, current = m.coil_drive(14,15,15.875)
        self.assertAlmostEqual(feed,.5)
        self.assertGreater(current,0)
        self.assertNotAlmostEqual(m.coil_factors(20,15,15.875)[1],1)
        for time,ratio in [(1,10**(-.3)), (6,1.)]:
            f=sample_frame(time=time,probes=['W1','T1'],carrier=False)
            self.assertEqual(f['values'][0],1)
            self.assertAlmostEqual(f['values'][1],ratio)
            self.assertEqual(sample_frame(time=time,probes=['T3','out'])['values'],[0,0])

    def test_nominal_chain(self):
        echo=math.exp(-10/80)
        expected=echo*1e-4
        for gain in (0,40,60):
            f=sample_frame(params=dict(parameters(),gain=gain),probes=['T2','T3'],carrier=False)
            self.assertAlmostEqual(f['values'][0],expected)
            self.assertAlmostEqual(f['values'][1],expected*10**(gain/20))
            output=sample_frame(params=dict(parameters(),gain=gain),carrier=False)
            expected_t4=expected*10**(gain/20)/math.sqrt(1+(3.3/3.5)**2)
            for value in output['values']:
                self.assertAlmostEqual(value,expected_t4)
        self.assertEqual(sample_frame(columns=[0]*48)['values'],[0.,0.])

    def test_frequency_from_delivered_waveforms(self):
        for lo,expected_if in [(3200,100000),(3210,90000)]:
            f=sample_frame(params=dict(parameters(),lo=lo))
            for wave,hz in zip(f['traces'],(3300000,expected_if)):
                # Estimate tone from sign changes with fractional-sample interpolation.
                zeros=[(i-left/(right-left))*16e-6/(len(wave)-1)
                       for i,(left,right) in enumerate(zip(wave,wave[1:]))
                       if left*right<0]
                self.assertGreaterEqual(len(zeros),2)
                observed=(len(zeros)-1)/(2*(zeros[-1]-zeros[0]))
                self.assertAlmostEqual(observed,hz,delta=hz*1e-4)

    def test_phase_and_timing(self):
        cols=[0]*48
        cols[35]=1
        area=m.gradient_area(11,10,1)
        angle=2*math.pi*42.57*((35.5/48)-.5)*.02
        self.assertAlmostEqual(m.phantom_sum(cols,1,area).real,math.cos(angle))
        self.assertAlmostEqual(m.phantom_sum(cols,1,area).imag,math.sin(angle))
        self.assertEqual(m.gradient_area(6,10,1),0)
        for te in (6,10,18):
            self.assertAlmostEqual(m.spin_echo(1+te,te,1),math.exp(-te/80))
            self.assertEqual(sample_frame(params=dict(parameters(),te=te),time=1+te)['phase'],'Acquire echo')

    def test_source_and_invalid_input(self):
        self.assertIn(inspect.getsource(m.preamp),SOURCES['T3'])
        for gain in (-1,61,float('nan')):
            with self.assertRaises(ValueError):
                sample_frame(params=dict(parameters(),gain=gain))

if __name__ == '__main__':
    unittest.main()
