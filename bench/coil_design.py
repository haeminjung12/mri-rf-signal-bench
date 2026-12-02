"""Lab 5 solenoid and one-port matching network. Frequencies in Hz, impedances in Ω."""
from math import hypot, isfinite, log10, pi, sqrt, tau

from physics import solenoid_inductance

MU0 = 4e-7 * pi
BANK_PF = (47, 100, 220, 470, 680, 1000)
RESISTIVITY = {'copper': 1.7241e-8, 'aluminum': 2.828e-8}  # Ω m at 20 °C
PORT = 50


def bank_total(mask, trim):
    return trim + sum(value for bit, value in enumerate(BANK_PF) if mask & (1 << bit))


def bank_setting(target):
    """Find a representable switch bank and 0.1 pF trimmer setting."""
    choices = []
    for mask in range(64):
        trim = min(65., max(.5, round(target-bank_total(mask, 0), 1)))
        choices.append((abs(bank_total(mask, trim)-target), mask.bit_count(), mask, trim))
    error, _, mask, trim = min(choices)
    return {'mask': mask, 'trim': trim} if error <= .050001 else None


def network_impedances(f, inductance, resistance, c1, c2):
    omega = tau * f
    winding = complex(resistance, omega * inductance)
    parallel = 1 / (1/winding + 1j*omega*c1*1e-12)
    load = parallel + 1/(1j*omega*c2*1e-12)
    return winding, parallel, load


def network(f, inductance, resistance, c1, c2):
    _, _, load = network_impedances(f, inductance, resistance, c1, c2)
    gamma = (load-PORT)/(load+PORT)
    return load, 20*log10(max(abs(gamma), 1e-15))


def solve(winding, frequency):
    admittance = 1/winding
    g = admittance.real
    if g >= 1/PORT:
        return None
    b = -sqrt(g/PORT - g*g)
    c1 = (b-admittance.imag)*1e12/(tau*frequency)
    c2 = 1e12/(tau*frequency*(1/complex(g,b)).imag)
    return (c1,c2) if c1 > 0 else None


def bandwidth(sweep, minimum):
    """Two interpolated crossings of the absolute −7 dB level around the dip."""
    if sweep[minimum][1] >= -7:
        return None
    edges = []
    for direction in (-1,1):
        i = minimum
        while 0 <= i+direction < len(sweep):
            f0,db0 = sweep[i]
            i += direction
            f1,db1 = sweep[i]
            if db1 >= -7:
                edges.append(f0 + (-7-db0)*(f1-f0)/(db1-db0))
                break
    return edges[1]-edges[0] if len(edges)==2 else None


def winding_parameters(p):
    bounds = {'turns': (1,60), 'length': (2,60), 'diam': (5,50), 'awg': (16,36),
              'q': (5,300), 'target': (3,3.6), 'mask1': (0,63), 'mask2': (0,63),
              'trim1': (.5,65), 'trim2': (.5,65)}
    for key,(low,high) in bounds.items():
        v = p[key]
        if type(v) not in (int,float) or not isfinite(v) or not low <= v <= high:
            raise ValueError(f'{key} must be between {low} and {high}.')
    if any(type(p[k]) is not int for k in ('turns','awg','mask1','mask2')):
        raise ValueError('Turns, AWG and switch settings require whole numbers.')
    if p['material'] not in RESISTIVITY or p['loss'] not in ('q','wire'):
        raise ValueError('Choose a listed wire and loss model.')
    n, length, diameter = p['turns'], p['length'], p['diam']
    wire_mm = .127 * 92**((36-p['awg'])/39)
    f0 = p['target']*1e6
    inductance = solenoid_inductance(n,length,diameter)
    # Winding path includes the conductor radius on both sides of the former.
    wire_m = hypot(n*pi*(diameter+wire_mm),length)/1000
    radius = wire_mm/2000
    rho = RESISTIVITY[p['material']]
    rdc = rho*wire_m/(pi*radius**2)

    def resistance(f):
        if p['loss']=='q':
            return tau*f0*inductance/p['q']
        # Isolated round-wire estimate from the conducting annulus (no proximity losses).
        skin = min(radius,sqrt(rho/(pi*f*MU0)))
        return rho*wire_m/(pi*skin*(2*radius-skin))

    c1,c2 = (bank_total(p[f'mask{i}'],p[f'trim{i}']) for i in (1,2))
    return inductance, resistance, c1, c2, wire_mm, wire_m, rdc


def port_transfer(f, inductance, resistance, c1, c2):
    """Feed voltage and winding current per volt of incident RF at a 50 Ω port."""
    winding, parallel, load = network_impedances(f,inductance,resistance,c1,c2)
    port_current = 2/(PORT+load)
    return port_current*load, port_current*parallel/winding


def bench_transfer(p, frequency):
    """Use the actual carrier; the VNA target only sets the Q reference frequency."""
    inductance, resistance, c1, c2, wire_mm, _, _ = winding_parameters(p)
    feed, current = port_transfer(frequency,inductance,resistance(frequency),c1,c2)
    # Express current relative to the original 3.30 MHz, 10-turn Stage 1 fixture.
    reference_l = solenoid_inductance(10,12,15.875)
    reference_f = 3.30e6
    _, reference_current = port_transfer(reference_f,reference_l,tau*reference_f*reference_l/60,
                                          bank_total(21,41.9),bank_total(2,35.6))
    return feed, current/reference_current, dict(
        c1=c1,c2=c2,inductance=inductance*1e6,turnsOverlap=p['turns']*wire_mm>p['length'],
        s11=20*log10(max(abs(feed-1),1e-15)))


def experiment(p):
    inductance, resistance, c1, c2, wire_mm, wire_m, rdc = winding_parameters(p)
    n, length, f0 = p['turns'], p['length'], p['target']*1e6
    winding = complex(resistance(f0),tau*f0*inductance)
    load,db = network(f0,inductance,winding.real,c1,c2)
    frequencies = sorted({3e6+500*i for i in range(1201)} | {f0})
    sweep = [[f,network(f,inductance,resistance(f),c1,c2)[1]] for f in frequencies]
    idx = min(range(len(sweep)),key=lambda i:sweep[i][1])
    ideal = solve(winding,f0)
    settings = [bank_setting(v) for v in ideal] if ideal else []
    matched_drive=None
    if settings and all(settings):
        matched=dict(p)
        for i,setting in enumerate(settings,1):
            matched[f'mask{i}'],matched[f'trim{i}']=setting['mask'],setting['trim']
        _,current,_=bench_transfer(matched,f0)
        matched_drive=1/(abs(current)*(n/10)*(12/length))
    bw = bandwidth(sweep,idx)
    return dict(L=inductance*1e6,R=winding.real,X=winding.imag,Q=winding.imag/winding.real,
                wireLength=wire_m,wireDiameter=wire_mm,pitch=length/n,dc=rdc,
                minimumLength=n*wire_mm,turnsOverlap=length<n*wire_mm,
                c1=c1,c2=c2,real=load.real,imag=load.imag,s11=db,sweep=sweep,
                dip=sweep[idx][0],bandwidth=bw,measuredQ=sweep[idx][0]/bw if bw and sweep[idx][1]<=-14 else None,
                ideal=ideal,settings=settings if settings and all(settings) else None,matchedDrive=matched_drive)
