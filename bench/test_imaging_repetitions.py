"""Independent checks of repetition recovery, coherent averaging and course SNR."""
from math import exp, pi, sqrt, tau
from statistics import stdev
import unittest

import imaging
from test_imaging import fixture


def repeated_request():
    body = fixture('phaseEncoding', 'acquire', 0)
    body['spatial'].update(excitation='volume', trMs=250, averages=1, noiseRmsUv=180)
    return body


def with_archive(request, result, **changes):
    return dict(request, records=result['records'], acquisitionHistory=result['acquisitionHistory'], **changes)


class RepetitionTests(unittest.TestCase):
    def test_physical_averages_and_archive_replay(self):
        request = repeated_request()
        # The driven angles are deliberately imperfect. The coherent average
        # must work even when a new FID from recovering Mz accompanies the echo.
        request['base']['rfDrive'] = .65
        raw_records = []
        group = imaging.experiment(dict(request, spatial=dict(request['spatial'], averages=4)))
        single = None
        for _ in range(4):
            single = imaging.experiment(with_archive(request, single) if single else request)
            raw_records.append(single['receiverAcquisition']['rawUv'])
        mean = [sum(values)/4 for values in zip(*raw_records)]
        raw = group['receiverAcquisition']['rawUv']
        self.assertLess(max(abs(a-b) for a,b in zip(raw,mean)), 1e-8)
        self.assertEqual(group['spin']['vectors'], single['spin']['vectors'])
        self.assertEqual(group['spin']['zVectors'], single['spin']['zVectors'])
        next_line = imaging.experiment(with_archive(request, group, index=3))
        self.assertAlmostEqual(next_line['spin']['initialMz'], group['acquisitionHistory']['nextMz'])
        replay = imaging.experiment(with_archive(request, next_line, action='inspect'))
        self.assertEqual(replay['receiverAcquisition'], group['receiverAcquisition'])
        self.assertEqual(replay['echo'], group['echo'])
        self.assertEqual(replay['spin']['vectors'], group['spin']['vectors'])
        self.assertEqual(replay['acquisitionHistory'], next_line['acquisitionHistory'])

    def test_tr_and_steady_state_from_ideal_bloch_recovery(self):
        request = repeated_request()
        request['base']['t1'] = 1000.
        pulses, fields, _ = imaging.signal_path(request['spatial'], request['base'], request['coil'])
        nominal_angles = [tau*imaging.GYRO*abs(fields[p.center_s])*p.width_s for p in pulses]
        request['spatial']['drive'] = (pi/2)/nominal_angles[0]
        request['base']['rfDrive'] = pi/nominal_angles[1]
        for tr in (100, 1000):
            request['spatial'].update(teMs=20, trMs=tr, noiseRmsUv=0)
            shot = imaging.experiment(request)
            # Ideal 90 -> Mz=0; at TE/2 the 180 pulse reverses recovered Mz.
            before_ref = 1 - exp(-10/1000)
            expected = 1 - (1+before_ref)*exp(-(tr-10)/1000)
            self.assertAlmostEqual(shot['acquisitionHistory']['nextMz'], expected, places=10)
            for next_shot in (imaging.experiment(with_archive(request, shot, index=2)),
                              imaging.experiment(dict(request, spatial=dict(request['spatial'],steadyState=True)))):
                self.assertAlmostEqual(next_shot['spin']['initialMz'], expected, places=10)
            self.assertLess(len(shot['spin']['times']), 550)
        request['spatial'].update(teMs=100, trMs=40)
        with self.assertRaisesRegex(ValueError, 'TR'):
            imaging.experiment(request)

    def test_manual_four_average_counts_and_measured_snr(self):
        request = repeated_request()
        # Follow the manual's 8 ms acquisition window and constant-TR steady state.
        request['mode'] = 'projection'
        request['spatial'].update(teMs=24, trMs=1000, readMs=8, steadyState=True, noiseRmsUv=500, readG=0)
        ratios = []
        for count in (1, 4, 16, 64):
            request['spatial']['averages'] = count
            result = imaging.experiment(request)
            rx = result['receiverAcquisition']
            left, right = (round(f/rx['binHz']) for f in rx['noiseBandHz'])
            noise = stdev(rx['spectrumUv'][left:right])
            signal = max(rx['spectrumUv'][round(rx['passbandHz'][0]/rx['binHz']):round(rx['passbandHz'][1]/rx['binHz'])])
            self.assertAlmostEqual(rx['spectralSnr'], 1.26*signal/noise)
            ratios.append(rx['spectralSnr'])
        for n, snr in zip((1,4,16,64), ratios):
            self.assertAlmostEqual(snr/ratios[0]/sqrt(n), 1, delta=.14)

    def test_ordered_spokes_match_individual_acquisitions(self):
        request = repeated_request()
        request.update(mode='projection', index=0)
        request['spatial'].update(averages=2)
        result = imaging.experiment(dict(request, action='series'))
        first = imaging.experiment(request)
        second = imaging.experiment(with_archive(request, first, index=5, readStrengths=first['readStrengths']))
        self.assertEqual(first['echo'], dict(result['records'])[0])
        self.assertEqual(second['echo'], dict(result['records'])[5])
        self.assertEqual(result['acquisitionHistory']['shots'], 72)
