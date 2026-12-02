"""Analytic reference checks for the standalone lesson."""
import math
import unittest
from array import array
from base64 import b64decode

import lesson
import stage1


class LessonTests(unittest.TestCase):
    def test_fixed_te_with_and_without_refocusing(self):
        data = lesson.experiment()
        i = data['times'].index(data['te'])
        t = data['te']/1000
        weights = stage1.gaussian_packets()
        decay = math.exp(-t/.020)
        dephasing = sum(w*math.cos(math.tau*f*t) for f,w in weights)/sum(w for _,w in weights)
        for name,expected in [('uniform',-decay),('dispersed',-decay*dephasing),('refocused',decay)]:
            drive, real, imag, mx, my, mz = data['scenes'][name]['frames'][i]
            self.assertAlmostEqual(my,expected)
            self.assertAlmostEqual(imag,10*expected)
            self.assertAlmostEqual(real,0)
            self.assertEqual(drive,0)
        self.assertAlmostEqual(data['scenes']['uniform']['frames'][data['times'].index(0)][4],-1)

    def test_refocused_packet_moments_match_voltage(self):
        data = lesson.experiment()
        scene = data['scenes']['refocused']
        packets = array('f')
        packets.frombytes(b64decode(scene['xyz']))
        weights = [w for _,w in stage1.gaussian_packets()]
        for ms in (-1,0,4.975,5,10):
            i = min(range(len(data['times'])), key=lambda j: abs(data['times'][j]-ms))
            self.assertAlmostEqual(data['times'][i],ms)
            for axis in range(3):
                mean = sum(w*packets[3*(i*len(weights)+j)+axis] for j,w in enumerate(weights))/sum(weights)
                self.assertAlmostEqual(mean,scene['frames'][i][axis+3],places=6)
