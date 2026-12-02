"""Real IF digitization and coherent Fourier-band extraction for imaging.

Frequencies are in Hz, physical time in seconds, and voltages in microvolts.
The ADC time origin is the excitation center, as in stage1.Tone.voltage.
"""
from cmath import rect
from functools import lru_cache
from math import tau

SAMPLE_RATE_HZ = 1_000_000


@lru_cache(maxsize=16)
def _twiddles(size):
    return tuple(rect(1, -tau*i/size) for i in range(size//2))


def _radix2(values):
    n=len(values)
    out=list(values)
    j=0
    for i in range(1,n):
        bit=n//2
        while j & bit:
            j ^= bit
            bit //= 2
        j ^= bit
        if i<j:
            out[i],out[j]=out[j],out[i]
    size=2
    while size<=n:
        half=size//2
        roots=_twiddles(size)
        for start in range(0,n,size):
            for offset,root in enumerate(roots):
                i=start+offset
                a,b=out[i],root*out[i+half]
                out[i],out[i+half]=a+b,a-b
        size *= 2
    return out


@lru_cache(maxsize=8)
def _chirp_kernel(n):
    # Bluestein computes an exact N-point DFT for arbitrary ADC gate lengths.
    size=1<<(2*n-2).bit_length()
    chirp=tuple(rect(1, -tau*(j*j % (2*n))/(2*n)) for j in range(n))
    kernel=[0j]*size
    kernel[0]=1
    for j in range(1,n):
        kernel[j]=kernel[-j]=chirp[j].conjugate()
    return chirp,_radix2(kernel)


def fft(values):
    n=len(values)
    if n & (n-1)==0:
        return _radix2(values)
    chirp,kernel=_chirp_kernel(n)
    padded=[v*c for v,c in zip(values,chirp)]+[0j]*(len(kernel)-n)
    product=[(a*b).conjugate() for a,b in zip(_radix2(padded),kernel)]
    convolution=_radix2(product)
    return [c*convolution[i].conjugate()/len(kernel) for i,c in enumerate(chirp)]


def sample_if(magnetization,receiver,if_hz,start_s):
    """Evaluate the real LF output on the 1 MS/s ADC clock."""
    phase=rect(1,tau*if_hz*start_s)
    step=rect(1,tau*if_hz/SAMPLE_RATE_HZ)
    raw=[]
    for xy in magnetization:
        raw.append((receiver*xy*phase).real)
        phase *= step
    return raw


def extract_band(raw,if_hz,start_s,count,inspect=False):
    """Preserve phase across shots while selecting exactly count IF bins."""
    n=len(raw)
    if not 1<count<=n:
        raise ValueError('The ADC gate must contain at least two output bins and enough raw samples.')
    bin_hz=SAMPLE_RATE_HZ/n
    half_band=count*bin_hz/2
    if abs(if_hz)-half_band<=0 or abs(if_hz)+half_band>=SAMPLE_RATE_HZ/2:
        raise ValueError('The imaging IF passband must fit between DC and the raw ADC Nyquist frequency.')
    # A lower-sideband acquisition selects negative DFT bins so the original
    # complex phase survives. Its real-ADC one-sided spectrum is at |IF|.
    center=round(if_hz/bin_hz)
    offset=if_hz-center*bin_hz
    spectrum=None
    if inspect or abs(offset)<1e-8:
        spectrum=fft(raw)
    if abs(offset)<1e-8:
        aligned=spectrum
    else:
        # Fractional-bin tuning gives the same centered passband for any LO.
        step=rect(1,-tau*offset/SAMPLE_RATE_HZ)
        phase=1+0j
        shifted=[]
        for voltage in raw:
            shifted.append(voltage*phase)
            phase *= step
        aligned=fft(shifted)
    scale=rect(2/n,-tau*if_hz*start_s)
    bins=[scale*aligned[center+m] for m in range(-(count//2),count-count//2)]
    magnitudes=None
    if inspect:
        magnitudes=[abs(v)*(1 if i==0 or 2*i==n else 2)/n
                    for i,v in enumerate(spectrum[:n//2+1])]
    return bins,magnitudes


def baseband_samples(bins,count):
    """Inverse Fourier series of the extracted band at count uniform times."""
    first=-(len(bins)//2)
    return [sum(value*rect(1,tau*(first+j)*i/count) for j,value in enumerate(bins))
            for i in range(count)]
