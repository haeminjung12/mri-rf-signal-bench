"""Lab 5 resonance search and Lab 6 DC shimming of the same modeled water sample."""
from cmath import rect
from dataclasses import dataclass, replace
from math import cos, exp, hypot, isfinite, sin, tau

import coil_design
import imaging_receiver
import stage1

GAMMA = stage1.GAMMA_HZ_PER_T
DEFAULT_B0_MT = 1000*stage1.RF_HZ/GAMMA
DEFAULT_SENSITIVITY = 13.75  # mT/m per V of AD2 command, matching the gradient drive
WATER_SIZE = 48


def bounded(value, low, high, name):
    if type(value) not in (int, float) or not isfinite(value) or not low <= value <= high:
        raise ValueError(f'{name} must be between {low} and {high}.')
    return value


@dataclass(frozen=True)
class Field:
    center: float
    rf: float
    lo: float
    shim_x: float
    shim_z: float
    shim_ax: float
    shim_az: float

    @classmethod
    def from_controls(cls, controls, base):
        from gradient_drive import from_voltage, GradientDrive
        calibration=controls.get('gradientDrive') or {}
        slopes=GradientDrive({k:calibration[k] for k in ('model','x','z') if k in calibration}).slopes
        b0 = bounded(controls.get('b0mT',DEFAULT_B0_MT),75,80,'B0 (mT)')
        rf = bounded(controls.get('rfHz',stage1.RF_HZ),3.15e6,3.45e6,'W1 (Hz)')
        lo = bounded(controls.get('loHz',1000*base.get('lo',3200)),3.10e6,3.30e6,'W2 (Hz)')
        dx = from_voltage(bounded(controls.get('shimXv',0.),-.1,.1,'X shim (V)'),slopes['x'])
        dz = from_voltage(bounded(controls.get('shimZv',0.),-.1,.1,'Z shim (V)'),slopes['z'])
        return cls(b0*GAMMA/1000, rf, lo, dx['gradientMtm'], dz['gradientMtm'], dx['currentA'], dz['currentA'])

    def offset_hz(self, x_mm, z_mm):
        # Example static field with two correctable slopes and a small fixed curvature.
        return GAMMA*1e-6*((.55+self.shim_x)*x_mm+(-.4125+self.shim_z)*z_mm) + .12*(x_mm*x_mm-z_mm*z_mm)

    def water(self, mask):
        if not isinstance(mask,str) or len(mask)!=48**2 or set(mask)-{'0','1'}:
            raise ValueError('A 48 × 48 water mask is required for the field experiment.')
        return [self.offset_hz((i%48+.5-24)*20/48,(24-i//48-.5)*20/48) if bit=='1' else None
                for i,bit in enumerate(mask)]


def rotation(mxy, mz, field_t, width_s, detune_hz):
    """Rectangular rotating-frame Bloch propagator exp[(omega1,0,delta) × t]."""
    x,y = field_t.real*GAMMA, field_t.imag*GAMMA
    magnitude = hypot(x,y,detune_hz)
    if not magnitude:
        return mxy,mz
    return rotate_about(mxy,mz,x/magnitude,y/magnitude,detune_hz/magnitude,tau*magnitude*width_s)


def rotate_about(mxy,mz,x,y,z,angle):
    mx,my = mxy.real,mxy.imag
    c,s = cos(angle),sin(angle)
    d = (x*mx+y*my+z*mz)*(1-c)
    return complex(c*mx+s*(y*mz-z*my)+d*x,c*my+s*(z*mx-x*mz)+d*y), c*mz+s*(x*my-y*mx)+d*z


def center_rotation(mxy,mz,field,width,delta):
    # Center-to-center free precession already includes both pulse half-widths.
    # Remove that phase on either side of the exact rectangular propagator.
    undo = rect(1,-tau*delta*width/2)
    xy,z = rotation(mxy*undo,mz,field,width,delta)
    return xy*undo,z


class PacketEcho:
    """Finite RF rotations with free evolution apportioned to RF centers.

    Return transverse terms in a frame rotating at the mean field's Larmor
    frequency. Instrument phase relative to the receiver is applied only once.
    T1 and T2 act during center-to-center propagation.
    """
    def __init__(self, pulses, fields, frequency, settings, t1, t2, initial_mz=1., pulse_shift_hz=0.):
        self.offset = frequency-settings.center
        delta = frequency+pulse_shift_hz-settings.rf
        self.tau = pulses[1].center_s-pulses[0].center_s
        self.t1,self.t2,self.initial = t1,t2,initial_mz
        self.xy,self.z = center_rotation(0j,initial_mz,fields[0],pulses[0].width_s,delta)
        # The receiver reference is on the mean Larmor carrier. RF phases in
        # that frame advance by (fW1 - fLarmor) × time at each pulse center.
        rf_phase = rect(1,tau*(settings.rf-settings.center)*self.tau)
        ref = fields[1]*rf_phase
        def at_ref(xy,z):
            return center_rotation(xy,z,ref,pulses[1].width_s,delta)
        xx,zx = at_ref(1+0j,0.); yy,zy=at_ref(1j,0.); zz,cz=at_ref(0j,1.)
        self.incoming = 1+(self.z-1)*exp(-self.tau/t1)
        self.passed = (xx-1j*yy)*.5*self.xy
        self.refocused = (xx+1j*yy)*.5*self.xy.conjugate()
        self.fid = zz*self.incoming
        self.base_z = cz*self.incoming
        self.z_mod = complex(zy,zx)*self.xy*exp(-self.tau/t2)*rect(1,tau*self.offset*self.tau)

    def components(self,t):
        if t<0:
            return 0j,0j,0j,1+(self.initial-1)*exp(-t/self.t1),0j
        decay=exp(-t/self.t2)
        if t<self.tau:
            return self.xy*decay*rect(1,tau*self.offset*t),0j,0j,1+(self.z-1)*exp(-t/self.t1),0j
        after=t-self.tau
        recovery=exp(-after/self.t1)
        return (self.passed*decay*rect(1,tau*self.offset*t),
                self.refocused*decay*rect(1,tau*self.offset*(t-2*self.tau)),
                self.fid*exp(-after/self.t2)*rect(1,tau*self.offset*after),
                1+(self.base_z-1)*recovery,self.z_mod*recovery)


def rf_pulses(base,te,drive):
    width=bounded(base.get('pulseWidthUs',500),50,1500,'RF pulse width (µs)')*1e-6
    return tuple(replace(p,drive_v=drive,width_s=width) for p in stage1.spin_echo_sequence(te/2).pulses)


def transmit_receive(base,coil,field,te,t1,t2,drive):
    models=[]
    for freq in (field.rf,field.center):
        feed,current,_=coil_design.bench_transfer(coil,freq)
        models.append(stage1.Model(turns=coil['turns'],winding_length_m=coil['length']/1000,
                                   feed_gain=feed,winding_gain=current,preamp_db=base.get('gain',60),
                                   lo_hz=field.lo,spin_t1_s=t1,spin_t2_s=t2))
    tx,rx=models
    pulses=rf_pulses(base,te,drive)
    fields=[]
    for p in pulses:
        w1,loss=stage1.w1_generator(p.center_s,pulses)
        feed=stage1.tr_transmit(stage1.attenuator(w1,loss),True,tx.feed_gain)
        fields.append(stage1.transmit_coil(feed,tx))
    _,v=stage1.tr_receive(0,stage1.receive_coil(1,rx),False)
    filtered=stage1.rf_lowpass(stage1.rf_preamp(v,rx.preamp_db),rx.rf_insertion_db)
    difference,_=stage1.real_mixer(stage1.Tone(filtered,field.center),stage1.w2_oscillator(field.lo))
    gain=difference.peak_v*rx.lf_gain*1e6 if abs(difference.hz)<=rx.lf_bandwidth_hz else 0j
    return pulses,fields,gain


def linewidth(axis,values):
    """Interpolate the first half-height crossing on either side of the maximum."""
    i=max(range(len(values)),key=values.__getitem__)
    peak=values[i]
    if peak<=1e-12:
        return None
    half=.5*peak
    sides=[]
    for step in (-1,1):
        j=i
        while 0<=j+step<len(values) and values[j+step]>half:
            j+=step
        k=j+step
        if not 0<=k<len(values):
            return None
        sides.append(axis[j]+(axis[k]-axis[j])*(half-values[j])/(values[k]-values[j]))
    return sides[1]-sides[0]


def experiment(body, *, sweep_only=False):
    base,controls,coil=body['base'],body.get('field',{}),body['coil']
    settings=Field.from_controls(controls,base)
    histogram={}
    offsets=settings.water(body['mask'])
    # 1-Hz isochromat bins on the spectroscopy page; retain physical bin centroid.
    for hz in offsets:
        if hz is not None:
            key=round(hz)
            total,n=histogram.get(key,(0.,0))
            histogram[key]=(total+hz,n+1)
    reference=bounded(base.get('referenceArea',548),1,2304,'Reference water area')
    samples=[(total/n,n/reference) for total,n in histogram.values()]
    t1=bounded(base.get('t1',1000),1,100000,'T1 (ms)')/1000
    t2=bounded(base.get('t2',50),1,2000,'T2 (ms)')/1000
    drive=bounded(base.get('rfDrive',1),0,5,'RF amplitude')
    te=bounded(controls.get('echoTimeMs',80),10,160,'Linewidth echo time (ms)')/1000
    # A 64 ms gate at complex 8 kS/s after ideal quadrature demodulation.
    count,rate=512,8000.
    receiver_opens=rf_pulses(base,te,drive)[-1].end_s+stage1.CONTROL_MARGIN_S
    left=max(te-.032,receiver_opens)
    times=[left+i/rate for i in range(count)]
    def measure(field,wave):
        pulses,fields,gain=transmit_receive(base,coil,field,te,t1,t2,drive)
        peak=0j
        values=[0j]*count if wave else []
        for offset,weight in samples:
            packet=PacketEcho(pulses,fields,field.center+offset,field,t1,t2)
            weight*=gain
            peak+=sum(packet.components(te)[:3])*weight
            if wave:
                voltage=sum(packet.components(left)[:3])*weight
                step=rect(exp(-1/(rate*t2)),tau*offset/rate)
                for i in range(count):
                    values[i]+=voltage
                    voltage*=step
        return abs(peak),values
    scan=[]
    if body.get('sweep'):
        spec=body['sweep']
        points=spec.get('count',41)
        if type(points) is not int or not 3<=points<=121:
            raise ValueError('RF sweep must contain 3–121 points.')
        center=bounded(spec.get('centerHz',settings.rf),3.15e6,3.45e6,'Sweep center (Hz)')
        span=bounded(spec.get('spanHz',6000),20,100000,'Sweep span (Hz)')
        for i in range(points):
            rf=bounded(center+span*(i/(points-1)-.5),3.15e6,3.45e6,'Sweep W1 (Hz)')
            scan.append([rf,measure(replace(settings,rf=rf),False)[0]])
    if sweep_only:
        return dict(echoUv=measure(settings,False)[0],sweep=scan)
    peak,echo=measure(settings,True)
    # Fourfold zero fill interpolates crossings; acquisition resolution stays 15.625 Hz.
    n=4*count
    spectrum=imaging_receiver.fft(echo+[0j]*(n-count))
    if_hz=settings.center-settings.lo
    freqs=[if_hz+(i-n//2)*rate/n for i in range(n)]
    mags=[abs(spectrum[(i+n//2)%n])/count for i in range(n)]
    if abs(if_hz)<=rate/2:
        raise ValueError('The 8 kHz linewidth band crosses DC. Move W2 farther from the Larmor frequency.')
    if if_hz<0:
        freqs=[-f for f in reversed(freqs)]
        mags.reverse()
    width=linewidth(freqs,mags)
    return dict(larmorHz=settings.center,ifHz=if_hz,echoUv=peak,timesMs=[t*1000 for t in times],
                echoIqUv=[[z.real,z.imag] for z in echo],spectrumHz=freqs,spectrumUv=mags,
                linewidthHz=width,linewidthPpm=width/settings.center*1e6 if width is not None else None,
                binHz=rate/count,windowMs=1000*count/rate,teMs=1000*te,sweep=scan,
                fieldOffsetsHz=offsets,shimCurrentA=[settings.shim_ax,settings.shim_az])


def water_packets(offsets, count=9):
    """Equal-water-mass bands of the measured spatial field values in one column."""
    seq=sorted(offsets)
    if not seq:
        return [(0.,1.)]*count
    bands=[]
    for j in range(count):
        lo,hi=j*len(seq), (j+1)*len(seq)
        total=sum(seq[i]*(min(hi,(i+1)*count)-max(lo,i*count)) for i in range(lo//count,(hi+count-1)//count))
        bands.append((total/len(seq),1/count))
    return bands
