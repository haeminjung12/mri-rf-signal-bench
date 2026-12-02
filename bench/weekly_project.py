"""Lab 10 project example: estimate T₂ from separately acquired spin echoes."""
from cmath import rect
from dataclasses import replace
from math import exp, isfinite, log, tau

import stage1


def exponential_fit(points):
    """Fit ln(amplitude) = intercept + slope·TE to measured magnitudes."""
    xs=[t for t,_ in points]
    ys=[log(amplitude) for _,amplitude in points]
    x0=sum(xs)/len(xs)
    y0=sum(ys)/len(ys)
    slope=sum((x-x0)*(y-y0) for x,y in zip(xs,ys))/sum((x-x0)**2 for x in xs)
    if slope>=0:
        raise ValueError('Echo magnitudes did not decay across these echo times.')
    return -1/slope,exp(y0-slope*x0)


def experiment(body):
    t2=body.get('t2Ms',50.)
    tes=body.get('echoTimesMs',[10,20,40,60,80,100])
    if type(t2) not in (int,float) or not isfinite(t2) or not 15<=t2<=200:
        raise ValueError('Choose a phantom T₂ from 15 to 200 ms.')
    if (not isinstance(tes,list) or not 3<=len(tes)<=12 or
            any(type(t) not in (int,float) or not isfinite(t) or not 6<=t<=200 for t in tes) or
            len(tes)!=len(set(tes))):
        raise ValueError('Enter 3 to 12 different echo times between 6 and 200 ms.')
    model=stage1.Model(spin_t2_s=t2/1000.)
    points=[]
    traces=[]
    for te in sorted(tes):
        # One equilibrated spin sample per measurement. Record ten full IF
        # cycles centered on TE and coherently estimate their peak amplitude.
        seq=replace(stage1.spin_echo_sequence(te/2000.),adc_count=100)
        _,times,volts=stage1.run_pipeline(seq,model)
        if_hz=model.rx_hz-model.lo_hz
        amplitude=2*abs(sum(v*rect(1.,-tau*if_hz*t) for t,v in zip(times,volts)))/len(times)
        points.append([te,1000*amplitude])
        traces.append([v*1000 for v in volts])
    fitted,initial=exponential_fit(points)
    return dict(t2Ms=t2,points=points,fittedMs=fitted,amplitudeMv=initial,tracesMv=traces,
                adcIntervalUs=1e6/seq.adc_rate_hz,ifKhz=if_hz/1000.)
