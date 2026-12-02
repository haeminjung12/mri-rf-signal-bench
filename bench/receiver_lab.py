"""Lab 4 small-signal receiver characterization; peak volts, hertz and seconds."""
from math import cos, isfinite, log, log10, sqrt, tau
from random import Random
from statistics import fmean, pstdev

from imaging_receiver import fft
import stage1 as rf

RATE=1_000_000
COUNT=8192
BOLTZMANN=1.380649e-23
TEMPERATURE=290.
RESISTANCE=50.
NOISE_FACTOR=10**(2.5/10)  # illustrative inexpensive preamp, manual p. 46
ADC_STEP=300e-6  # illustrative high-gain AD2 code width; uniform-error floor
PROBES=('source','T2','T3','T4','mixer','IF')
MODEL=rf.Model()


def numeric(body,key,default,low,high):
    v=body.get(key,default)
    if type(v) not in (int,float) or not isfinite(v) or not low<=v<=high:
        raise ValueError(f'{key} must be between {low} and {high}.')
    return v


def filter_gain(hz):
    # Smooth magnitude through the two bench fixture points: -1 dB at
    # 3.30 MHz, half power at 3.50 MHz. This is an assumed response curve.
    exponent=log(10**(MODEL.rf_insertion_db/10)-1)/log(rf.RF_HZ/3.5e6)
    return 1/sqrt(1+(abs(hz)/3.5e6)**exponent)


def tapped_tones(loaded,frf,flo,drive,gain):
    # Lab 4 bypasses the T/R switch and inserts a 60 dB pad at COIL.
    t2=rf.attenuator(loaded,60)
    t3=rf.rf_preamp(t2,gain)
    t4=rf.rf_lowpass(t3,-20*log10(filter_gain(frf)))
    difference,summed=rf.real_mixer(rf.Tone(t4,frf),rf.w2_oscillator(flo,drive))
    lf=[rf.Tone(t.peak_v*MODEL.lf_gain,t.hz) for t in (difference,summed)
        if abs(t.hz)<=MODEL.lf_bandwidth_hz]
    return dict(source=[rf.Tone(loaded,frf)],T2=[rf.Tone(t2,frf)],T3=[rf.Tone(t3,frf)],
                T4=[rf.Tone(t4,frf)],mixer=[difference,summed],IF=lf)


