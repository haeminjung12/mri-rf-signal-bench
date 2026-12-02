"""Weeks 6–8, using the bench winding, field, pulse, receiver and sampling models."""
from cmath import rect
from math import exp, sqrt, tau
from collections import Counter
from functools import lru_cache

import coil_design
import field_lab
import imaging_receiver
import imaging_repetitions
import stage1

COIL=dict(turns=10,length=12,diam=15.875,awg=24,material='copper',loss='q',q=60,target=3.3,
          mask1=21,trim1=41.9,mask2=2,trim2=35.6)
# 10-mm water tube on the bench's 20-mm X–Z grid.
WATER=''.join('1' if ((x-23.5)**2+(z-23.5)**2)<=12**2 else '0' for z in range(48) for x in range(48))
BASE=dict(rfDrive=1.,t1=1000.,t2=50.,gain=60.,referenceArea=WATER.count('1'))
BOUND=field_lab.bounded


def coil(body):
    model=dict(COIL)
    model.update({k:body[k] for k in ('turns','length','mask1','trim1','mask2','trim2') if k in body})
    result=coil_design.experiment(model)
    if result['turnsOverlap']:
        raise ValueError(f'This winding needs at least {result["minimumLength"]:.1f} mm for the turns to fit.')
    fit=[]
    for target in result['ideal'] or []:
        # Minimize capacitance error across the real switch bank and trimmer.
        choices=[]
        for mask in range(64):
            fixed=coil_design.bank_total(mask,0)
            trim=min(65.,max(.5,round(target-fixed,1)))
            choices.append((abs(target-fixed-trim),mask.bit_count(),mask,trim))
        _,_,mask,trim=min(choices)
        fit.append([mask,trim])
    settings=field_lab.Field.from_controls({},BASE)
    def field_value(x,z):
        return (settings.center+settings.offset_hz(x,z))*1000/field_lab.GAMMA
    return dict(sweep=result['sweep'],dip=result['dip'],bandwidth=result['bandwidth'],q=result['measuredQ'],
                inductance=result['L'],fit=fit,
                c1=result['c1'],c2=result['c2'],real=result['real'],imag=result['imag'],s11=result['s11'],
                survey=[[d,field_value(d,0),field_value(0,d)] for d in range(-10,11)],
                centerMT=field_value(0,0),centerMHz=settings.center/1e6)


def echo(body):
    drive=BOUND(body.get('drive',1.),0,5,'W1 amplitude (V)')
    width=BOUND(body.get('width',500),50,1500,'RF pulse width (µs)')
    te=BOUND(body.get('te',10),10,10,'Lab 6 Part I TE (ms)')
    gate=BOUND(body.get('gate',8.192),2.56,8.192,'Acquisition time (ms)')
    rf=BOUND(body.get('rf',3300),3270,3330,'W1 frequency (kHz)')*1000
    base=dict(BASE,rfDrive=drive,pulseWidthUs=width)
    field=dict(rfHz=rf,echoTimeMs=te)
    result=field_lab.experiment(dict(base=base,field=field,coil=COIL,mask=WATER,
                                     sweep=dict(centerHz=3.3e6,spanHz=60000,count=121)),sweep_only=True)
    setting=field_lab.Field.from_controls(field,base)
    pulses,fields,_=field_lab.transmit_receive(base,COIL,setting,te/1000,1.,.05,1.)
    nominal=[360*field_lab.GAMMA*abs(b)*p.width_s for b,p in zip(fields,pulses)]
    acquisition=acquire(base,setting,te/1000,gate/1000,1,save_raw=True)
    return dict(**acquisition,atTe=result['echoUv']/1000,peak=max(result['sweep'],key=lambda p:p[1])[0],
                sweep=[[hz/1000,uv/1000] for hz,uv in result['sweep']],flips=[a*drive for a in nominal],
                calibration=90/nominal[0],te=te)


def field_request(shimx,shimz):
    return dict(base=BASE,field=dict(shimXv=shimx,shimZv=shimz,echoTimeMs=80),coil=COIL,mask=WATER)


def spectrum(result):
    return [[f/1000,v/1000] for f,v in zip(result['spectrumHz'],result['spectrumUv']) if abs(f-100000)<=1200]


@lru_cache(maxsize=1)
def no_shim():
    return field_lab.experiment(field_request(0.,0.))


def shims(x,z):
    before=no_shim()
    after=field_lab.experiment(field_request(x,z)) if x or z else before
    return dict(before=spectrum(before),after=spectrum(after),original=before['linewidthHz'],
                linewidth=after['linewidthHz'],ppm=after['linewidthPpm'],currents=after['shimCurrentA'])


def averaging(body,x,z):
    te=BOUND(body.get('te',30),10,200,'TE (ms)')/1000
    tr=BOUND(body.get('tr',1000),100,5000,'TR (ms)')/1000
    gate=BOUND(body.get('gate',8),2,32,'Acquisition time (ms)')/1000
    averages=body.get('averages',1)
    if type(averages) is not int or not 1<=averages<=64:
        raise ValueError('Averages must be an integer from 1 to 64.')
    field=field_lab.Field.from_controls(dict(shimXv=x,shimZv=z),BASE)
    return acquire(BASE,field,te,gate,averages,tr=tr)


