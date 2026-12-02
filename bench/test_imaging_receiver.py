"""Independent ADC and DFT references for the imaging receiver."""
import cmath
import math
import unittest

import imaging_receiver as rx


def direct_bin(raw,freq_hz):
    return sum(v*cmath.exp(-1j*math.tau*freq_hz*j/rx.SAMPLE_RATE_HZ) for j,v in enumerate(raw))


class ImagingReceiverTests(unittest.TestCase):
    def test_keeps_complex_phase_and_rejects_outside_passband(self):
        n=2000
        center=100_000
        start=.0091234
        amplitude=3-4j
        delta=2000
        # Independently form actual real voltage including a much larger
        # tone outside the 16 kHz width. All tones complete whole DFT cycles.
        raw=[]
        for j in range(n):
            t=start+j/rx.SAMPLE_RATE_HZ
            raw.append((amplitude*cmath.exp(1j*math.tau*(center+delta)*t)).real
                       +31*math.cos(math.tau*(center+13_000)*t))
        bins,spectrum=rx.extract_band(raw,center,start,32,True)
        self.assertAlmostEqual(spectrum[204],5.)
        self.assertAlmostEqual(spectrum[226],31.)
        echo=rx.baseband_samples(bins,32)
        for j,v in enumerate(echo):
            t=start+j/16000
            self.assertLess(abs(v-amplitude*cmath.exp(1j*math.tau*delta*t)),1e-9)

    def test_off_bin_if_non_radix_two_and_odd_band_match_direct_dft(self):
        n=599
        center=91_237
        start=.012345
        count=9
        raw=[math.sin(.18*j)+.6*math.cos(.71*j-.2) for j in range(n)]
        bins,spectrum=rx.extract_band(raw,center,start,count,True)
        for j,v in enumerate(bins):
            f=center+(j-count//2)*rx.SAMPLE_RATE_HZ/n
            ref=2*direct_bin(raw,f)/n*cmath.exp(-1j*math.tau*center*start)
            self.assertLess(abs(v-ref),1e-10)
        for i in (0,54,n//2):
            ref=abs(direct_bin(raw,i*rx.SAMPLE_RATE_HZ/n))*(1 if i==0 else 2)/n
            self.assertAlmostEqual(spectrum[i],ref)
        for f in (100,499000):
            with self.assertRaisesRegex(ValueError,'Nyquist'):
                rx.extract_band(raw,f,start,count)

    def test_lower_sideband_preserves_phase_and_spectrum_abscissa(self):
        rate=rx.SAMPLE_RATE_HZ
        center,offset=-75_000.,1500.
        amplitude=1.3-2.7j
        start=.005317
        raw=[(amplitude*cmath.rect(1,math.tau*(center+offset)*(start+i/rate))).real for i in range(2000)]
        bins,magnitude=rx.extract_band(raw,center,start,32,True)
        self.assertAlmostEqual(magnitude[147],abs(amplitude))
        for i,z in enumerate(rx.baseband_samples(bins,32)):
            self.assertLess(abs(z-amplitude*cmath.rect(1,math.tau*offset*(start+i/16000))),1e-9)
        for if_hz in (-7000.,-493000.):
            with self.assertRaisesRegex(ValueError,'Nyquist'):
                rx.extract_band(raw,if_hz,start,32)
