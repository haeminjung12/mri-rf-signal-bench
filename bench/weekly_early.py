"""Simulated activities for Labs 0–3. Waveform clocks are in ms unless labeled."""
from base64 import b64encode
from inspect import getsource
from struct import pack
from math import ceil, isfinite, log10, pi, sin, tau

from imaging_receiver import fft
from stage1 import attenuator


def number(c, key, default, low, high):
    value = c.get(key, default)
    if type(value) not in (int, float) or not isfinite(value) or not low <= value <= high:
        raise ValueError(f'{key} must be between {low} and {high}.')
    return value


def choice(c, key, default, options):
    value = c.get(key, default)
    if value not in options:
        raise ValueError(f'Unknown {key}.')
    return value


def trace(label, points, color=None, dots=False):
    result = dict(label=label, points=points)
    if color:
        result['color'] = color
    if dots:
        result['dots'] = True
    return result


def plot(title, x, y, traces, **options):
    return dict(title=title, xLabel=x, yLabel=y, traces=traces, **options)


RF, SAMPLE, CONTROL = '#245777', '#a44816', '#526554'


def gates(intervals, end, level=1., baseline=0.):
    pts = [[0,baseline]]
    for a,b in intervals:
        pts.extend([[a,baseline],[a,baseline+level],[b,baseline+level],[b,baseline]])
    pts.append([end,baseline])
    return pts


def centered_spectrum(samples, dt_s):
    """Center time zero for the FFT, then order bins from negative to positive."""
    half = len(samples)//2
    raw = fft(samples[half:] + samples[:half])
    spectrum = raw[half:] + raw[:half]
    frequency_hz = [j/(len(samples)*dt_s) for j in range(-half,half)]
    return frequency_hz, spectrum


def matlab4_column(name, data, complex_data=False):
    """MATLAB Level 4 little-endian, full double-precision column matrix."""
    var = name.encode('ascii')+bytes(1)
    header = pack('<5i',0,len(data),1,int(complex_data),len(var))+var
    fmt = '<'+str(len(data))+'d'
    real = pack(fmt, *(v.real for v in data))
    imag = pack(fmt, *(v.imag for v in data)) if complex_data else b''
    return header+real+imag


