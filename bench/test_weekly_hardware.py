import cmath
import math
import unittest
import weekly_hardware as lab


class WeeklyHardwareTests(unittest.TestCase):
    def test_solenoid_sweep_and_center_field(self):
        nominal=lab.experiment(dict(week=6))
        detuned=lab.experiment(dict(week=6,trim1=10.,trim2=10.))
        self.assertAlmostEqual(nominal['dip']/1e6,3.3,places=3)
        self.assertAlmostEqual(nominal['q'],60.,delta=1.)
        self.assertGreater(detuned['s11']-nominal['s11'],20)
        self.assertAlmostEqual(nominal['centerMHz'],nominal['centerMT']*42.577/1000)
        survey=nominal['survey']
        self.assertEqual(survey[len(survey)//2][1:], [nominal['centerMT']]*2)
        self.assertGreater(survey[-1][1],survey[-1][2])
        changed=lab.experiment(dict(week=6,turns=12,length=15.))
        self.assertGreater(changed['inductance'],nominal['inductance'])
        (m1,c1),(m2,c2)=changed['fit']
        rematched=lab.experiment(dict(week=6,turns=12,length=15.,mask1=m1,trim1=c1,mask2=m2,trim2=c2))
        self.assertLess(rematched['s11'],-20)
        self.assertGreater(changed['s11']-rematched['s11'],10)

    def test_width_drive_and_resonance_change_echo(self):
        nominal=lab.experiment(dict(week=7))
        half=lab.experiment(dict(week=7,width=250))
        double=lab.experiment(dict(week=7,width=250,drive=2))
        detuned=lab.experiment(dict(week=7,rf=3310))
        self.assertAlmostEqual(nominal['flips'][0],90.,delta=.5)
        self.assertAlmostEqual(half['flips'][0],nominal['flips'][0]/2)
        self.assertLess(half['atTe'],nominal['atTe']/2)
        self.assertAlmostEqual(double['atTe'],nominal['atTe'],delta=.05)
        self.assertLess(detuned['atTe'],.01*nominal['atTe'])
        self.assertEqual(nominal['peak'],3.3e6)
        long_pulse=lab.experiment(dict(week=7,te=10,width=1500))
        self.assertGreaterEqual(long_pulse['startMs'],5+.75+.1)
        with self.assertRaises(ValueError):
            lab.experiment(dict(week=7,width=1))

    def test_part_one_fft_and_real_samples_share_the_programmed_gate(self):
        for duration,count in [(2.56,2560),(8.192,8192)]:
            data=lab.experiment(dict(week=7,gate=duration))
            self.assertEqual(data['sampleRateHz'],1e6)
            self.assertEqual(data['te'],10.)
            self.assertAlmostEqual(data['startMs']+duration/2,10.)
            self.assertEqual(len(data['rawUv']),count)
            self.assertAlmostEqual(data['df'],1e6/count)
            peak_khz,peak_mv=max(data['spectrum'],key=lambda p:p[1])
            frequency=peak_khz*1000
            direct=sum(v*cmath.exp(-1j*math.tau*i*frequency/1e6) for i,v in enumerate(data['rawUv']))
            self.assertAlmostEqual(2*abs(direct)/count/1000,peak_mv,places=10)
            self.assertAlmostEqual(frequency,100000.,delta=data['df']/2)
            self.assertGreater(data['linewidthHz'],0.)
            self.assertGreater(data['timeSnr'],10.)
        self.assertIsNone(lab.experiment(dict(week=7,drive=0))['linewidthHz'])
        with self.assertRaises(ValueError):
            lab.experiment(dict(week=7,te=30))
        with self.assertRaises(ValueError):
            lab.experiment(dict(week=7,gate=8.2))

    def test_shim_and_repeated_acquisition(self):
        shim=lab.experiment(dict(week=8,x=-.04,z=.03))
        self.assertLess(shim['linewidth'],.2*shim['original'])
        one=lab.experiment(dict(week=8,measurement='averaging'))
        many=lab.experiment(dict(week=8,measurement='averaging',averages=16))
        self.assertEqual(many['adcNoiseRmsUv'],350.)
        self.assertAlmostEqual(many['noise']/one['noise'],.25,delta=.015)
        self.assertAlmostEqual(many['signal']/one['signal'],1.,delta=.02)
        short=lab.experiment(dict(week=8,measurement='averaging',tr=100))
        self.assertLess(short['signal'],.3*one['signal'])
        with self.assertRaises(ValueError):
            lab.experiment(dict(week=8,measurement='averaging',te=10,gate=16))
