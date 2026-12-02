"""Through-slice spin phase and the voltage it induces in the receive chain."""
import cmath
import math
import unittest

import imaging
from test_imaging import fixture


class SliceDepthTests(unittest.TestCase):
    def test_extra_x_lobe_changes_spin_raw_if_and_stored_cartesian_line(self):
        request = fixture('phaseEncoding', 'acquire')
        request['mask'] = '1' * 48**2
        request['spatial'].update(excitation='slice', gx=8, gy=0, gz=0, bandwidth=4000, readG=12)
        off = imaging.experiment(request)
        request['base']['gx'] = 1
        on = imaging.experiment(request)
        # 4000 Hz / (gamma * 8 mT/m) gives the slab thickness. The
        # 1 mT/m × 1 ms lobe winds exactly half a cycle across that slab.
        # The uniform depth integral exp(i*phi) is sinc(pi/2) = 2/pi.
        expected = 2 / math.pi
        for shot, kx in [(off, 0), (on, 42.577)]:
            frame = shot['spin']['frames'][shot['spin']['times'].index(11)]
            self.assertAlmostEqual(frame[4], kx)
        off_spin, on_spin = (d['spin']['frames'][d['spin']['times'].index(11)] for d in (off, on))
        self.assertLess(abs(complex(*on_spin[7:9]) - expected * complex(*off_spin[7:9])), 1e-12)
        for a, b in zip(off['receiverAcquisition']['rawUv'], on['receiverAcquisition']['rawUv']):
            self.assertAlmostEqual(b, expected * a, delta=1e-8)
        for a, b in zip(off['records'][0][1], on['records'][0][1]):
            self.assertLess(abs(complex(*b) - expected * complex(*a)), 1e-8)

    def test_offset_oblique_water_column_matches_point_spin_integration(self):
        # Independent dense point sum through a voxel whose water occupies
        # two disconnected depth intervals in the shifted, oblique RF slab.
        h = math.sqrt(.5)
        normal, u, v = (h, 0., h), (h, 0., -h), (0., -1., 0.)
        offset, thickness = 2.1, 7.7
        mask = ''.join('1' if 20 <= x < 25 or 28 <= x < 35 else '0'
                       for z in range(48) for x in range(48))
        section, _, profiles = imaging.sample_columns(mask, normal, u, v, offset, thickness)
        idx = 16 * imaging.N + 16
        center = imaging.CENTERS[16]
        q = 143.75
        population = total = 0
        steps = 8192
        for sub_u in (-1, 0, 1):
            for sub_v in (-1, 0, 1):
                du = center + sub_u * imaging.DX / 3
                dv = center + sub_v * imaging.DX / 3
                for k in range(steps):
                    depth = offset + ((k + .5) / steps - .5) * thickness
                    x, y, z = (h * (du + depth), -dv, h * (depth - du))
                    ix, iz = math.floor((x+10)*48/20), math.floor((10-z)*48/20)
                    if abs(y) < 5 and 0 <= ix < 48 and 0 <= iz < 48 and mask[48*iz+ix] == '1':
                        population += 1
                        total += cmath.rect(1., math.tau * q * depth / 1000)
        expected_section = thickness * population / (10 * steps * 9)
        self.assertAlmostEqual(section[idx], expected_section, delta=.0001)
        actual = cmath.rect(1., math.tau*q*offset/1000) * imaging.depth_coherence(profiles[idx], q)
        self.assertLess(abs(actual - total/population), .0002)

    def test_partial_refocuser_and_mz_match_bloch_packets_at_different_depths(self):
        import stage1

        request = fixture('phaseEncoding')
        # The mask occupies x in [0, 5] mm, asymmetrically within the selected slab.
        request['mask'] = ''.join('1' if 24 <= x < 36 else '0' for z in range(48) for x in range(48))
        request['spatial'].update(excitation='slice', gx=8, gy=0, gz=0, bandwidth=4000, readG=12)
        request['base']['rfDrive'] = .65
        spin = imaging.experiment(request)['spin']
        pulses, fields, _ = imaging.signal_path(dict(request['spatial'], refDrive=.65), request['base'], request['coil'])
        # Integrate the applied +8 selection gradient from the excitation center,
        # its rewinder, and the symmetric selection gradient at refocusing. These
        # are laboratory-frame accumulated areas, before Bloch rotates each spin.
        times = [0., .00025, .005, .00525]
        area = dict(zip(times, (0., 2., 2., 4.)))
        packets = [(f, math.exp(-.5 * (f/120)**2)) for f in range(-720, 721, 8)]
        n_depth = 128
        xy, mz = [0j]*4, [0.]*4
        for i in range(n_depth):
            x = (i+.5)/n_depth * .005
            def phase(t):
                return math.tau * 42.577 * area[t] * x
            states = stage1.spin_states(times, pulses, [fields.get(t, 0j) for t in times],
                                        packets, .05, 1., (), phase)
            for j, state in enumerate(states):
                xy[j] += state['mxy'] / n_depth
                mz[j] += state['mz'] / n_depth
        for j, t in enumerate(times):
            row = spin['frames'][spin['times'].index(1 + t*1000)]
            self.assertLess(abs(complex(*row[7:9]) / sum(spin['weights']) - xy[j]), 3e-5)
            self.assertAlmostEqual(row[9], mz[j], delta=3e-5)
