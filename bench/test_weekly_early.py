"""Manual-derived controls checked against independent analytic results."""
from math import log10
import unittest

import weekly_early as w


class WeeklyEarlyTests(unittest.TestCase):
    def test_rectangular_pulse_fft(self):
        for duration in (10,100,250,600):
            data=w.experiment({'week':1,'controls':{'widthUs':duration,'view':'Full spectrum'}})
            waveform=data['plots'][0]['traces'][0]['points']
            fft=dict(data['plots'][1]['traces'][0]['points'])
            self.assertEqual(sum(y for _,y in waveform),duration)
            self.assertEqual(len(fft),1000)
            self.assertAlmostEqual(fft[0],1.)
            self.assertAlmostEqual(data['fftPeak'],duration)
            self.assertEqual(data['firstNullHz'],1e6/duration)
            if (1000/duration).is_integer():
                self.assertLess(fft[1000/duration],1e-8)

    def test_loopback_trigger_aliasing_and_filter(self):
        defaults=w.loopback({})
        self.assertEqual((defaults['count'],defaults['aliasHz']),(8000,300000))
        a=w.loopback({'trigger':'Halfway through first','frequencyKHz':1000,'phaseDeg':90})
        raw=dict(a['plots'][1]['traces'][0]['points'])
        self.assertEqual(a['startMs'],3.2)
        self.assertAlmostEqual(raw[3.2],1)
        self.assertEqual(a['aliasHz'],0)
        avg=w.loopback({'frequencyKHz':1000,'sampling':'Average','phaseDeg':90})
        self.assertLess(max(abs(y) for _,y in avg['plots'][1]['traces'][0]['points']),1e-10)
        b=w.loopback({'trigger':'1 ms before second','gateMs':20})
        self.assertAlmostEqual(b['startMs'],5.4)
        self.assertEqual(b['count'],8192)
        self.assertAlmostEqual(b['endMs']-b['startMs'],8.192)

    def test_sequence_control_timing(self):
        for te in (5,8,10):
            d=w.pulse_timing({'teMs':te})
            p=d['predelayMs']
            self.assertAlmostEqual(p+1,te/2)
            self.assertAlmostEqual(d['echoMs'],p+.5+te)
            self.assertAlmostEqual((d['adcEndMs']+d['adcStartMs'])/2,d['echoMs'])
            analog,digital,capture=d['plots']
            self.assertEqual(analog['xDomain'],digital['xDomain'])
            self.assertEqual([i for i in analog['traces'][0]['points'] if i[1]==1.5],
                             [[p,1.5],[p+1,1.5],[p+te/2,1.5],[p+te/2+1,1.5]])
            self.assertEqual(analog['traces'][1]['points'][1:4],[[p+1,0],[p+1.5,2],[p+2,0]])

    def test_attenuator_switch_and_loaded_power(self):
        a=w.transmit_frontend({'sourceV':3})
        for v,p in zip(a['centerV'],a['powerMw']):
            self.assertAlmostEqual(p,1000*v*v/(2*50))
        t1,t2=a['plots'][0]['traces'][1:]
        self.assertAlmostEqual(max(y for t,y in t1['points'] if t<4),3*10**(-6/20))
        self.assertGreater(max(y for _,y in t1['points']),max(y for _,y in t2['points']))
        rx=w.transmit_frontend({'sourceV':3,'attenuation':'Always 0 dB','switch':'Receive','sweep':'Switch loss'})
        self.assertAlmostEqual(20*log10(3/rx['centerV'][1]),50)
        self.assertTrue(all(abs(loss-50)<1e-10 for _,loss in rx['plots'][-1]['traces'][0]['points']))
        shifted=w.transmit_frontend({'attDelayUs':400})
        self.assertAlmostEqual(*shifted['centerV'])

    def test_reject_out_of_range_controls(self):
        for week,c in [(1,{'widthUs':5}),(2,{'frequencyKHz':float('nan')}),(3,{'teMs':0}),(4,{'sourceV':-1})]:
            with self.assertRaises(ValueError):
                w.experiment({'week':week,'controls':c})


    def test_mat_export_contains_frequencies_and_full_complex_fft(self):
        import cmath
        import math
        import struct
        from base64 import b64decode
        result=w.hard_pulse({'widthUs':150})
        file=b64decode(result['matBase64'])
        cursor=0
        arrays={}
        while cursor<len(file):
            kind,n,m,imag,nlen=struct.unpack_from('<5i',file,cursor)
            self.assertEqual((kind,n,m),(0,1000,1))
            cursor+=20
            name=file[cursor:cursor+nlen-1].decode()
            cursor+=nlen
            col=struct.unpack_from('<1000d',file,cursor)
            cursor+=8*n
            if imag:
                col=[complex(a,b) for a,b in zip(col,struct.unpack_from('<1000d',file,cursor))]
                cursor+=8*n
            arrays[name]=col
        self.assertEqual(arrays['frequency_hz'][500],0)
        self.assertAlmostEqual(abs(arrays['Transforms'][500]),150.)
        manual=sum(cmath.exp(-1j*math.tau*7000*t*1e-6) for t in range(-75,75))
        self.assertLess(abs(arrays['Transforms'][507]-manual),1e-9)
        self.assertEqual(w.hard_pulse({'widthUs':150})['plots'][1]['xDomain'],
                         w.hard_pulse({'widthUs':600})['plots'][1]['xDomain'])

    def test_edited_single_burst_and_delayed_repetitions(self):
        single=w.loopback({'widthUs':500,'predelayMs':1.5,'burstCount':1,'frequencyKHz':5})
        self.assertEqual(single['burstsMs'],[(1.5,2.)])
        self.assertEqual(single['aliasHz'],5000)
        self.assertTrue(all(y==0 for x,y in single['plots'][1]['traces'][0]['points'] if x>=2))
        seq=w.loopback({'widthUs':200,'predelayMs':1.,'burstCount':3,'trigger':'1 ms before second'})
        self.assertAlmostEqual(seq['burstsMs'][2][0],3.4)
        self.assertAlmostEqual(seq['startMs'],1.2)
        with self.assertRaisesRegex(ValueError,'second-pulse'):
            w.loopback({'burstCount':1,'trigger':'1 ms before second'})

    def test_w1_w2_and_logic_captures_follow_dio4(self):
        def captured(**changes):
            return w.pulse_timing(changes)['plots'][2]['traces'][0]['points']
        self.assertTrue(all(y==0 for _,y in captured()))
        rf=captured(trigger='First RF pulse',rateKSps=500,acqMs=2)
        self.assertEqual(len(rf),1000)
        self.assertEqual(rf[0],[4.,0.])
        self.assertGreater(max(abs(y) for _,y in rf),1.4)
        self.assertTrue(all(y==0 for t,y in rf if t>=5.))
        tri=captured(scopeSource='W2',trigger='First RF pulse',acqMs=2)
        self.assertAlmostEqual(dict(tri)[5.5],2.)
        self.assertEqual(set(y for _,y in captured(scopeSource='DIO3',trigger='First RF pulse')),{0.,3.3})
