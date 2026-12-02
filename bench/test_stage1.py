"""Independent checks on the runnable Stage 1 chain."""
import math
import unittest
from dataclasses import replace

import stage1 as bench


class SignalChainTests(unittest.TestCase):
    def test_pulse_ratio_reference_coil_and_switch(self):
        seq = bench.spin_echo_sequence()
        rows, times, samples = bench.run_pipeline(seq, probe_times_s=[0.010])
        self.assertEqual(len(samples), 8192)
        self.assertAlmostEqual(times[0], 0.005904)
        self.assertAlmostEqual(times[-1], 0.014095)
        self.assertAlmostEqual(times[4096], 0.010)
        for t, expected in [(0, 0.501187234), (0.005, 1)]:
            self.assertEqual(rows[t]['w1_v'], 1)
            self.assertAlmostEqual(abs(rows[t]['t1_v']), expected)
            self.assertEqual(rows[t]['t2_v'], rows[t]['t1_v'])
            self.assertAlmostEqual(abs(rows[t]['b1_t']) * 1e6, 23.486859 * expected, places=5)
            self.assertEqual(rows[t]['t3_v'], 0)
        row = rows[0.010]
        # With the actual 6 dB pad, the first tip is slightly greater than 90°.
        expected_echo = math.sin(math.pi * 10**(-0.3)) * math.exp(-0.010 / 0.080)
        self.assertAlmostEqual(abs(row['mxy']), expected_echo)
        self.assertAlmostEqual(abs(row['t2_v']), expected_echo * 1e-5)
        self.assertAlmostEqual(abs(row['t3_v']), expected_echo * .01)
        self.assertAlmostEqual(abs(row['t4_v']), expected_echo * .01 * 10**(-1/20))

    def test_refocusing_requires_rf_and_moves_with_pulse(self):
        # Four known offsets cancel in free precession at 5 and 10 ms.
        packets = [(-75, 1), (-25, 1), (25, 1), (75, 1)]
        excitation = bench.Pulse(0, drive_v=.5)
        model = bench.Model(spin_t2_s=math.inf)
        for tau in (.005, .006):
            seq = bench.Sequence((excitation, bench.Pulse(tau)), 2*tau, adc_count=32)
            rows, _, _ = bench.run_pipeline(seq, model, packets=packets, probe_times_s=[.005, 2*tau])
            self.assertAlmostEqual(abs(rows[.005]['mxy']), 0)
            self.assertAlmostEqual(rows[2*tau]['mxy'], 1j)
        seq = bench.Sequence((excitation,), .010, adc_count=32)
        rows, _, _ = bench.run_pipeline(seq, model, packets=packets, probe_times_s=[.010])
        self.assertAlmostEqual(abs(rows[.010]['mxy']), 0)
        self.assertEqual(rows[.010]['intrinsic_t2'], 1)

    def test_real_mixer_and_sampled_if_frequency(self):
        rf, lo = bench.Tone(1.5+0.5j, 3.3e6), bench.Tone(1j, 3.2e6)
        terms = bench.real_mixer(rf, lo)
        self.assertEqual([tone.hz for tone in terms], [100_000, 6_500_000])
        for t in (0, 1.32e-6, 14.6e-6):
            self.assertAlmostEqual(sum(x.voltage(t) for x in terms), rf.voltage(t)*lo.voltage(t))
        seq = replace(bench.spin_echo_sequence(), adc_count=2000)
        for lo_hz, expected_hz in [(3.20e6, 100000), (3.21e6, 90000)]:
            # A single resonant packet and infinite T2 give a constant envelope.
            model = bench.Model(lo_hz=lo_hz, spin_t2_s=math.inf)
            rows, times, volts = bench.run_pipeline(seq, model, packets=[(0, 1)])
            crossings = [i for i in range(len(volts)-1) if volts[i] < 0 <= volts[i+1]]
            observed_hz = (len(crossings)-1)/(times[crossings[-1]]-times[crossings[0]])
            self.assertAlmostEqual(observed_hz, expected_hz, delta=100)
            for t, voltage in zip(times[:20], volts[:20]):
                self.assertAlmostEqual(voltage, -.01 * 10**(-1/20) * math.sin(math.pi*10**(-.3))
                                       * math.sin(2*math.pi*expected_hz*t))
                self.assertAlmostEqual(abs(rows[t]['t4_v']), .00891245, places=6)

    def test_inversion_recovery_and_cursor_vectors(self):
        # An isolated 180° pulse sends equilibrium to -z. The zero crossing is T1 ln 2.
        t1 = .75
        seq = bench.Sequence((bench.Pulse(0),), .010, adc_count=16)
        cursors = [-.001, 0, t1*math.log(2), t1, 5*t1]
        packets = [(-50, 1), (100, 2)]
        rows, _, _ = bench.run_pipeline(seq, bench.Model(spin_t1_s=t1),
                                        packets=packets, probe_times_s=cursors)
        for t in cursors:
            expected = 1 if t < 0 else 1 - 2*math.exp(-t/t1)
            self.assertAlmostEqual(rows[t]['mz'], expected)
            vectors = rows[t]['packet_vectors']
            self.assertAlmostEqual(sum(v.weight*v.mz for v in vectors), expected)
            self.assertAlmostEqual(sum(v.weight*complex(v.mx, v.my) for v in vectors), rows[t]['mxy'])
        frozen, _, _ = bench.run_pipeline(seq, bench.Model(spin_t1_s=math.inf), probe_times_s=[t1])
        self.assertAlmostEqual(frozen[t1]['mz'], -1)

    def test_repeated_echo_carries_recovery_through_refocuser(self):
        # On resonance, the exact second 90° rotation transfers incoming Mz to -My.
        # The first 180° inverts the longitudinal recovery already accrued by τ.
        tau_s, t1, t2 = .005, 1., .080
        for tr in (.250, 1., 3.):
            seq = bench.Sequence((bench.Pulse(0, drive_v=.5), bench.Pulse(tau_s)),
                                 2*tau_s, adc_count=32, repetitions=2, tr_s=tr)
            echo2 = tr + 2*tau_s
            model = bench.Model(spin_t1_s=t1, spin_t2_s=t2)
            rows, times, volts = bench.run_pipeline(seq, model, packets=[(0, 1)],
                                                    probe_times_s=[echo2, .017, tr - 1e-6])
            expected_mz = 1 - (2 - math.exp(-tau_s/t1))*math.exp(-(tr-tau_s)/t1)
            self.assertAlmostEqual(rows[tr]['mz_before_pulse'], expected_mz)
            self.assertAlmostEqual(abs(rows[echo2]['mxy']), expected_mz*math.exp(-2*tau_s/t2))
            self.assertEqual(len(times), 2*seq.adc_count)
            self.assertAlmostEqual(times[seq.adc_count] - times[0], tr)
            self.assertFalse(any(rows[t]['transmitting'] for t in times))
            self.assertGreater(max(map(abs, volts[seq.adc_count:])), 0)
            plain, _, _ = bench.run_pipeline(seq, model, packets=[(0, 1)])
            self.assertEqual(plain[tr]['mz_before_pulse'], rows[tr]['mz_before_pulse'])

    def test_invalid_relaxation_and_repetitions(self):
        for bad in (0., -1., math.nan):
            with self.assertRaisesRegex(ValueError, "T1"):
                bench.run_pipeline(model=bench.Model(spin_t1_s=bad))
        for kwargs in [dict(repetitions=2, tr_s=.010), dict(repetitions=0), dict(tr_s=math.inf)]:
            with self.assertRaises(ValueError):
                bench.run_pipeline(bench.spin_echo_sequence(**kwargs))

    def test_adc_window_conflict(self):
        seq = replace(bench.spin_echo_sequence(), adc_center_s=.005)
        with self.assertRaisesRegex(ValueError, 'transmit gate'):
            bench.run_pipeline(seq)


if __name__ == '__main__':
    unittest.main()
