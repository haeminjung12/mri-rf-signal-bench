import unittest
from copy import deepcopy

import gradient_drive as gd
import imaging as im
from test_imaging import fixture


class GradientDriveTests(unittest.TestCase):
    def test_lab7_nominal_and_separate_voltage_example(self):
        nominal=gd.GradientDrive()
        result=gd.from_voltage(-.4)
        for key,expected in [('ampV',-4.4),('currentA',-1.1),('gradientMtm',-5.5)]:
            self.assertAlmostEqual(result[key],expected)
        example=gd.GradientDrive({'model':'example'})
        self.assertEqual(example.slopes['z'],2.5)
        self.assertEqual(nominal.slopes['z'],13.75)
        with self.assertRaisesRegex(ValueError,'±5 V'):gd.from_voltage(8.)
        # Two simultaneous legal component commands combine to exceed a channel limit.
        with self.assertRaisesRegex(ValueError,'Gx needs 6'):
            nominal.program([['Gx',0,.5,0,41.25],['Gx',.25,.5,41.25]])

    def test_fixed_voltages_determine_signed_axis_spin_and_fov(self):
        req=fixture(action='acquire');p=req['spatial']
        p.update(excitation='volume',rampMs=.5,resolutionMm=.625)
        cfg={'model':'measured','x':[1.,-10.],'z':[.5,10.],'fixedReadV':[0.,.5]}
        p['gradientDrive']=cfg
        z=im.experiment(req)
        self.assertEqual(z['index'],0.)
        self.assertAlmostEqual(z['readG'],10.)
        self.assertEqual(z['gradientDrive']['readout']['z']['ad2V'],.5)
        z_spectrum=z['receiverAcquisition']['rawUv']
        cfg['z']=[.5,5.]
        weak=im.experiment(req)
        self.assertAlmostEqual(weak['readFov'],2*z['readFov'])
        self.assertAlmostEqual(weak['k'][0]*2,z['k'][0])
        self.assertNotEqual(weak['receiverAcquisition']['rawUv'],z_spectrum)
        cfg['fixedReadV']=[-.5,0.]
        x=im.experiment(req)
        self.assertEqual(x['index'],90.)
        self.assertAlmostEqual(x['readG'],5.)
        self.assertAlmostEqual(x['gradientDrive']['readout']['x']['ad2V'],-.5)
        t=x['spin']['times'].index(x['start'])
        self.assertAlmostEqual(x['spin']['frames'][t][1],5.)
        self.assertAlmostEqual(x['spin']['frames'][t][4],x['k'][0])
        cfg['fixedReadV']=[.5,0.]
        reverse=im.experiment(req)
        self.assertEqual(reverse['index'],270.)
        self.assertAlmostEqual(reverse['spin']['frames'][t][1],-5.)
        # Replay the saved settings, samples and history through the normal handler.
        saved=deepcopy(req)
        saved.update(action='inspect',records=reverse['records'],readStrengths=reverse['readStrengths'],
                     acquisitionHistory=reverse['acquisitionHistory'])
        reopened=im.experiment(saved)
        self.assertEqual(reopened['gradientDrive'],reverse['gradientDrive'])
        self.assertEqual(reopened['recon'],reverse['recon'])

    def test_voltage_required_for_requested_field_follows_calibration(self):
        req=fixture();req['spatial'].update(excitation='volume',readG=10,rampMs=.5)
        initial=im.experiment(req)
        req['spatial']['gradientDrive']={'model':'measured','x':[1.,13.75],'z':[1.,-5.]}
        result=im.experiment(req)
        self.assertEqual(result['gradientDrive']['readout']['z']['ad2V'],-2.)
        self.assertEqual(result['k'],initial['k'])
        self.assertEqual(result['echo'],initial['echo'])

    def test_dc_shim_consumes_ad2_headroom_without_changing_encoding_moment(self):
        req=fixture();cal={'model':'measured','x':[1.,5.],'z':[1.,5.]}
        req['spatial'].update(excitation='volume',readG=24.9,rampMs=.5,gradientDrive=cal)
        no_shim=im.experiment(req)
        req['field']={'shimZv':.04,'gradientDrive':cal}
        with self.assertRaisesRegex(ValueError,'Gz needs 5.02 V'):
            im.experiment(req)
        req['field']['shimZv']=-.04
        corrected=im.experiment(req)
        self.assertAlmostEqual(corrected['gradientDrive']['readout']['z']['ad2V'],4.94)
        self.assertAlmostEqual(corrected['gradientDrive']['peakAd2V']['z'],4.94)
        self.assertEqual(corrected['events'],no_shim['events'])
        self.assertEqual(corrected['k'],no_shim['k'])
