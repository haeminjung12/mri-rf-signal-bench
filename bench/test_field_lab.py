"""Lab 5 resonance and Lab 6 shim tests, including ordinary scope/imaging callers."""
from cmath import rect
from math import hypot, pi, sqrt, tau
import unittest

import field_lab as lab
import imaging
import stage1
import viewer
from test_imaging import fixture


class FieldLabTests(unittest.TestCase):
    def test_rectangular_rotation_and_free_precession(self):
        b1=1/(4*stage1.GAMMA_HZ_PER_T*.0005)
        transverse,z=lab.rotation(0j,1.,b1,.0005,0)
        self.assertAlmostEqual(abs(transverse+1j),0.)
        self.assertAlmostEqual(z,0.)
        # Detuning and B1 have equal magnitude. A half-turn about the tilted
        # effective field takes +Z to +X, not to −Z as the resonant pulse would.
        nutation=b1*stage1.GAMMA_HZ_PER_T
        xy,z=lab.rotation(0j,1.,b1,.5/(sqrt(2)*nutation),nutation)
        self.assertAlmostEqual(abs(xy-1),0.)
        self.assertAlmostEqual(z,0.)
        initial=complex(.3,-.7)
        final,_=lab.center_rotation(initial,.2,0j,.0005,878.)
        self.assertAlmostEqual(abs(final-initial),0.)

    def test_resonance_search_independent_w1_b0_and_lo(self):
        req=fixture()
        req.update(field={},sweep=dict(centerHz=stage1.RF_HZ,spanHz=6000,count=41))
        base=lab.experiment(req)
        self.assertAlmostEqual(max(base['sweep'],key=lambda row:row[1])[0],3_300_000.,delta=150)
        detuned=lab.experiment(dict(req,field=dict(rfHz=3_304_000),sweep=None))
        self.assertEqual(detuned['ifHz'],base['ifHz'])
        self.assertLess(detuned['echoUv'],.01*base['echoUv'])
        shifted=lab.experiment(dict(req,field=dict(b0mT=1000*3_306_000/lab.GAMMA,rfHz=3_306_000),
                                     sweep=dict(centerHz=3_306_000,spanHz=6000,count=41)))
        self.assertAlmostEqual(max(shifted['sweep'],key=lambda row:row[1])[0],3_306_000.,delta=150)
        self.assertAlmostEqual(shifted['ifHz']-base['ifHz'],6000.)
        self.assertGreater(shifted['echoUv'],.95*base['echoUv'])
        lo=lab.experiment(dict(req,field=dict(loHz=3_210_000),sweep=None))
        self.assertEqual(lo['echoIqUv'],base['echoIqUv'])
        self.assertEqual(lo['spectrumUv'],base['spectrumUv'])
        self.assertEqual(lo['ifHz'],90000)
        self.assertEqual(lo['spectrumHz'][0]-base['spectrumHz'][0],-10000)

    def test_shim_distribution_linewidth_and_calibration(self):
        r=fixture()
        before=lab.experiment(r)
        shims={'shimXv':-.04,'shimZv':.03}
        after=lab.experiment(dict(r,field=shims))
        self.assertEqual(after['binHz'],1000/after['windowMs'])
        self.assertLess(after['linewidthHz'],.2*before['linewidthHz'])
        self.assertAlmostEqual(after['linewidthPpm'],1e6*after['linewidthHz']/after['larmorHz'])
        self.assertAlmostEqual(after['echoUv'],abs(complex(*after['echoIqUv'][after['timesMs'].index(80.)])))
        self.assertAlmostEqual(after['shimCurrentA'][0],-.04*11/4)
        self.assertTrue(all((bit=='0')==(hz is None) for bit,hz in zip(r['mask'],after['fieldOffsetsHz'])))
        calibration={'model':'measured','x':[.1,-1.375],'z':[.1,1.375]}
        reversed_x=lab.experiment(dict(r,field=dict(shims,shimXv=.04,gradientDrive=calibration)))
        self.assertEqual(reversed_x['fieldOffsetsHz'],after['fieldOffsetsHz'])
        with self.assertRaisesRegex(ValueError,'shim'):
            lab.experiment(dict(r,field={'shimXv':.101}))
        for changed in (dict(mask='0'*2304),dict(base=dict(r['base'],rfDrive=0.))):
            empty=lab.experiment(dict(r,**changed))
            self.assertEqual(empty['echoUv'],0.)
            self.assertIsNone(empty['linewidthHz'])

    def test_same_resonant_water_drives_scope_imaging_and_diagnostic_receiver(self):
        req=fixture('projection')
        req['mask']=''.join('1' if i==23*48+24 else '0' for i in range(2304))
        req['field']={'rfHz':3_300_700.,'loHz':3_200_025.,'shimXv':-.04,'shimZv':.03,'echoTimeMs':10}
        req['spatial'].update(excitation='volume',readG=0)
        scope=viewer.experiment(dict(req,params=req['base'],referenceArea=req['base']['referenceArea'],
                                     columns=[req['mask'][i::48].count('1') for i in range(48)],repetitions=1))
        acquisition=imaging.experiment(req)
        diagnostic=lab.experiment(req)
        self.assertEqual(scope['txHz'],3_300_700.)
        self.assertEqual(scope['rf'],3_300_000.)
        frame=next(f for f in scope['frames'] if f[0]==11.)
        voltage=complex(*frame[14:16])*1e6
        self.assertAlmostEqual(abs(voltage),diagnostic['echoUv'],places=8)
        rx=acquisition['receiverAcquisition']
        self.assertEqual(rx['ifHz'],scope['rf']-scope['lo'])
        k=round((11-rx['startMs'])*rx['sampleRateHz']/1000)
        self.assertAlmostEqual(rx['rawUv'][k],(voltage*rect(1,tau*rx['ifHz']*.010)).real,places=8)
        spin=acquisition['spin']
        at_echo=spin['frames'][spin['times'].index(11.)]
        self.assertAlmostEqual(abs(complex(*at_echo[7:9])*complex(*spin['receiver'])-voltage),0.,places=8)

    def test_lower_sideband_real_adc_and_shim_spectrum_use_physical_frequency(self):
        req=fixture('projection')
        req['field']={'b0mT':1000*3_225_000/lab.GAMMA,'rfHz':3_225_000,'loHz':3_300_000}
        req['spatial'].update(excitation='volume',readG=0)
        rx=imaging.experiment(req)['receiverAcquisition']
        self.assertAlmostEqual(rx['ifHz'],-75000.)
        for actual,expected in zip(rx['passbandHz'],[67000.,83000.]):
            self.assertAlmostEqual(actual,expected)
        low=lab.experiment(req)
        high=lab.experiment(dict(req,field=dict(req['field'],loHz=3_150_000)))
        self.assertEqual(low['spectrumUv'],high['spectrumUv'][::-1])
        self.assertAlmostEqual(low['linewidthHz'],high['linewidthHz'])
        peak=low['spectrumHz'][low['spectrumUv'].index(max(low['spectrumUv']))]
        self.assertLess(abs(peak-75000),100)

    def test_selective_field_cloud_keeps_unexcited_water_and_point_phase(self):
        from array import array
        from base64 import b64decode
        import sys
        req=fixture('phaseEncoding','acquire',3)
        req['field']={'shimXv':-.01,'rfHz':3_300_120.}
        req['spatial'].update(excitation='slice',gx=0,gy=8,gz=0,bandwidth=600,offsetHz=0)
        data=imaging.experiment(req)
        spin=data['spin']
        cloud=data['cloud']
        point=spin['fieldSliceMap']
        values=array('f');values.frombytes(b64decode(point['vectors']))
        if sys.byteorder!='little':values.byteswap()
        self.assertEqual(len(values),len(spin['times'])*len(cloud)*3)
        inside=[abs(pos[1]-data['offset'])<=data['thickness']/2 for pos in cloud]
        self.assertTrue(any(inside) and not all(inside))
        settings=lab.Field.from_controls(req['field'],req['base'])
        pulses,fields,_=imaging.signal_path(req['spatial'],req['base'],req['coil'],settings)
        test_site=inside.index(True)
        pos=cloud[test_site]
        hz=settings.offset_hz(pos[0],pos[2])
        self.assertAlmostEqual(point['staticFieldUt'][test_site],hz*1e6/lab.GAMMA)
        packet=lab.PacketEcho(pulses,[fields[p.center_s] for p in pulses],settings.center+hz,
                              settings,1.,.05,1.,lab.GAMMA*1e-6*8*pos[1])
        before=-imaging.gradient_frame(data['events'],6.,6.)[1][1]
        pre_phase=rect(1,tau*before*pos[1]/1000)
        for frame,row in enumerate(spin['frames']):
            for i,excited in enumerate(inside):
                if not excited:
                    addr=3*(frame*len(cloud)+i)
                    self.assertEqual(tuple(values[addr:addr+3]),(0.,0.,1.))
            if row[0]<6:continue
            d,e,f,z,zm=packet.components((row[0]-1)/1000)
            phase=rect(1,tau*sum(a*b for a,b in zip(row[4:7],pos))/1000)
            expected=(e+d*pre_phase**2+f*pre_phase)*phase
            addr=3*(frame*len(cloud)+test_site)
            self.assertLess(abs(complex(*values[addr:addr+2])-expected),1e-6)
            self.assertAlmostEqual(values[addr+2],z+(zm*pre_phase).imag,places=6)