def hard_pulse(c):
    width = number(c,'widthUs',100,10,600)
    if int(width)!=width:
        raise ValueError('Pulse width must be a whole number of microseconds.')
    n = 1000
    t = list(range(-n//2,n//2))
    # A half-open discrete gate gives exactly width samples on the 1 µs clock.
    y = [int(-width/2 <= a < width/2) for a in t]
    frequency, transform = centered_spectrum(y,1e-6)
    null_khz = 1000/width
    view = choice(c,'view','±40 kHz',('±40 kHz','±10 kHz','Full spectrum'))
    bound = {'±40 kHz':40,'±10 kHz':10,'Full spectrum':500}[view]
    # Independent 1 kHz FFT bins. Zero-filled interpolation of the same record
    # displays sub-bin nulls for the longer pulses assigned in this exercise.
    bins = [[f/1000,abs(z)/width] for f,z in zip(frequency,transform) if abs(f/1000)<=bound]
    traces = [trace('1 kHz FFT bins',bins,RF,view!='Full spectrum')]
    if view!='Full spectrum':
        from cmath import rect
        fine=[]
        for i in range(801):
            f=(i-400)*bound/400
            w=tau*f/1000
            mag=width if abs(w)<1e-14 else abs((1-rect(1,w*width))/(1-rect(1,w)))
            fine.append([f,mag/width])
        traces.insert(0,trace('Sampled pulse transform',fine,'#556069'))
    b0 = number(c,'b0T',.08,.001,.5)
    return dict(plots=[plot('Hard pulse','Time (µs)','Amplitude', [trace('Pulse',list(map(list,zip(t,y))),RF)]),
                       plot('Fourier spectrum','Frequency offset (kHz)','Magnitude / peak',traces,xDomain=[-bound,bound],yDomain=[0,1.05])],
                readout=f'First null  {null_khz:g} kHz   ·   FFT peak  {max(abs(x) for x in transform):.0f}   ·   Proton frequency at {b0:g} T  {42.57*b0:.4g} MHz',
                firstNullHz=1e6/width, fftPeak=abs(transform[n//2]), binHz=1000,
                fftSource=getsource(centered_spectrum),
                matBase64=b64encode(matlab4_column('frequency_hz',frequency)+
                                    matlab4_column('Transforms',transform,True)).decode('ascii'))


def sampled_burst(t, bursts, fkhz, phase, block, average):
    # Each output is either one 100 MS/s tick, or the block mean. Sum partial
    # blocks across pulse boundaries with the finite geometric sine series.
    total=0.
    for a,b in bursts:
        if not average:
            if a-1e-12<=t<b-1e-12:
                return sin(tau*fkhz*(t-a)+phase)
            continue
        dt=.00001
        lo=max(0,ceil((a-t)/dt-1e-7))
        hi=min(block,ceil((b-t)/dt-1e-7))
        if hi<=lo:
            continue
        angle=tau*fkhz*dt
        gain=sin((hi-lo)*angle/2)/sin(angle/2)
        total+=gain*sin(tau*fkhz*(t-a)+phase+angle*(lo+hi-1)/2)
    return total/block


def loopback(c):
    train=choice(c,'train','Two RF bursts',('Two RF bursts','Starter train','Custom'))
    starter=train=='Starter train'
    f=number(c,'frequencyKHz',1 if starter else 3300,.1,5000)
    fs=choice(c,'rateKSps',250 if starter else 1000,(250,500,1000,2000))
    gate=number(c,'gateMs',20 if starter else 8,1,20)
    phase=number(c,'phaseDeg',0,0,360)*pi/180
    mode=choice(c,'sampling','Decimate',('Decimate','Average'))
    width=number(c,'widthUs',1000 if starter else 400,10,5000)/1000
    pd=number(c,'predelayMs',2 if starter else 3,0,20)
    n=number(c,'burstCount',4 if starter else 2,1,12)
    if int(n)!=n:raise ValueError('Pulse count must be an integer.')
    n=int(n)
    bursts=[(pd+i*(width+pd), (i+1)*(width+pd)) for i in range(n)]
    timing=choice(c,'trigger','Program start',('Program start','Halfway through first','1 ms before second'))
    start=0.
    if timing=='Halfway through first':
        start=pd+width/2
    elif timing=='1 ms before second':
        if n<2:raise ValueError('A second-pulse trigger requires at least two W1 pulses.')
        start=bursts[1][0]-1
        if start<0:raise ValueError('The requested trigger falls before program start. Increase predelay or pulse width.')
    requested=round(gate*fs)
    count=min(8192,requested)
    end=start+count/fs
    block=100000//fs
    raw=[[start+i/fs,sampled_burst(start+i/fs,bursts,f,phase,block,mode=='Average')] for i in range(count)]
    zoom=max(start,next((a for a,b in bursts if b>start),start))
    zoom=min(zoom,max(start,end-min(.05,count/fs)))
    width_zoom=min(end-zoom,width,max(12/fs,4/f))
    times=[zoom+width_zoom*i/400 for i in range(401)]
    carrier=trace('Analog W1',[[1000*(t-zoom),sampled_burst(t,bursts,f,phase,block,False)] for t in times],RF)
    sampled=trace('CH1 samples',[[1000*(t-zoom),v] for t,v in raw if zoom-1e-12<=t<=zoom+width_zoom+1e-12],SAMPLE,True)
    alias=abs((f+fs/2)%fs-fs/2)
    clipped=f'   ·   {gate:g} ms request limited by the 8192-sample buffer' if requested>count else ''
    timeline=max(end,bursts[-1][1])+.25
    return dict(plots=[
        plot('W1 pulse train and DIO1 trigger','Program time (ms)','Voltage (V)',
             [trace('W1 envelope',gates(bursts,timeline),RF),
              trace('DIO1 rising edge',[[start,0],[start,3.3]],CONTROL)],xDomain=[-.02*timeline,timeline]),
        plot('CH1 acquisition','Program time (ms)','Voltage (V)',[trace('CH1',raw,SAMPLE)],yDomain=[-1.1,1.1]),
        plot('Carrier and ADC samples','Time from detail start (µs)','Voltage (V)',[carrier,trace('',sampled['points'],SAMPLE),sampled],yDomain=[-1.1,1.1])],
        readout=f'{count} samples   ·   Capture {start:g}–{end:g} ms   ·   Sampled carrier {alias:g} kHz{clipped}',
        count=count, startMs=start,endMs=end,aliasHz=alias*1000,burstsMs=bursts)


def pulse_timing(c):
    te=number(c,'teMs',10,5,10)
    tp=1.
    predelay=te/2-tp
    first,second=predelay,predelay+te/2
    center=first+tp/2
    echo=center+te
    acq=number(c,'acqMs',5.12,.512,8.192)
    gate=choice(c,'trigger','Expected echo',('Expected echo','First RF pulse','Second RF pulse'))
    adc_start={'Expected echo':echo-acq/2,'First RF pulse':first,'Second RF pulse':second}[gate]
    end=max(adc_start+acq,echo)+1
    arbitrary=choice(c,'shape','Triangle',('Ramp','Triangle','Trapezoid'))
    length=number(c,'arbMs',1,.5,2)
    wait=number(c,'arbDelayMs',0,0,2)
    arb_start=first+tp+wait
    end=max(end,arb_start+length+.1)
    unit={'Ramp':[(0,0),(1,1),(1,0)],'Triangle':[(0,0),(.5,1),(1,0)],
          'Trapezoid':[(0,0),(.25,1),(.75,1),(1,0)]}[arbitrary]
    w2=[[0,0]]+[[arb_start+d*length,2*y] for d,y in unit]+[[end,0]]
    analog=[trace('W1 · 3.3 MHz envelope',gates([(first,first+tp),(second,second+tp)],end,1.5),RF),
            trace('W2 · custom output',w2,SAMPLE)]
    # Each row is a digital channel; a 0.55 row lift denotes logic high.
    lines=[('DIO1 · scope',0,.1),('DIO2 · T/R',first-.1,second+tp+.1),
           ('DIO3 · attenuator',first-.1,first+tp+.1),('DIO4 · ADC',adc_start,adc_start+acq)]
    digital=[trace(label,gates([(a,b)],end,.55,i),CONTROL) for i,(label,a,b) in enumerate(lines,1)]
    source=choice(c,'scopeSource','W1',('W1','W2','DIO2','DIO3'))
    fs=choice(c,'rateKSps',1000,(500,1000))
    count=round(acq*fs)
    def voltage(t):
        if source=='W1':
            return 1.5*sampled_burst(t,[(first,first+tp),(second,second+tp)],3300,0,1,False)
        if source=='W2':
            fraction=(t-arb_start)/length
            for (a,va),(b,vb) in zip(unit,unit[1:]):
                if a<=fraction<b:
                    return 2*(va+(vb-va)*(fraction-a)/(b-a))
            return 0.
        _,a,b=lines[1 if source=='DIO2' else 2]
        return 3.3 if a<=t<b else 0.
    adc_times=[adc_start+i/fs for i in range(count)]
    capture=[[t,voltage(t)] for t in adc_times]
    axis={'W1':[-1.6,1.6],'W2':[-.1,2.1],'DIO2':[-.1,3.5],'DIO3':[-.1,3.5]}[source]
    return dict(plots=[plot('Analog outputs','Program time (ms)','Voltage (V)',analog,xDomain=[0,end]),
                       plot('Digital control lines','Program time (ms)','DIO channel · raised = high',digital,
                            xDomain=[0,end],yDomain=[1,5]),
                       plot(source+' → CH1 acquisition','Program time (ms)','Voltage (V)',[trace('CH1',capture,SAMPLE)],
                            xDomain=[adc_start,adc_start+acq],yDomain=axis)],
                readout=f'Predelay {predelay:g} ms   ·   Expected echo {echo:g} ms   ·   DIO4 {adc_start:g}–{adc_start+acq:g} ms   ·   {count} samples',
                predelayMs=predelay,echoMs=echo, adcStartMs=adc_start, adcEndMs=adc_start+acq)


def transmit_frontend(c):
    source=number(c,'sourceV',1,1,5)
    switch=choice(c,'switch','Timed T/R',('Timed T/R','Transmit','Receive'))
    att=choice(c,'attenuation','First pulse −6 dB',('First pulse −6 dB','Always 0 dB','Always −6 dB'))
    delay=number(c,'attDelayUs',-100,-1000,1000)/1000
    width=.5
    pulses=[(2,2+width),(7,7+width)]
    left,right=pulses[0][0]+delay,pulses[0][1]+.1
    def states(t):
        tx=switch=='Transmit' or (switch=='Timed T/R' and 1.9<=t<7.6)
        attenuated=att=='Always −6 dB' or (att=='First pulse −6 dB' and left<=t<right)
        return tx,attenuated
    def transfer(v,t):
        tx,attenuated=states(t)
        t1=attenuator(v,6 if attenuated else 0)
        if tx:
            # Manual p. 30 gives 0.5 dB insertion loss and 30 dBm P1dB.
            # Smooth compression through that specified input-power point.
            v1db=(2*50*1.)**.5
            compression=(1+(10**(.2)-1)*(t1/v1db)**4)**-.25
            return t1,t1*10**(-.5/20)*compression
        return t1,t1*10**(-50/20)  # nominal TX-to-coil isolation
    edges=sorted({0.,9.,1.9,7.6,left,right,*[e for pulse in pulses for e in pulse]})
    curves=[[],[],[]]
    controls=[[],[]]
    for a,b in zip(edges,edges[1:]):
        t=(a+b)/2
        for pts,active in zip(controls,states(t)):
            pts.extend([[a,int(active)],[b,int(active)]])
        w1=source if any(lo<=t<hi for lo,hi in pulses) else 0
        for pts,val in zip(curves,(w1,*transfer(w1,t))):
            pts.extend([[a,val],[b,val]])
    centers=[(a+b)/2 for a,b in pulses]
    sweep=[[],[]]
    loss=[]
    for i in range(41):
        v=1+i*.1
        for pts,t in zip(sweep,centers):
            vpk=transfer(v,t)[1]
            pts.append([v,1000*vpk*vpk/(2*50)])
        t1,t2=transfer(v,centers[1])
        loss.append([v,20*log10(t1/t2)])
    volts=[transfer(source,t)[1] for t in centers]
    powers=[10*v*v for v in volts]
    sweep_view=choice(c,'sweep','Output power',('Output power','Switch loss'))
    if sweep_view=='Output power':
        sweep_plot=plot('RF power into 50 Ω','Loaded W1 voltage (V peak)','Power during pulse (mW)',
                        [trace(name,pts,col) for name,pts,col in zip(('First pulse center','Second pulse center'),sweep,(RF,SAMPLE))])
    else:
        sweep_plot=plot('T/R switch loss at the second pulse','Loaded W1 voltage (V peak)','20 log₁₀(|T1|/|T2|) (dB)',
                        [trace('Insertion loss in TX, isolation in RX',loss,SAMPLE)])
    return dict(plots=[plot('RF transmit path','Program time (ms)','Envelope (V peak)',
                            [trace(name,pts,col) for name,pts,col in zip(('W1','T1 · attenuator out','T2 · coil feed'),curves,('#626568',RF,SAMPLE))]),
                       plot('T/R and attenuator control','Program time (ms)','Selected state (0 / 1)',
                            [trace(name,pts,col) for name,pts,col in zip(('TX selected','6 dB selected'),controls,(CONTROL,SAMPLE))],yDomain=[-.1,1.1]),
                       sweep_plot],
                readout=f'T2 at pulse centers   {volts[0]:.4g} / {volts[1]:.4g} V peak   ·   {powers[0]:.4g} / {powers[1]:.4g} mW',
                centerV=volts,powerMw=powers)


def experiment(body):
    week=body.get('week')
    if type(week) is not int or week not in (1,2,3,4):
        raise ValueError('Select week 1–4.')
    controls=body.get('controls',{})
    if not isinstance(controls,dict):
        raise ValueError('Invalid weekly controls.')
    return (hard_pulse,loopback,pulse_timing,transmit_frontend)[week-1](controls)
