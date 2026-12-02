"""Lab 7 programmable gradients and the acquisition trajectory."""
import unittest

import imaging as im
from test_imaging import fixture


class ProgrammedGradientTests(unittest.TestCase):
    def test_full_lab7_prelab_program_and_rf_model(self):
        body=fixture();p=body['spatial'];p.update(excitation='volume',teMs=15,trMs=250,
            width=.2,refWidth=.2,drive=2.5,refDrive=2.5,readMs=6.4,rampMs=.5,resolutionMm=.333)
        result=im.experiment(body)
        rf=[e for e in result['events'] if e[0]=='RF']
        self.assertEqual(rf[:2],[['RF',.9,1.1,2.5],['RF',8.4,8.6,2.5]])
        self.assertAlmostEqual(rf[2][1]-rf[0][1],250.)
        self.assertEqual(len(result['receiverAcquisition']['rawUv']),6400)
        self.assertEqual(result['receiverAcquisition']['sampleRateHz'],1e6)
        self.assertAlmostEqual(result['readG'],11.02048569)
        pulses,fields,_=im.signal_path(p,dict(body['base'],te=15),body['coil'])
        angles=[360*im.GYRO*abs(fields[rf.center_s])*rf.width_s for rf in pulses]
        self.assertAlmostEqual(angles[0],90.2137,places=3)  # 6 dB attenuation
        self.assertAlmostEqual(angles[1],180.,places=4)
        self.assertEqual([rf.width_s for rf in pulses],[.0002,.0002])
        # A wider refocuser encroaches on the available prephaser interval.
        p.update(readMs=4.,teMs=6.)
        im.experiment(body)
        del p['refWidth']  # archived experiments use the original 500 µs refocuser
        self.assertEqual(im.signal_path(p,body['base'],body['coil'])[0][1].width_s,.0005)
        with self.assertRaisesRegex(ValueError,'Increase TE'):im.experiment(body)

    def test_manual_resolution_example_and_flat_adc(self):
        # Lab 7 prelab 1 uses 333 µm, 6.4 ms, TE 15 ms, and 500 µs ramps.
        # The fractional requested band-bin count must leave this ADC gate intact.
        p=dict(fixture()['spatial'],receiverBw=16,readMs=6.4,resolutionMm=.333,rampMs=.5)
        zero=(0,0,0)
        events,start,acq,g,_=im.sequence(p,zero,zero,(0,0,1),15)
        gamma=42.577  # Hz/mm per mT/m
        self.assertAlmostEqual(g,(1/.0064)/(.333*gamma))
        self.assertEqual(acq,6.4)
        self.assertAlmostEqual(g/10,1.102,places=2)  # G/cm
        ramps=[e for e in events if len(e)==5]
        self.assertEqual(len(ramps),4)
        self.assertTrue(all(abs(e[2]-e[1]-.5)<1e-12 for e in ramps))
        ref,te=8.5,16.
        levels,k=im.gradient_frame(events,start-.25,ref)
        self.assertAlmostEqual(levels[2],g/2)
        # Independent read ramp integral to its midpoint is triangle G·r/8.
        pre=g*(te-start+.25)
        self.assertAlmostEqual(k[2],gamma*(-pre+g*.5/8))
        for t in (start,start+.1,te,start+acq-.0001):
            levels,k=im.gradient_frame(events,t,ref)
            self.assertAlmostEqual(levels[2],g)
            self.assertAlmostEqual(k[2],gamma*g*(t-te),places=8)
        p['readMs']=12.8
        double=im.sequence(p,zero,zero,(0,0,1),30)
        self.assertAlmostEqual(double[3],g/2)
        p['resolutionMm']/=2
        self.assertAlmostEqual(im.sequence(p,zero,zero,(0,0,1),30)[3],g)
        with self.assertRaisesRegex(ValueError,'Increase TE'):
            im.sequence(p,zero,zero,(0,0,1),6)

    def test_phase_encode_at_adc_and_on_programmed_ramps(self):
        req=fixture('phaseEncoding',index=-3)
        req['spatial'].update(excitation='volume',readMs=8,rampMs=.5,resolutionMm=.625)
        req['base'].update(te=16,tr=36)
        result=im.experiment(req)
        echoed=result['spin']['frames'][result['spin']['times'].index(17.)]
        self.assertAlmostEqual(echoed[4],-3/.020)
        self.assertAlmostEqual(echoed[6],0.)
        self.assertAlmostEqual(result['readPixel'],.625)
        self.assertTrue(any(0<frame[3]<result['readG']-.01 for frame in result['spin']['frames']))
        frames={frame[0]:frame for frame in result['spin']['frames']}
        for t,target in zip(result['spin']['adcTimes'],result['k']):
            self.assertAlmostEqual(frames[t][3],result['readG'])
            self.assertAlmostEqual(frames[t][6],target)
