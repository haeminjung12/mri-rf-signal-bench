"""Checks on the experiment delivered to the shared timeline and vector map."""
from array import array
from base64 import b64decode
import math
import unittest

import stage1 as sim
import viewer


class ViewerTests(unittest.TestCase):
    def test_adc_offset_moves_only_samples_and_no_late_echo_recurrence(self):
        p=dict(self.payload(),repetitions=1)
        first=viewer.experiment(p)
        shifted=viewer.experiment(dict(p,params=dict(p['params'],adcOffset=1.5)))
        self.assertAlmostEqual(shifted['adcStarts'][0]-first['adcStarts'][0],1.5)
        self.assertEqual(shifted['count'],first['count'])
        def observed(d,t):
            r=next(row for row in reversed(d['frames']) if abs(row[0]-t)<1e-8)
            return complex(*r[1:3])
        self.assertEqual(observed(first,11.),observed(shifted,11.))
        self.assertLess(abs(observed(first,76.)),1e-7)

    def payload(self, gx=0):
        return dict(params=dict(turns=10, length=12, diam=15.875, te=10, tr=24,
                                t2=50, lo=3200, gain=60, gx=gx),
                    columns=[int(i in (16, 31)) for i in range(48)], referenceArea=2)

    def test_adc_clock_tail_and_refocuser_limits(self):
        data = viewer.experiment(self.payload())
        frames = data['frames']
        _, times, volts = sim.run_pipeline(sim.spin_echo_sequence(repetitions=2, tr_s=.024),
                                            sim.Model(spin_t2_s=.05))
        values = array('f')
        values.frombytes(b64decode(data['adc']))
        self.assertEqual(len(values), len(times))
        self.assertLess(max(abs(a-b) for a,b in zip(values,volts)), 1e-9)
        self.assertAlmostEqual(data['adcStarts'][0], 6.904)
        self.assertAlmostEqual(data['adcStarts'][0] + data['count']*1000/data['rate'], 15.096)
        edge = [f for f in frames if abs(f[0]-6)<1e-9]
        self.assertAlmostEqual(edge[0][2], -.00077, places=5)
        self.assertAlmostEqual(edge[-1][2], .00077, places=5)
        tail = [f for f in frames if 16<=f[0]<=16.5]
        self.assertGreater(len(tail), 5)
        self.assertTrue(all(abs(f[2])<.01*.81873 for f in tail))

    def test_map_phase_contributes_to_receive_signal(self):
        data = viewer.experiment(self.payload(gx=.75))
        i = min(range(len(data['frames'])), key=lambda i:abs(data['frames'][i][0]-11))
        local = array('f')
        local.frombytes(b64decode(data['local']))
        vectors = [complex(*local[2*(i*48+col):2*(i*48+col)+2]) for col in (16,31)]
        net = complex(*data['frames'][i][1:3])
        self.assertAlmostEqual(sum(vectors)/2, net, places=7)
        slope = math.tau * sim.GAMMA_HZ_PER_T * .75e-3 * .001
        for col,v in zip((16,31),vectors):
            x = ((col+.5)/48-.5)*.020
            self.assertAlmostEqual(math.atan2(v.imag,v.real), math.pi/2+slope*x, places=6)

    def test_packet_refocusing_arc_and_longitudinal_recovery(self):
        data = viewer.experiment(self.payload())
        first, half, final = (data['flipPath'][i] for i in (0, 36, 72))
        self.assertAlmostEqual(half[2], first[1])
        self.assertAlmostEqual(half[1], -first[2])
        packets = array('f')
        packets.frombytes(b64decode(data['resonant']))
        edges = [i for i, frame in enumerate(data['frames']) if abs(frame[0]-6) < 1e-9]
        for i, vector in ((edges[0], first), (edges[-1], final)):
            start = 3*(i*48+16)
            for observed, expected in zip(vector, packets[start:start+3]):
                self.assertAlmostEqual(observed, expected, places=6)
        def mz_at(ms):
            return next(row[3] for row in reversed(data['frames']) if abs(row[0]-ms) < 1e-8)
        origin = data['recoveryStart']
        t1 = 1000
        self.assertAlmostEqual(data['recoveryEnd'], origin+5*t1)
        for n in (1, 3, 5):
            self.assertAlmostEqual(mz_at(origin+n*t1), 1+(mz_at(origin)-1)*math.exp(-n))

    def test_voxel_packets_track_spatial_phase_and_the_refocusing_rotation(self):
        payload = self.payload(gx=.75)
        data = viewer.experiment({**payload, 'packetColumn':16})
        def unpack(source, field):
            values = array('f')
            values.frombytes(b64decode(source[field]))
            return values
        local_xy, local_z = unpack(data,'local'), unpack(data,'localZ')
        pulse = unpack(data,'packetFlip')
        weights = [weight for hz,weight in data['packets']]
        stride = 3*len(weights)
        frames = data['frames']
        edges = [i for i,r in enumerate(frames) if abs(r[0]-6)<1e-9]
        echo = min(range(len(frames)), key=lambda i:abs(frames[i][0]-11))
        for col in (16,31):
            source = data if col==16 else viewer.experiment({**payload,'packetColumn':col}, packets_only=True)
            samples = unpack(source,'packetXYZ')
            self.assertEqual(len(samples), len(frames)*stride)
            for i in [edges[0],edges[-1],echo,len(frames)-1]:
                net = [sum(w*samples[stride*i+3*j+a] for j,w in enumerate(weights)) for a in range(3)]
                site = i*48+col
                expected = [local_xy[2*site],local_xy[2*site+1],local_z[site]]
                for actual,target in zip(net,expected):
                    self.assertAlmostEqual(actual,target,places=6)
            for step, i in [(0,edges[0]),(72,edges[-1])]:
                for k in range(stride):
                    self.assertAlmostEqual(pulse[stride*step+k],samples[stride*i+k],places=6)
            for j in range(len(weights)):
                xyz = pulse[j*3:j*3+3]
                mid = pulse[36*stride+j*3:36*stride+j*3+3]
                self.assertAlmostEqual(mid[2],xyz[1],places=6)
                self.assertAlmostEqual(mid[1],-xyz[2],places=6)

    def test_coil_design_drives_transmit_and_receive(self):
        import coil_design
        design=dict(turns=10,length=12,diam=15.875,awg=24,material='copper',loss='q',
                    q=60,target=3.3,mask1=21,mask2=2,trim1=41.9,trim2=35.6)
        p=dict(self.payload(),repetitions=1)
        ref=viewer.experiment(dict(p,coil=design))
        detuned=viewer.experiment(dict(p,coil=dict(design,mask1=0)))
        self.assertLess(detuned['flip'],ref['flip']/10)
        def frame(d,ms):return next(row for row in reversed(d['frames']) if abs(row[0]-ms)<1e-9)
        a,b=frame(ref,1),frame(detuned,1)
        self.assertEqual(a[6:8],b[6:8])
        self.assertNotEqual(a[8:10],b[8:10])
        self.assertLess(b[16],a[16]/10)
        self.assertLess(math.hypot(*frame(detuned,11)[14:16]),math.hypot(*frame(ref,11)[14:16])/100)
        for d in [ref,detuned]:
            adc=array('f');adc.frombytes(b64decode(d['adc']))
            mid=d['count']//2
            val=complex(*frame(d,11)[14:16])
            self.assertAlmostEqual(adc[mid],val.real,places=8)
        feed,ratio,_=coil_design.bench_transfer(design,sim.RF_HZ)
        self.assertAlmostEqual(abs(ratio),1.)
        self.assertAlmostEqual(abs(feed-1),10**(ref['coil']['s11']/20))