def acquire(base,field,te,gate,averages,tr=None,save_raw=False):
    rate=imaging_receiver.SAMPLE_RATE_HZ
    size=round(gate*rate)
    start=te-size/(2*rate)
    pulses,fields,gain=field_lab.transmit_receive(base,COIL,field,te,1.,.05,base['rfDrive'])
    if start<pulses[-1].end_s+stage1.CONTROL_MARGIN_S or (
            tr is not None and start+size/rate>tr+pulses[0].start_s-stage1.CONTROL_MARGIN_S):
        raise ValueError('The acquisition must fit between the refocusing and next transmit gates.')
    # Bin the range of static water offsets at 1 Hz, as on the spectroscopy page.
    offsets=Counter(round(o) for o in field.water(WATER) if o is not None)
    net=[0j]*size
    for delta,count in offsets.items():
        def packet(mz):
            return field_lab.PacketEcho(pulses,fields,field.center+delta,field,1.,.05,initial_mz=mz)
        def next_mz(mz):
            terms=packet(mz).components(tr)
            return terms[3]+terms[4].imag
        # With transverse spoiling the fixed point of this affine Bloch map
        # gives the magnetization just before excitation at steady state.
        mz=1.
        if tr is not None:
            intercept=next_mz(0.);slope=next_mz(1.)-intercept
            mz=intercept/(1-slope)
        state=packet(mz)
        v=sum(state.components(start)[:3])*count/BASE['referenceArea']
        step=rect(exp(-1/(rate*.05)),tau*delta/rate)
        for i in range(size):
            net[i]+=v
            v*=step
    fif=field.center-field.lo
    raw=imaging_receiver.sample_if(net,gain,fif,start)
    group=dict(noise=350.,seed=6743,shot=0,count=averages)
    imaging_repetitions.add_adc_noise(raw,group)
    spec=[2*abs(s)/size for s in imaging_receiver.fft(raw)[:size//2+1]]
    df=rate/size
    positive=[(i*df,v) for i,v in enumerate(spec) if abs(i*df-fif)<=4000]
    extras={}
    if save_raw:
        # Zero-fill only to interpolate both half-height crossings. Native FFT
        # bins still determine the independent noise estimate and resolution.
        nfft=1<<(4*size-1).bit_length()
        interp=imaging_receiver.fft(raw+[0.]*(nfft-size))
        positive=[(i*rate/nfft,2*abs(interp[i])/size)
                  for i in range(nfft//2+1) if abs(i*rate/nfft-fif)<=4000]
        extras=dict(rawUv=raw,startMs=start*1000,sampleRateHz=rate)
    snr=imaging_repetitions.spectral_snr(spec,[v for _,v in positive],rate,df)
    if save_raw:
        hz,mag=zip(*positive)
        noise_lo,noise_hi=snr['noiseBandHz']
        background=spec[round(noise_lo/df):round(noise_hi/df)]
        threshold=sum(background)/len(background)+5*snr['spectralNoiseUv']
        extras['linewidthHz']=field_lab.linewidth(hz,mag) if max(mag)>threshold and any(net) else None
        # Four carrier periods centered at TE give a phase-independent local
        # amplitude. Parseval scales the off-peak white-noise bins to time RMS.
        cycles=round(4*rate/fif)
        i0=(size-cycles)//2
        local_peak=2*abs(sum(raw[i]*rect(1,-tau*i*fif/rate) for i in range(i0,i0+cycles)))/cycles
        time_noise=sqrt(size*sum(v*v for v in background)/(4*len(background)))
        extras['timeSnr']=local_peak/time_noise if time_noise else None
    # Preserve real IF extrema within each time column of the overview.
    width=max(1,size//300)
    envelope=[]
    for i in range(0,size,width):
        chunk=raw[i:i+width]
        envelope.append([1000*(start+(i+(len(chunk)-1)/2)/rate),min(chunk)/1000,max(chunk)/1000])
    return dict(trace=envelope,spectrum=[[f/1000,v/1000] for f,v in positive],snr=snr['spectralSnr'],
                noise=snr['spectralNoiseUv'],signal=snr['spectralSignalUv'],df=df,adcNoiseRmsUv=group['noise'],**extras)


def experiment(body):
    week=body.get('week')
    if week==6:return coil(body)
    if week==7:return echo(body)
    if week==8:
        x=BOUND(body.get('x',0),-.1,.1,'X shim (V)')
        z=BOUND(body.get('z',0),-.1,.1,'Z shim (V)')
        if body.get('measurement','shim')=='shim':return shims(x,z)
        if body.get('measurement')=='averaging':return averaging(body,x,z)
    raise ValueError('Unknown weekly hardware measurement.')
