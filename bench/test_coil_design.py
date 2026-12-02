"""Independent Lab 5 fixtures for the coil design instrument."""
import math
import unittest

import coil_design as coil


class CoilDesignTests(unittest.TestCase):
    def setUp(self):
        self.preset = dict(turns=10, length=12, diam=15.875, awg=24, material='copper',
                           loss='q', q=60, target=3.3, mask1=21, trim1=41.9, mask2=2, trim2=35.6)

    def test_lecture_five_turn_example(self):
        frequency = 9.405e6
        inductance = coil.solenoid_inductance(5, 50, 40)
        reactance = math.tau*frequency*inductance
        self.assertAlmostEqual(inductance*1e6, .79, delta=.005)
        z = complex(reactance/50, reactance)
        c1,c2 = coil.solve(z,frequency)
        self.assertAlmostEqual(c1,313.54,delta=.02)
        self.assertAlmostEqual(c2,50.08,delta=.02)
        load,db = coil.network(frequency,inductance,z.real,c1,c2)
        self.assertAlmostEqual(abs(load-50),0,places=10)
        self.assertLess(db,-100)

    def test_bank_limits_and_class_match(self):
        self.assertIsNone(coil.bank_setting(3000))
        result = coil.experiment(self.preset)
        self.assertLess(result['s11'],-14)
        self.assertLess(abs(result['real']-50),.05)
        self.assertAlmostEqual(result['measuredQ'],60,delta=1)
        changed = dict(self.preset,turns=14)
        detuned = coil.experiment(changed)
        self.assertGreater(detuned['s11'],-1)
        for i,setting in enumerate(detuned['settings'],1):
            changed[f'mask{i}'] = setting['mask']
            changed[f'trim{i}'] = setting['trim']
        self.assertLess(coil.experiment(changed)['s11'],-14)

    def test_wire_loss_and_fit(self):
        copper = coil.experiment(dict(self.preset,loss='wire'))
        aluminum = coil.experiment(dict(self.preset,loss='wire',material='aluminum'))
        self.assertGreater(aluminum['R'],copper['R'])
        self.assertGreater(copper['R'],copper['dc'])
        self.assertFalse(copper['turnsOverlap'])
        tight = dict(self.preset, turns=7, length=5.5, diam=5, awg=17, loss='wire')
        result = coil.experiment(tight)
        self.assertTrue(result['turnsOverlap'])
        self.assertAlmostEqual(result['minimumLength'],8.05,delta=.01)
        self.assertTrue(all(math.isfinite(db) for _,db in result['sweep']))
        self.assertFalse(coil.experiment(dict(tight,length=8.1))['turnsOverlap'])
