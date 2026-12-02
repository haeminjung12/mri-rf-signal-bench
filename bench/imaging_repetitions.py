"""Phase-coherent spin-echo repetitions with ideal spoiling between shots.

The uniform longitudinal component survives a TR. Residual transverse and
spatially modulated longitudinal coherences are excluded from the next shot.
All pathways are retained during the shot itself. Noise is referred to the
digitizer input in µV RMS per real ADC sample.
"""
from math import exp, isfinite, sqrt
from random import Random


def number(value, lo, hi):
    return type(value) in (int, float) and isfinite(value) and lo <= value <= hi


class Repetitions:
    def __init__(self, spatial, saved, tr_ms, te_ms, t1_ms, cos_tip, cos_ref):
        self.active = any(k in spatial for k in ('averages', 'trMs', 'steadyState', 'noiseRmsUv'))
        self.count = spatial.get('averages', 1)
        self.noise = spatial.get('noiseRmsUv', 0.)
        self.seed = spatial.get('noiseSeed', 7626)
        steady = spatial.get('steadyState', False)
        if type(self.count) is not int or not 1 <= self.count <= 64:
            raise ValueError('Use between 1 and 64 averages.')
        if not number(self.noise, 0., 1e6) or type(self.seed) is not int or not 0 <= self.seed < 2**32:
            raise ValueError('Invalid ADC noise amplitude or seed.')
        if type(steady) is not bool:
            raise ValueError('Invalid steady-state setting.')
        # Mz just before the next excitation = intercept + slope * Mz_in.
        e1 = exp(-te_ms / (2*t1_ms))
        e2 = exp(-(tr_ms-te_ms/2) / t1_ms)
        self.intercept = 1 + (cos_ref*(1-e1)-1)*e2
        self.slope = cos_tip*cos_ref*e1*e2
        initial = self.intercept/(1-self.slope) if steady else 1.
        saved = saved or {}
        if not isinstance(saved, dict):
            raise ValueError('Invalid acquisition history.')
        self.ordinal = saved.get('shots', 0)
        self.mz = saved.get('nextMz', initial)
        if type(self.ordinal) is not int or not 0 <= self.ordinal <= 2**50 or not number(self.mz, -1.000001, 1.000001):
            raise ValueError('Invalid repetition history.')
        self.fresh_steady = steady and not saved
        self.entries = {}
        for key, group in saved.get('entries', []):
            if (not isinstance(group, dict) or type(group.get('shot')) is not int
                    or group['shot'] < 0 or type(group.get('count')) is not int
                    or not 1 <= group['count'] <= 64 or group['shot']+group['count'] > self.ordinal
                    or not number(group.get('mz'), -1.000001, 1.000001)
                    or not number(group.get('noise'), 0, 1e6)
                    or type(group.get('seed')) is not int or not 0 <= group['seed'] < 2**32):
                raise ValueError('Invalid saved repetition group.')
            self.entries[key] = group

    def set_transition(self, intercept, slope):
        self.intercept, self.slope = intercept, slope
        if self.fresh_steady:
            self.mz = intercept/(1-slope)

    def group(self):
        return dict(shot=self.ordinal, count=self.count, mz=self.mz, noise=self.noise, seed=self.seed)

    def trajectory(self, group):
        # The Bloch solution is affine in initial Mz. Evaluating the signal for
        # the mean of these initial populations gives the exact average signal.
        total = 0.
        mz = group['mz']
        for _ in range(group['count']):
            last = mz
            total += mz
            mz = self.intercept + self.slope*mz
        return total/group['count'], last, mz

    def advance(self, key):
        group = self.group()
        if self.active:
            self.entries[key] = group
            self.mz = self.trajectory(group)[2]
            self.ordinal += self.count
        return group

    def saved(self):
        return dict(shots=self.ordinal, nextMz=self.mz, entries=sorted(self.entries.items()))


def add_adc_noise(raw, group):
    rms = group['noise']
    if not rms:
        return
    # One independent reproducible ADC noise record per physical repetition.
    # Each record has the same pulse/receiver phase reference and sample clock.
    scale = rms / group['count']
    for ordinal in range(group['shot'], group['shot'] + group['count']):
        gaussian = Random((group['seed'] << 64) + ordinal).gauss
        for i in range(len(raw)):
            raw[i] += gaussian(0., scale)


def spectral_snr(spectrum, bins, rate, bin_hz):
    # Use the upper 65–90% of the positive Nyquist range, separated from
    # the receiver's 50–150 kHz IF. All magnitudes have the same µV scale.
    left, right = .65*rate/2, .9*rate/2
    background = spectrum[round(left/bin_hz):round(right/bin_hz)]
    # Lecture material, PDF p. 71: 1.26 × peak / std of off-peak magnitudes.
    mean = sum(background)/len(background)
    std = sqrt(sum((x-mean)**2 for x in background)/(len(background)-1))
    peak = max(map(abs, bins))
    return dict(spectralSignalUv=peak, spectralNoiseUv=std, spectralSnr=1.26*peak/std if std else None,
                noiseBandHz=[left, right])
