"""Lab 7 linear gradient drive, with signed independent X and Z calibrations."""
from math import isfinite


GAIN = 11.
LOAD_OHM = 4.  # 2 Ω coil in series with a 2 Ω resistor, Lab 7 prelab
COIL_MTM_PER_A = 5.  # 0.5 G/cm per ampere
NOMINAL_PER_V = COIL_MTM_PER_A * GAIN / LOAD_OHM
AD2_LIMIT_V = 5.


def number(value,label):
    if type(value) not in (int,float) or not isfinite(value):
        raise ValueError(f'Enter a finite {label}.')
    return value


def from_voltage(command_v,mtm_per_volt=NOMINAL_PER_V):
    """Linear amplifier estimate and field from an actual AD2 command voltage."""
    v=number(command_v,'AD2 voltage')
    if abs(v)>AD2_LIMIT_V+1e-9:
        raise ValueError('The AD2 command exceeds ±5 V.')
    amp=v*GAIN
    return dict(ad2V=v,ampV=amp,currentA=amp/LOAD_OHM,gradientMtm=v*mtm_per_volt)


class GradientDrive:
    def __init__(self,settings=None):
        settings={} if settings is None else settings
        if not isinstance(settings,dict):raise ValueError('Invalid gradient drive settings.')
        mode=settings.get('model','nominal')
        if mode not in ('nominal','measured','example'):raise ValueError('Unknown gradient calibration.')
        self.slopes={axis:NOMINAL_PER_V for axis in 'xyz'}
        for axis in 'xz':
            if mode=='example':
                self.slopes[axis]=20./8.  # separate Lab 7 assumed conversion, mT/m per AD2 V
            elif mode=='measured':
                pair=settings.get(axis)
                if not isinstance(pair,list) or len(pair)!=2:
                    raise ValueError(f'Enter the {axis.upper()} calibration voltage and observed gradient.')
                voltage=from_voltage(pair[0])['ad2V']
                gradient=number(pair[1],'observed signed gradient')
                if not voltage or not gradient:
                    raise ValueError(f'{axis.upper()} calibration needs a nonzero voltage and gradient.')
                slope=gradient/voltage
                if not isfinite(slope) or slope==0:raise ValueError('Invalid gradient calibration slope.')
                self.slopes[axis]=slope
        self.fixed=settings.get('fixedReadV')
        if self.fixed is not None:
            if not isinstance(self.fixed,list) or len(self.fixed)!=2:
                raise ValueError('Provide signed X and Z test voltages.')
            self.fixed=[from_voltage(v,self.slopes[a])['gradientMtm'] for a,v in zip('xz',self.fixed)]

    def program(self,events,shim_volts=None):
        """Validate summed channel voltages on both sides of every waveform corner."""
        applied=[]
        peak_volts={}
        for axis,slope in self.slopes.items():
            segments=[]
            for e in events:
                if e[0]!='G'+axis:continue
                # Desired field → AD2 command. The physical field events below
                # are the calibrated response to these same command segments.
                v0=e[3]/slope
                v1=e[4]/slope if len(e)>4 else v0
                segments.append((e[1],e[2],v0,v1))
            # DC shares the AD2 output channel with the programmed pulse. Only
            # check its headroom here; Field already applies the shim to spins.
            bias=(shim_volts or {}).get(axis,0.)
            peaks=[bias]
            for t in {edge for a,b,_,_ in segments for edge in (a,b)}:
                left=right=bias
                for a,b,v0,v1 in segments:
                    if a<=t<=b:
                        v=v0+(v1-v0)*((t-a)/(b-a))
                        if a<t:left+=v
                        if t<b:right+=v
                peaks.extend((left,right))
            peak_volts[axis]=max(peaks,key=abs)
            if abs(peak_volts[axis])>AD2_LIMIT_V+1e-9:
                raise ValueError(f'G{axis} needs {peak_volts[axis]:.3g} V at the AD2 (range ±5 V). Reduce gradient demand or revise its calibration.')
        for e in events:
            if e[0] not in ('Gx','Gy','Gz'):
                applied.append(e)
            else:
                slope=self.slopes[e[0][1]]
                applied.append([*e[:3],*((target/slope)*slope for target in e[3:])])
        return applied,peak_volts

    def report(self,components,peaks,can_test,shim_volts=None):
        axes={a:from_voltage(g/self.slopes[a]+(shim_volts or {}).get(a,0.),self.slopes[a])
              for a,g in zip('xyz',components)}
        return dict(readout=axes,slopes=self.slopes,peakAd2V=peaks,canTest=can_test,
                    fixed=self.fixed is not None)