def noise_record(probe,bw,flo,drive,gain,quiet_generator=False):
    """Fold the analog one-sided noise spectrum onto the real 1 MS/s ADC grid."""
    df=RATE/COUNT
    # sqrt(4 kTR) is the open-circuit noise density. The matched preamp
    # input sees half this voltage; a directly terminated high-Z AD2 sees it all.
    thermal=4*BOLTZMANN*TEMPERATURE*RESISTANCE
    # A noiseless generator through a room-temperature 60 dB pad leaves
    # the pad's own thermal noise, kT(1-1/L) available at its output.
    input_fraction=1-1e-6 if quiet_generator else 1.
    amplified=thermal/4*(input_fraction+NOISE_FACTOR-1)*rf.rf_preamp(1.,gain)**2
    mixer_gain=abs(rf.real_mixer(rf.Tone(1.,rf.RF_HZ),rf.w2_oscillator(flo,drive))[0].peak_v)
    power=[0.]*(COUNT//2+1)
    for i in range(int(bw/df+.5)):
        f=(i+.5)*df
        if probe=='source': psd=0. if quiet_generator else thermal
        elif probe=='T2': psd=thermal/4*input_fraction
        elif probe=='T3': psd=amplified
        elif probe=='T4': psd=amplified*filter_gain(f)**2
        else:
            psd=amplified*mixer_gain**2*(filter_gain(flo-f)**2+filter_gain(flo+f)**2)
            if probe=='IF':
                psd*=MODEL.lf_gain**2 if f<=MODEL.lf_bandwidth_hz else 0.
        alias=i%COUNT
        power[min(alias,COUNT-alias)]+=psd*df
    # Treat the digitizer's code-width floor as additive white noise, as
    # when the input is dithered. It is added after the analog bandwidth limit.
    floor_per_bin=ADC_STEP**2/12/(COUNT/2)
    rng=Random(43051)
    spectrum=[0j]*COUNT
    for i in range(COUNT//2+1):
        edge=i in (0,COUNT//2)
        variance=power[i]+floor_per_bin*(.5 if edge else 1)
        scale=COUNT*sqrt(variance)*(1 if edge else .5)
        v=scale*complex(rng.gauss(0,1),0 if edge else rng.gauss(0,1))
        spectrum[i]=v
        if not edge:spectrum[-i]=v.conjugate()
    samples=[z.real/COUNT for z in fft(spectrum)]
    return samples


def sampled_peak(tones):
    """Fit the known generator frequency and phase to the real AD2 samples."""
    if not tones:return 0.,[0.]*COUNT
    basis=[[cos(tau*t.hz*i/RATE) for i in range(COUNT)] for t in tones]
    samples=[sum(t.peak_v.real*v for t,v in zip(tones,row)) for row in zip(*basis)]
    a=basis[0]
    aa=sum(x*x for x in a)
    ay=sum(x*y for x,y in zip(a,samples))
    if len(tones)==1:return abs(ay/aa),samples
    b=basis[1]
    bb=sum(x*x for x in b)
    ab=sum(x*y for x,y in zip(a,b))
    by=sum(x*y for x,y in zip(b,samples))
    determinant=aa*bb-ab*ab
    if determinant<1e-10*aa*bb:return None,samples  # products alias to the same frequency
    return abs((ay*bb-by*ab)/determinant),samples


def experiment(body):
    source=body.get('source','tone'); probe=body.get('probe','T3')
    if source not in ('tone','termination') or probe not in PROBES:
        raise ValueError('Unknown receiver input or probe.')
    loaded=numeric(body,'sourceV',1.5,0,5)
    frf=numeric(body,'rfMHz',3.3,.1,6)*1e6
    flo=numeric(body,'loMHz',3.2,.1,6)*1e6
    drive=numeric(body,'loV',1.,0,4)
    bw=numeric(body,'bandwidthKHz',3500,10,3500)*1000
    gain=numeric(body,'gainDb',60,0,60)
    signals=tapped_tones(loaded,frf,flo,drive,gain)
    if source=='termination' or loaded==0:
        samples=noise_record(probe,bw,flo,drive,gain,source=='tone')
        return dict(traceV=samples[:128],sampleRateHz=RATE,count=COUNT,
                    noiseRmsV=pstdev(samples),dcV=fmean(samples),bandwidthHz=bw)
    tones=signals[probe]
    primary,samples=sampled_peak(tones)
    frequency=abs(frf-flo) if probe in ('mixer','IF') else frf
    upstream={'source':'source','T2':'source','T3':'T2','T4':'T3','mixer':'T4','IF':'mixer'}[probe]
    vin=sampled_peak(signals[upstream])[0]
    ratio=20*log10(primary/vin) if primary and vin else None
    def selected_level(r,l):
        v=tapped_tones(loaded,r,flo,l,gain)[probe]
        return abs(v[0].peak_v) if v else 0.
    return dict(traceV=samples[:128],sampleRateHz=RATE,count=COUNT,outputV=primary,inputV=vin,
                gainDb=ratio,frequencyHz=frequency,upstream=upstream,
                sumHz=frf+flo if probe=='mixer' else None,
                aliasHz=abs((frequency+RATE/2)%RATE-RATE/2),
                frequencySweep=[[mhz,selected_level(mhz*1e6,drive)] for mhz in (i*.025 for i in range(4,241))],
                driveSweep=[[i*.25,selected_level(frf,i*.25)] for i in range(17)])
