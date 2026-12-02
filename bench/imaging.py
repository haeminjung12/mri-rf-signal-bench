"""Full-volume or slice-selective excitation and image reconstruction in lab coordinates.
Lengths in mm, time in ms, phase angles in radians. Ideal encoding with relaxation at TE.
"""
from cmath import exp as cexp, phase as complex_phase
from functools import lru_cache
from array import array
from base64 import b64encode
from dataclasses import replace
import sys
from math import atan2, degrees, ceil, cos, exp, floor, hypot, isfinite, pi, radians, sin, sqrt, tau

import coil_design
import gradient_drive
import imaging_receiver as digitizer
import imaging_repetitions as repetitions
import field_lab
import stage1

N = 32
FOV = 20.0
PROJECTION_STEP_DEG = 5
DX = FOV/N
GYRO = stage1.GAMMA_HZ_PER_T
CENTERS = tuple((i-(N-1)/2)*DX for i in range(N))
K = tuple((i-N//2)/(FOV/1000) for i in range(N))  # cycles/m


def dot(a,b):
    return sum(x*y for x,y in zip(a,b))


def cross(a,b):
    return (a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0])


def unit(v):
    length = sqrt(dot(v,v))
    return tuple(x/length for x in v)


def checked(settings,key,low,high):
    value = settings[key]
    if type(value) not in (int,float) or not isfinite(value) or not low <= value <= high:
        raise ValueError(f'{key} must be between {low} and {high}.')
    return value


def slice_basis(normal, previous):
    # Transport the in-plane axes by the shortest rotation of the slice normal.
    # At an exact reversal choose the previous u axis as the half-turn axis.
    old, u = previous or ((0.,1.,0.), (1.,0.,0.))
    if any(len(axis)!=3 or not all(isfinite(x) for x in axis) for axis in (old,u)):
        raise ValueError('Invalid slice frame.')
    if max(abs(dot(old,old)-1),abs(dot(u,u)-1),abs(dot(old,u)))>1e-6:
        raise ValueError('Invalid slice frame.')
    axis = cross(old,normal)
    cosine = dot(old,normal)
    if cosine > -1+1e-10:
        first = cross(axis,u)
        second = cross(axis,first)
        u = tuple(x+y+z/(1+cosine) for x,y,z in zip(u,first,second))
    v = unit(cross(u,normal))
    return cross(normal,v),v


def geometry(p,previous=None):
    width = checked(p,'width',.1,2)
    # Older clients submitted a slice gradient without an excitation selector.
    excitation = p.get('excitation','slice' if 'gy' in p else 'volume')
    if excitation == 'volume':
        return (0.,0.,0.),(0.,0.,0.),(0.,1.,0.),(1.,0.,0.),(0.,0.,1.),0.,BENCH_DEPTH_MM
    if excitation != 'slice':
        raise ValueError('Unknown excitation.')
    g = tuple(checked(p,'g'+a,-30,30) for a in 'xyz')
    durations = tuple(checked(p,'d'+a,.1,2) for a in 'xyz')
    if any(value and duration<width for value,duration in zip(g,durations)):
        raise ValueError('Each active slice gradient must cover the RF pulse.')
    strength = sqrt(dot(g,g))
    if strength<.01:
        raise ValueError('Set a nonzero slice-selection gradient.')
    normal = unit(g)
    u,v = slice_basis(normal,previous)
    # Hz/mm for a gradient specified in mT/m.
    hz_mm = GYRO*strength*1e-6
    offset = checked(p,'offsetHz',-20000,20000)/hz_mm
    thick = checked(p,'bandwidth',50,4000)/hz_mm
    return g,durations,normal,u,v,offset,thick


BENCH_DEPTH_MM = 10.0  # the hardware mask specifies only an X–Z cross section


@lru_cache(maxsize=12)
def display_water(mask):
    # One occupied input pixel nearest the center of each display tile. Even a
    # one-pixel water channel gets a representative when its tile contains water.
    sites=[]
    stride=4
    for z in range(0,48,stride):
        for x in range(0,48,stride):
            wet=[(i,j) for i in range(x,x+stride) for j in range(z,z+stride) if mask[j*48+i]=='1']
            if wet:
                i,j=min(wet,key=lambda ij:(ij[0]-x-1.5)**2+(ij[1]-z-1.5)**2)
                sites.extend([((i+.5)/48-.5)*FOV,y,(.5-(j+.5)/48)*FOV] for y in (-4,-2,0,2,4))
    return sites


def water_intervals(mask,origin,normal,lo,hi):
    """Occupied intervals of absolute slice depth on one ray through the phantom."""
    for center,slope,radius in zip(origin,normal,(FOV/2,BENCH_DEPTH_MM/2,FOV/2)):
        if abs(slope)<1e-14:
            if abs(center)>radius:
                return []
        else:
            first,last=sorted(((-radius-center)/slope,(radius-center)/slope))
            lo,hi=max(lo,first),min(hi,last)
    if hi<=lo:
        return []

    # Density changes only at source-pixel boundaries in X or Z.
    cuts={lo,hi}
    pitch=FOV/48
    for axis in (0,2):
        slope=normal[axis]
        if abs(slope)<1e-14:
            continue
        a,b=sorted((origin[axis]+slope*lo,origin[axis]+slope*hi))
        for j in range(max(1,floor((a+FOV/2)/pitch)+1),min(48,ceil((b+FOV/2)/pitch))):
            d=(j*pitch-FOV/2-origin[axis])/slope
            if lo<d<hi:
                cuts.add(d)
    cuts=sorted(cuts)
    water=[]
    for a,b in zip(cuts,cuts[1:]):
        mid=(a+b)/2
        x,z=origin[0]+mid*normal[0],origin[2]+mid*normal[2]
        ix,iz=floor((x/FOV+.5)*48),floor((.5-z/FOV)*48)
        if 0<=ix<48 and 0<=iz<48 and mask[iz*48+ix]=='1':
            if water and water[-1][1]==a:
                water[-1]=(water[-1][0],b)
            else:
                water.append((a,b))
    return water


@lru_cache(maxsize=12)
def sample_columns(mask,normal,u,v,offset,thick):
    if not isinstance(mask,str) or len(mask)!=48*48 or set(mask)-{'0','1'}:
        raise ValueError('A 48 × 48 hardware bench phantom is required.')
    sub=(-DX/3,0,DX/3)
    shifts=[tuple(du*x+dv*y for x,y in zip(u,v)) for du in sub for dv in sub]
    low,high=offset-thick/2,offset+thick/2
    section,profiles,slice_sites=[],[],{}
    for a in CENTERS:
        for b in CENTERS:
            center=tuple(a*x+b*y for x,y in zip(u,v))
            segments={}
            tile=(len(section)//N//3,len(section)%N//3)
            for shift in shifts:
                origin=tuple(c+d for c,d in zip(center,shift))
                for left,right in water_intervals(mask,origin,normal,low,high):
                    middle=(left+right)/2
                    key=(middle-offset,right-left)
                    segments[key]=segments.get(key,0)+1
                    if tile not in slice_sites:
                        slice_sites[tile]=[x+middle*y for x,y in zip(origin,normal)]
            water_length=sum(width*count for (_,width),count in segments.items())
            section.append(water_length/(len(shifts)*BENCH_DEPTH_MM))
            profiles.append(tuple((middle,width,width*count/water_length)
                                  for (middle,width),count in segments.items()))
    cloud=list(display_water(mask))
    covered=set()
    for pos in cloud:
        if abs(dot(pos,normal)-offset)<=thick/2:
            covered.add(tuple(floor((dot(pos,axis)+FOV/2)/DX)//3 for axis in (u,v)))
    cloud.extend(site for tile,site in slice_sites.items() if tile not in covered)
    return section,cloud,profiles


def sample_volume(mask,normal,u,v,offset,thick):
    section,cloud,_=sample_columns(mask,normal,u,v,offset,thick)
    return section,cloud


def depth_coherence(profile,q):
    """Mean phase relative to the slab center for a column's water-depth distribution."""
    scale=pi*q/1000
    total=0j
    for center,width,fraction in profile:
        arg=scale*width
        attenuation=sin(arg)/arg if arg else 1.
        total+=fraction*attenuation*cexp(2j*scale*center)
    return total


# Stage 1 uses Mx+iMy and positive precession under a positive field.
@lru_cache(maxsize=24)
def fourier(k,centers):
    return tuple(tuple(cexp(1j*tau*q*x/1000) for x in centers) for q in k)


FOURIER=fourier(K,CENTERS)


def forward(line,k=K):
    # The simulated source has a finite 32-cell spatial bandwidth.
    return [dot(row,line) if abs(q)<=.5e3/DX+1e-6 else 0j
            for q,row in zip(k,fourier(k,CENTERS))]


def inverse(samples,k=K,centers=CENTERS):
    scale=(k[1]-k[0])*DX/1000
    return [sum(z.conjugate()*s for z,s in zip(column,samples))*scale
            for column in zip(*fourier(k,centers))]


def projection_bins(image,angle):
    s,c=sin(radians(angle)),cos(radians(angle))
    bins=[0.]*N
    for a,x in enumerate(CENTERS):
        for b,z in enumerate(CENTERS):
            index=(x*s+z*c)/DX+(N-1)/2
            j=floor(index)
            for i,w in ((j,1-(index-j)),(j+1,index-j)):
                if 0<=i<N:bins[i]+=w*image[a*N+b]
    return bins


def interpolate_detector(values,index):
    if index < -1e-8 or index > len(values)-1+1e-8:
        return 0.
    index=min(len(values)-1,max(0.,index))
    lower=floor(index)
    fraction=index-lower
    return (1-fraction)*values[lower]+fraction*values[min(lower+1,len(values)-1)]


def magnitude_projection(line,delta_k):
    count=len(line)
    pixel=1000/(delta_k*count)
    centers=tuple((i-(count-1)/2)*pixel for i in range(count))
    grid=tuple((i-count//2)*delta_k for i in range(count))
    return [abs(value) for value in inverse(line,grid,centers)],pixel


def sinogram_profiles(records,strengths,bw):
    # Use magnitude on each shot's native detector before resampling. All
    # sinogram rows share the image's physical millimeter coordinates.
    grouped={}
    for angle,line in sorted(records.items()):
        if angle==-1:continue  # Unencoded reference carries no spatial information.
        profile,pixel=magnitude_projection(line,GYRO*strengths[angle]*1e-6/bw)
        canonical=round(angle%180,8)%180
        direction=-1 if angle>=180 else 1
        row=[interpolate_detector(profile,direction*x/pixel+(len(line)-1)/2) for x in CENTERS]
        grouped.setdefault(canonical,[]).append(row)
    return [[angle,[sum(column)/len(rows) for column in zip(*rows)]]
            for angle,rows in sorted(grouped.items())]


def backproject(profiles):
    """Hamming-windowed ramp filtering of the displayed magnitude sinogram."""
    out=[0.]*(N*N)
    filter_size=2*N
    ramp=[]
    for i in range(filter_size):
        frequency=min(i,filter_size-i)/filter_size  # cycles per detector bin
        ramp.append(frequency*(.54+.46*cos(tau*frequency)))
    # Angular quadrature also supports nonuniform, manually acquired directions.
    for i,(angle,profile) in enumerate(profiles):
        prev=profiles[i-1][0] if i else profiles[-1][0]-180
        nxt=profiles[i+1][0] if i+1<len(profiles) else profiles[0][0]+180
        weight=radians(nxt-prev)/2
        spectrum=digitizer.fft(profile+[0.]*N)
        filtered=[z.real/filter_size for z in digitizer.fft(
            [gain*z.conjugate() for z,gain in zip(spectrum,ramp)])[:N]]
        s,c=sin(radians(angle)),cos(radians(angle))
        for a,x in enumerate(CENTERS):
            for b,z in enumerate(CENTERS):
                index=(x*s+z*c)/DX+(N-1)/2
                out[a*N+b]+=weight*interpolate_detector(filtered,index)
    return [abs(value) for value in out]


def cartesian_line(image,step,k=K):
    """Encode u at a fixed signed k index, then traverse the readout axis v."""
    weights = FOURIER[step + N//2]
    encoded = [sum(weights[a] * image[a*N+b] for a in range(N)) for b in range(N)]
    return forward(encoded,k)


def cartesian_reconstruction(records,k,centers):
    """Inverse centered 2D Fourier transform of acquired rows with zero filling."""
    rows = [[0j]*len(centers) for _ in range(N)]
    for step, samples in records.items():
        rows[step + N//2] = inverse(samples,k,centers)
    columns = [inverse(column) for column in zip(*rows)]
    return [abs(col[a]) for a in range(N) for col in columns]


def trapezoid(lane,start,hold,ramp,peak):
    """Program a gradient in ms and mT/m. A fifth value is a segment's end level."""
    flat=start+ramp
    events=[]
    if ramp:events.append([lane,start,flat,0.,peak])
    if hold:events.append([lane,flat,flat+hold,peak])
    if ramp:events.append([lane,flat+hold,flat+hold+ramp,peak,0.])
    return events


def sequence(p,g,durations,read_dir,te):
    width=p['width']
    ref_half=p.get('refWidth',.5)/2
    bandwidth=checked(p,'receiverBw',4,32)  # total complex sampling bandwidth, kHz
    requested=checked(p,'readMs',.5,16)
    count=round(requested*bandwidth)
    # Program the physical gate at 1 MS/s. Round the number of retained bins
    # independently so that changing receiver bandwidth does not shift Tacq.
    read_ms=round((requested if 'rampMs' in p else count/bandwidth)*1000)/1000
    count=round(read_ms*bandwidth)
    center,ref,echo=1.,1+te/2,1+te
    start=echo-(count//2)*read_ms/count
    ramp=checked(p,'rampMs',0,1) if 'rampMs' in p else 0.
    # Use the readout strength for both class lobes. The short hold compensates
    # the ramp's triangular area. A sub-ramp-length dephaser becomes triangular.
    pre_hold=max(0.,echo-start-ramp/2) if 'rampMs' in p else .6
    pre_ms=pre_hold+2*ramp
    selective=any(g)
    prep_start=start-ramp-pre_ms if selective else (center+width/2+ref-ref_half-pre_ms)/2
    if (prep_start<center+width/2 or start-ramp-(pre_ms if selective else 0)<ref+ref_half
            or max((d for d,a in zip(durations,g) if a),default=0)+center>ref-ref_half):
        raise ValueError('Increase TE or shorten the acquisition time, gradient ramps or RF pulse.')
    if 'resolutionMm' in p:
        resolution=checked(p,'resolutionMm',.01,500)
        # Δf = 1/Tacq, and Δf/Δx = γ̄ G. Tacq is the actual programmed gate.
        read_g=1e9/(GYRO*read_ms*resolution)
        if read_g>40:
            raise ValueError('The requested resolution needs over 40 mT/m. Increase the acquisition time or pixel size.')
    else:
        read_g=checked(p,'readG',0,40)
    events=[['RF',center-width/2,center+width/2,p['drive']],['RF',ref-ref_half,ref+ref_half,p.get('refDrive',1.)],
            ['ADC',start,start+read_ms,1.]]
    for axis,a,d,r in zip('xyz',g,durations,read_dir):
        lane='G'+axis
        if a:
            events.append([lane,center-d/2,center+d/2,a])
            events.append([lane,center+d/2,center+d,-a])  # rewind post-excitation half-area
            # Both ideal RF passbands select the same slab. The symmetric
            # gradient around the 180° pulse has zero net refocused area.
            events.append([lane,ref-ref_half,ref+ref_half,a])
        if r and read_g:
            # A pre-180 lobe acquires the opposite effective sign at refocusing.
            sign=-1 if selective else 1
            # Balance the rise plus the part of the ADC plateau preceding TE.
            pre_peak=sign*r*read_g*(echo-start+ramp/2)/(pre_hold+ramp)
            events.extend(trapezoid(lane,prep_start,pre_hold,ramp,pre_peak))
            events.extend(trapezoid(lane,start-ramp,read_ms,ramp,r*read_g))
    return events,start,read_ms,read_g,prep_start


def signal_path(p,base,coil,static=None):
    """RF pulse fields and receiver gain in µV per unit net transverse magnetization."""
    tx_hz=static.rf if static else stage1.RF_HZ
    rx_hz=static.center if static else stage1.RF_HZ
    feed,current,_=coil_design.bench_transfer(coil,tx_hz)
    model=stage1.Model(turns=coil['turns'],winding_length_m=coil['length']/1000,
                       feed_gain=feed,winding_gain=current,lo_hz=static.lo if static else checked(base,'lo',3150,3250)*1000,
                       pickup_winding_gain=coil_design.bench_transfer(coil,rx_hz)[1] if static else None,
                       preamp_db=checked(base,'gain',0,60))
    excitation,refocus=stage1.spin_echo_sequence(base['te']/2000).pulses
    pulses=(replace(excitation,width_s=p['width']/1000,drive_v=checked(p,'drive',0,5),
                    phase_deg=checked(p,'phase',-180,180)),
            replace(refocus,width_s=p.get('refWidth',.5)/1000,drive_v=p.get('refDrive',1.)))
    fields={}
    for pulse in pulses:
        w1,loss=stage1.w1_generator(pulse.center_s,pulses)
        port=stage1.tr_transmit(stage1.attenuator(w1,loss),True,feed)
        fields[pulse.center_s]=stage1.transmit_coil(port,model)
    _,rx=stage1.tr_receive(0,stage1.receive_coil(1,model),False)
    filtered=stage1.rf_lowpass(stage1.rf_preamp(rx,model.preamp_db),model.rf_insertion_db)
    tones=stage1.real_mixer(stage1.Tone(filtered,rx_hz),stage1.w2_oscillator(model.lo_hz))
    # Per-unit-Mxy gain of the surviving IF tone at the LF output.
    difference=tones[0]
    rx_envelope=difference.peak_v*model.lf_gain if abs(difference.hz)<=model.lf_bandwidth_hz else 0j
    return pulses,fields,rx_envelope*1e6


def gradient_frame(events,time,ref):
    levels=[0.]*3
    k=[0.]*3
    for event in events:
        lane,start,end,level=event[:4]
        if lane not in ('Gx','Gy','Gz'):continue
        i='xyz'.index(lane[1])
        slope=(event[4]-level)/(end-start) if len(event)>4 else 0.
        if start<=time<end:levels[i]+=level+slope*(time-start)
        def area(left,right):
            a,b=max(start,left),min(end,right)
            return (b-a)*(level+slope*((a+b)/2-start)) if b>a else 0.
        pre=area(1.,min(time,ref))
        post=area(ref,time)
        k[i]+=GYRO*1e-6*(pre if time<ref else post-pre)
    return levels,k


def shot_events(p,g,durations,u,v,te,index,cartesian,bench_gx):
    angle=0 if cartesian else radians(index)
    read_dir=tuple(x*sin(angle)+z*cos(angle) for x,z in zip(u,v))
    events,start,read_ms,read_g,prep_start=sequence(p,g,durations,read_dir,te)
    if bench_gx and (cartesian or read_g):
        lobe_start=1+te/2+p.get('refWidth',.5)/2+.25
        if lobe_start+1>start-p.get('rampMs',0):
            raise ValueError('The bench X lobe overlaps the readout. Shorten the readout or increase TE.')
        events.append(['Gx',lobe_start,lobe_start+1,bench_gx])
    phase_info={}
    if cartesian:
        ramp=p.get('rampMs',0)
        phase_hold=max(0.,1+te-start-ramp/2) if 'rampMs' in p else .6
        phase_ms=phase_hold+2*ramp
        phase_start=min(1+te/2+p.get('refWidth',.5)/2+.1,start-ramp-phase_ms) if any(g) else prep_start
        k_phase=K[index+N//2]
        area=k_phase/(GYRO*1e-6)*(1 if any(g) else -1)
        for axis,component in zip('xyz',u):
            if component and area:
                events.extend(trapezoid('G'+axis,phase_start,phase_hold,ramp,component*area/(phase_hold+ramp)))
        phase_info=dict(kPhase=k_phase,phaseArea=area,phaseStart=phase_start,phaseMs=phase_ms)
    return events,start,read_ms,read_g,read_dir,phase_info


def valid_index(index,cartesian):
    if cartesian:
        return type(index) is int and -N//2<=index<N//2
    return type(index) in (int,float) and 0<=index<360


def unpack_records(raw,mode,count):
    out={}
    if not isinstance(raw,list) or len(raw)>(4096 if mode=='projection' else N):
        raise ValueError('Invalid acquisition list.')
    for index,values in raw:
        if not valid_index(index,mode=='phaseEncoding') and not (mode=='projection' and index==-1):
            raise ValueError('Invalid acquisition index.')
        if len(values)!=count:raise ValueError('Invalid echo length.')
        line=[complex(*v) for v in values]
        if not all(isfinite(z.real) and isfinite(z.imag) for z in line):raise ValueError('Invalid echo.')
        out[index]=line
    return out


def pairs(line):
    return [[v.real,v.imag] for v in line]


def experiment(body):
    p,base,mode=body['spatial'],body['base'],body['mode']
    if mode not in ('projection','phaseEncoding'):raise ValueError('Unknown imaging mode.')
    te=checked(p,'teMs',6,200) if 'teMs' in p else checked(base,'te',6,200)
    base=dict(base,te=te)
    legacy_ref_drive=checked(base,'rfDrive',0,5) if 'rfDrive' in base else 1.
    p=dict(p,refWidth=checked(p,'refWidth',.1,2) if 'refWidth' in p else .5,
           refDrive=checked(p,'refDrive',0,5) if 'refDrive' in p else legacy_ref_drive)
    tr=checked(p,'trMs',22,5000) if 'trMs' in p else checked(base,'tr',22,5000)
    t1=checked(base,'t1',1,100000) if 't1' in base else 1000.
    checked(base,'t2',20,150)
    g,durations,normal,u,v,offset,thick=geometry(p,body.get('sliceFrame'))
    bench_gx=checked(base,'gx',-1,1)
    static=field_lab.Field.from_controls(body['field'],base) if body.get('field') is not None else None
    if static and any(g):
        # The nominal selected plane follows the RF carrier relative to B0.
        # offsetHz is the programmed frequency offset of the slice pulses.
        offset+=(static.rf-static.center)/(GYRO*1e-6*hypot(*g))
        static=replace(static,rf=static.rf+p['offsetHz'])
    section,cloud,depth_profiles=sample_columns(body['mask'],normal,u,v,offset,thick)
    pulses,fields,receiver=signal_path(p,base,body['coil'],static)
    index=body['index']
    cartesian=mode=='phaseEncoding'
    allowed=range(-N//2,N//2) if cartesian else range(180)
    vector=body.get('readVector')
    drive=gradient_drive.GradientDrive(p.get('gradientDrive'))
    shim_volts={a:body['field'].get('shim'+a.upper()+'v',0.) for a in 'xz'} if static else {}
    can_test=not cartesian and not any(g)
    if drive.fixed is not None:
        if not can_test:raise ValueError('Use the fixed AD2 voltage test in class projection imaging.')
        if body['action']=='series':raise ValueError('Acquire one projection for the fixed AD2 voltage test.')
        vector=[drive.fixed[0],0.,drive.fixed[1]]
        p.pop('resolutionMm',None)
    if vector is not None and not cartesian:
        if len(vector)!=3 or any(type(x) not in (int,float) or not isfinite(x) for x in vector):
            raise ValueError('Enter three finite readout components.')
        strength=hypot(*vector)
        if abs(dot(vector,normal))>max(1,strength)*1e-7:
            raise ValueError('Readout must lie in the slice. Adjust the components so G · n = 0.')
        if strength>40+1e-9:
            raise ValueError('Set a readout magnitude between 0 and 40 mT/m.')
        p=dict(p,readG=min(40,strength))
        if strength:
            index=round(degrees(atan2(dot(vector,u),dot(vector,v)))%360,8)%360
    if not valid_index(index,cartesian):raise ValueError('Acquisition index outside range.')
    def shot(step):
        requested,start,read_ms,read_g,direction,info=shot_events(p,g,durations,u,v,te,step,cartesian,bench_gx)
        events,peaks=drive.program(requested,shim_volts)
        field,_=gradient_frame(events,start,1+te/2)
        strength=hypot(*field)
        actual_dir=tuple(a/strength for a in field) if strength else direction
        info['gradientDrive']=drive.report(field,peaks,can_test,shim_volts)
        return events,start,read_ms,strength,actual_dir,info
    events,start,read_ms,read_g,read_dir,phase_info=shot(index)
    if max(event[2] for event in events)>1+tr-p['width']/2:
        raise ValueError('Increase TR to finish the ADC gate and gradient ramps before the next RF pulse.')
    bw=p['receiverBw']
    count=round(read_ms*bw)
    bw=count/read_ms  # actual complex bandwidth after quantizing the physical gate
    delta_k=GYRO*read_g*1e-6/bw
    reference=read_g==0
    if cartesian and reference:
        raise ValueError('Phase encoding requires a nonzero readout gradient.')
    read_fov=None if reference else 1000/delta_k
    k=() if reference else tuple((i-count//2)*delta_k for i in range(count))
    read_centers=() if reference else tuple(((i+.5)/count-.5)*read_fov for i in range(count))
    records=unpack_records(body.get('records',[]),mode,count)
    strengths={}
    if not cartesian:
        stored=dict(body.get('readStrengths',[]))
        for i in records:
            strength=checked(stored,i,0,40) if i in stored else (0 if i==-1 else read_g)
            if (i==-1)!=(strength==0):
                raise ValueError('Stored projection requires its readout gradient strength.')
            strengths[i]=strength
    ref=1+te/2
    factor=48**2/(checked(base,'referenceArea',1,48**2)*N*N)
    occupied=[i for i,m in enumerate(section) if m]
    # The slab integral supplies the occupied weight of each in-plane voxel.
    # The same voxel-center gradient model drives every vector and every sample.
    positions=[tuple(CENTERS[i//N]*a+CENTERS[i%N]*b+offset*c for a,b,c in zip(u,v,normal))
               for i in occupied]
    weights=[section[i]*factor for i in occupied]
    @lru_cache(maxsize=32)
    def depth_weights(q):
        if abs(q)<1e-10:
            return weights
        # A column inherits the average water-depth profile of its 3 × 3 rays.
        # Many columns share the same profile in homogeneous tissue.
        coherence={}
        result=[]
        for site,weight in zip(occupied,weights):
            profile=depth_profiles[site]
            if profile not in coherence:
                coherence[profile]=depth_coherence(profile,q)
            result.append(weight*coherence[profile])
        return result

    def cell_sinc(q):
        arg=pi*q*DX/1000
        return sin(arg)/arg if arg else 1.

    def local_vectors(moment,k3):
        ku,kv=dot(k3,u),dot(k3,v)
        along_u=[cexp(1j*tau*ku*x/1000) for x in CENTERS]
        along_v=[cexp(1j*tau*kv*x/1000) for x in CENTERS]
        # Each cell represents a finite rectangular area, including for readouts
        # beyond its native Nyquist limit.
        base_m=moment*cell_sinc(ku)*cell_sinc(kv)*cexp(1j*tau*dot(k3,normal)*offset/1000)
        return [base_m*w*along_u[i//N]*along_v[i%N] for w,i in zip(depth_weights(dot(k3,normal)),occupied)]

    adc_times=[round(start+i/bw,9) for i in range(count)]
    subdivisions=ceil(512/count)
    raw_count=round(read_ms*digitizer.SAMPLE_RATE_HZ/1000)
    raw_times=[start+i*1000/digitizer.SAMPLE_RATE_HZ for i in range(raw_count)]
    lo=1-min(tr,60)/24
    next_rf=pulses[0].start_s*1000+1+tr
    edges={round(t,9) for e in events for t in e[1:3]}
    # Resolve pulses and short ADC events, then compress the long recovery.
    fine_end=min(next_rf,start+read_ms+2)
    fine_step=max(.08,(fine_end-lo)/300)
    frame_times={round(lo+(fine_end-lo)*i/ceil((fine_end-lo)/fine_step),9)
                 for i in range(ceil((fine_end-lo)/fine_step)+1)}
    recovery_steps=max(1,min(96,ceil((next_rf-fine_end)/.08)))
    frame_times.update(round(fine_end+(next_rf-fine_end)*i/recovery_steps,9) for i in range(recovery_steps+1))
    frame_times=sorted(frame_times|set(adc_times)|{1,ref,round(next_rf,9),round(lo,9)}|edges)
    pulse_fields=[fields[pulse.center_s] for pulse in pulses]
    cos_tip,cos_ref=[stage1.rotate_packet(0j,1.,field,pulse.width_s)[1]
                     for pulse,field in zip(pulses,pulse_fields)]
    train=repetitions.Repetitions(p,body.get('acquisitionHistory'),tr,te,t1,cos_tip,cos_ref)
    def model(mz):
        return stage1.TwoPulseEcho(pulses,pulse_fields,t1/1000,base['t2']/1000,initial_mz=mz)

    if static:
        # Sample the static magnet field at each occupied voxel's water-depth
        # centroid. Finite in-plane and depth apertures still encode gradients.
        def water_centroid(site,pos):
            shift=sum(center*fraction for center,width,fraction in depth_profiles[site])
            return tuple(x+shift*axis for x,axis in zip(pos,normal))
        centroids=[water_centroid(i,pos) for i,pos in zip(occupied,positions)]
        site_frequencies=[static.center+static.offset_hz(pos[0],pos[2]) for pos in centroids]
        slice_shifts=[GYRO*1e-6*dot(g,pos) for pos in centroids]
        @lru_cache(maxsize=4)
        def field_packets(mz):
            return [field_lab.PacketEcho(pulses,pulse_fields,hz,static,t1/1000,base['t2']/1000,mz,shift)
                    for hz,shift in zip(site_frequencies,slice_shifts)]
        if occupied:
            # Apply the same ideal inter-shot spoiling assumption to the
            # spatial mean of the local (off-resonance) RF rotation factors.
            reset=field_packets(0.)
            unit=field_packets(1.)
            recover=exp(-(tr/1000-te/2000)/(t1/1000))
            after_zero=sum(w*z.base_z for w,z in zip(weights,reset))/sum(weights)
            after_one=sum(w*z.base_z for w,z in zip(weights,unit))/sum(weights)
            train.set_transition(1+(after_zero-1)*recover,(after_one-after_zero)*recover)
        def resolved_moments(t,k,pre):
            bank=[packet.components((t-1)/1000) for packet in selected_packets]
            rows=list(zip(*bank)) if bank else [()]*5
            phase=local_vectors(1.,k)
            if t<ref:
                return [a*b for a,b in zip(phase,rows[0])],[a*b for a,b in zip(weights,rows[3])]
            xy=[a*b for a,b in zip(phase,rows[1])]
            for amp,multiple in ((rows[0],2),(rows[2],1)):
                path=[a+multiple*b for a,b in zip(k,pre)]
                xy=[z+a*b for z,a,b in zip(xy,local_vectors(1.,path),amp)]
            mz=[w*z+(a*b).imag for w,z,a,b in zip(weights,rows[3],local_vectors(1.,pre),rows[4])]
            return xy,mz

    def spatial_moments(t,k,pre):
        if static:
            return resolved_moments(t,k,pre)
        direct,echo,fid,z,z_mod=moments[t]
        if t<ref:
            return local_vectors(direct,k),[z*w for w in weights]
        # k follows the refocused path (post − pre). Other coherences
        # acquire post + pre or post alone under the same applied gradients.
        xy=local_vectors(echo,k)
        for amplitude,multiple in ((direct,2),(fid,1)):
            if abs(amplitude)>1e-15:
                path=[a+multiple*b for a,b in zip(k,pre)]
                xy=[a+b for a,b in zip(xy,local_vectors(amplitude,path))]
        mz=[z*w for w in weights]
        if abs(z_mod)>1e-15:
            mz=[a+b.imag for a,b in zip(mz,local_vectors(z_mod,pre))]
        return xy,mz

    def pre_moment(lanes):
        return [-a for a in gradient_frame(lanes,ref,ref)[1]]

    def readout_path(k0,k_step,field_amplitudes=None):
        """Sum the finite voxels exactly along one constant-gradient coherence path.

        Each site's phase increments uniformly at the raw ADC tick rate.
        Sites at the same projected frequency share a complex oscillator.
        The rectangular voxel aperture varies continuously during readout.
        """
        groups={}
        for j,(pos,weight) in enumerate(zip(positions,depth_weights(dot(k0,normal)))):
            increment=tau*dot(k_step,pos)/1000
            if field_amplitudes is not None:
                increment+=tau*(site_frequencies[j]-static.center)/digitizer.SAMPLE_RATE_HZ
                weight*=field_amplitudes[j]
            initial=cexp(1j*tau*dot(k0,pos)/1000)*weight
            groups[increment]=groups.get(increment,0j)+initial
        summed=[0j]*raw_count
        for increment,amplitude in groups.items():
            step=cexp(1j*increment)
            for i in range(raw_count):
                summed[i]+=amplitude
                amplitude*=step
        ku,kv=dot(k0,u),dot(k0,v)
        du,dv=dot(k_step,u),dot(k_step,v)
        return [value*cell_sinc(ku+i*du)*cell_sinc(kv+i*dv) for i,value in enumerate(summed)]

    if_hz=static.center-static.lo if static else stage1.RF_HZ-base['lo']*1000
    start_s=(start-1)/1000
    # The same RF/relaxation terms apply to each shot's distinct gradient history.
    @lru_cache(maxsize=4)
    def raw_moments(mz):
        echo_model=model(mz)
        return [echo_model.components(round((t-1)/1000,12))[:3] for t in raw_times]

    def acquire(shot_lanes,group,inspect=False):
        mean_mz,last_mz,_=train.trajectory(group)
        if static:
            at_start=[packet.components((start-1)/1000)[:3] for packet in field_packets(mean_mz)]
            paths=list(zip(*at_start)) if at_start else [()]*3
            decay=[exp(-i/(digitizer.SAMPLE_RATE_HZ*base['t2']/1000)) for i in range(raw_count)]
        else:
            components=raw_moments(mean_mz)
        pre=pre_moment(shot_lanes)
        level,k0=gradient_frame(shot_lanes,start,ref)
        k_step=[g*GYRO*1e-3/digitizer.SAMPLE_RATE_HZ for g in level]
        net=[0j]*raw_count
        for j,multiple in enumerate((2,0,1)):  # direct, refocused, FID
            initial=[a+multiple*b for a,b in zip(k0,pre)]
            if static:
                if any(abs(z)>1e-15 for z in paths[j]):
                    path=readout_path(initial,k_step,paths[j])
                    for i,value in enumerate(path):
                        net[i]+=value*decay[i]
                continue
            if max(abs(c[j]) for c in components)<1e-15:
                continue
            path=readout_path([a+multiple*b for a,b in zip(k0,pre)],k_step)
            for i,z in enumerate(path):
                net[i]+=components[i][j]*z
        raw=digitizer.sample_if(net,receiver,if_hz,start_s)
        repetitions.add_adc_noise(raw,group)
        bins,spectrum=digitizer.extract_band(raw,if_hz,start_s,count,inspect)
        line=digitizer.baseband_samples(bins,count)
        if not inspect:
            return line
        curve=digitizer.baseband_samples(bins,count*subdivisions)
        curve[::subdivisions]=line
        curve.append(line[0])  # periodic Fourier interpolation at the gate's far boundary
        acquisition=dict(sampleRateHz=digitizer.SAMPLE_RATE_HZ,startMs=start,phaseOriginMs=1.,
                         ifHz=if_hz,bandwidthHz=bw*1000,rawUv=raw,spectrumUv=spectrum,
                         binHz=digitizer.SAMPLE_RATE_HZ/raw_count,
                         passbandHz=[abs(if_hz)-bw*500,abs(if_hz)+bw*500])
        acquisition.update(repetitions.spectral_snr(spectrum,bins,acquisition['sampleRateHz'],acquisition['binHz']))
        acquisition.update(averages=group['count'],trMs=tr,firstShot=group['shot']+1,lastInitialMz=last_mz)
        return line,curve,acquisition
    action=body['action']
    indices={'inspect':(), 'acquire':(index,), 'series':(index,) if reference else allowed if cartesian else range(0,180,PROJECTION_STEP_DEG)}.get(action)
    if indices is None:raise ValueError('Unknown acquisition.')
    selected=None
    for i in indices:
        key=-1 if reference else i
        group=train.advance(key)
        if i==index:
            selected=acquire(events,group,True)
            records[key]=selected[0]
        else:
            records[key]=acquire(shot(i)[0],group)
        if not cartesian:strengths[key]=read_g
    record_key=-1 if reference else index
    recorded=record_key in records and (cartesian or abs(strengths[record_key]-read_g)<1e-8)
    group=train.entries.get(record_key,train.group()) if recorded else train.group()
    if selected is None:
        selected=acquire(events,group,True)
    preview,echo_curve,receiver_acquisition=selected
    echo=records[record_key] if recorded else preview
    # The vector playhead follows the final individual shot contributing to
    # this ADC average. The archive carries its group's original population.
    echo_model=model(receiver_acquisition['lastInitialMz'])
    moments={t:echo_model.components(round((t-1)/1000,12)) for t in frame_times}
    if static:selected_packets=field_packets(receiver_acquisition['lastInitialMz'])
    frames=[]
    packed=array('f')
    packed_z=array('f')
    pre=pre_moment(events)
    for t in frame_times:
        levels,k3=gradient_frame(events,t,ref)
        local,local_z=spatial_moments(t,k3,pre)
        net=sum(local)
        for z in local:packed.extend((z.real,z.imag))
        packed_z.extend(local_z)
        longitudinal=sum(local_z)/sum(weights) if weights else moments[t][3]
        frames.append([t,*levels,*k3,net.real,net.imag,longitudinal])
    if sys.byteorder!='little':
        packed.byteswap()
        packed_z.byteswap()
    spin=dict(initialMz=receiver_acquisition['lastInitialMz'],gamma=GYRO,times=frame_times,frames=frames,sites=occupied,
              positions=positions,weights=weights,
              vectors=b64encode(packed.tobytes()).decode(),zVectors=b64encode(packed_z.tobytes()).decode(),
              receiver=[receiver.real,receiver.imag],
              adcTimes=adc_times,end=next_rf)
    if static:spin['staticFieldUt']=[(v-static.center)*1e6/GYRO for v in site_frequencies]
    if any(g) and static:
        # The physical water cloud contains both excited and unexcited sites.
        # Use a point Bloch state here; the receiver uses finite voxel integrals.
        models=[]
        cloud_offsets=[]
        for pos in cloud:
            hz=static.offset_hz(pos[0],pos[2])
            cloud_offsets.append(hz*1e6/GYRO)
            packet=None
            if abs(dot(normal,pos)-offset)<=thick/2:
                packet=field_lab.PacketEcho(pulses,pulse_fields,static.center+hz,static,t1/1000,
                                            base['t2']/1000,spin['initialMz'],GYRO*1e-6*dot(g,pos))
            models.append((packet,cexp(1j*tau*dot(pre,pos)/1000)))
        values=array('f')
        for frame in frames:
            t=frame[0]
            point_k=frame[4:7]
            for pos,(packet,pre_phase) in zip(cloud,models):
                if packet is None:
                    values.extend((0.,0.,1.))
                    continue
                direct,e,fid,z,zmod=packet.components((t-1)/1000)
                phase=cexp(1j*tau*dot(point_k,pos)/1000)
                xy=direct*phase if t<ref else (e+(direct*pre_phase+fid)*pre_phase)*phase
                values.extend((xy.real,xy.imag,z+(zmod*pre_phase).imag))
        if sys.byteorder!='little':values.byteswap()
        spin['fieldSliceMap']=dict(staticFieldUt=cloud_offsets,vectors=b64encode(values.tobytes()).decode())
    if any(g) and not static:
        # The map shows point ensembles in the water volume. Each uses the
        # same RF/relaxation components as the in-plane voxel integrals.
        spin['sliceMap']=dict(initialMz=spin['initialMz'],ref=ref,pre=pre,components=[
            [d.real,d.imag,e.real,e.imag,f.real,f.imag,z,zm.real,zm.imag]
            for d,e,f,z,zm in (moments[t] for t in frame_times)])
    events.extend([[e[0],e[1]+tr,e[2]+tr,*e[3:]] for e in events if e[2]<=ref-p['refWidth']/2])
    if cartesian:
        reconstruction = cartesian_reconstruction(records,k,read_centers)
        profiles,projection = [],[]
    else:
        profiles=sinogram_profiles(records,strengths,bw)
        reconstruction=backproject(profiles)
        projection=[] if reference else magnitude_projection(echo,delta_k)[0]
    # Reference white is a full-depth water voxel at nominal receive gain.
    # Keep the display window fixed when either the gain or the slab changes.
    white_level=10*10**(59/20)*(48**2/base['referenceArea'])/(N*N)
    return dict(acquisitionHistory=train.saved(),teMs=te,trMs=tr,excitation='slice' if any(g) else 'volume',index=index,readStrengths=sorted(strengths.items()),recorded=recorded,n=N,fov=FOV,whiteLevel=white_level,section=section,cloud=cloud,normal=normal,u=u,v=v,offset=offset,
                thickness=thick,readDir=read_dir,events=events,start=start,readMs=read_ms,readG=read_g,
                profiles=profiles,projectionStepDeg=PROJECTION_STEP_DEG,receiverAcquisition=receiver_acquisition,echo=pairs(echo),echoCurve=pairs(echo_curve),projection=projection,recon=reconstruction,
                records=[[i,pairs(line)] for i,line in sorted(records.items())], reference=reference,k=k,spin=spin,
                readCount=count,readFov=read_fov,readPixel=None if reference else read_fov/count,**phase_info)
