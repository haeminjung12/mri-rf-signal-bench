"""Class MRI bench. Times in ms, carriers in Hz, voltages relative to the reference."""
import cmath
from functools import lru_cache
from math import cos, degrees, exp, hypot, pi, radians, sin, sqrt, tau

RF_HZ = 3_300_000
EXCITE_MS = 1.0
WIDTH_MS = 0.5
GRID = 48
FOV_M = 0.020
RF_CUTOFF_HZ = 3_500_000
GYRO_KHZ_PER_MT = 42.57


def solenoid_inductance(turns, length_mm, diameter_mm):
    """Lab approximation μ₀ N² A / ℓ, in henries."""
    return 4e-7 * pi * turns**2 * pi * (diameter_mm/2000)**2 / (length_mm/1000)


def winding_impedance(turns, length_mm, diameter_mm):
    """Series R + jωL model of a nominal Q=60 solenoid."""
    inductance = solenoid_inductance(turns, length_mm, diameter_mm)
    reactance = tau * RF_HZ * inductance
    return complex(reactance / 60, reactance)


def reference_match():
    """Shunt C1, series C2. Both stay fixed as students change the winding."""
    admittance = 1 / winding_impedance(14, 15, 15.875)
    conductance = admittance.real
    target_b = -sqrt(conductance / 50 - conductance**2)
    shunt_b = target_b - admittance.imag
    series_x = (1 / complex(conductance, target_b)).imag
    return shunt_b, series_x


def coil_drive(turns, length_mm, diameter_mm):
    """Feed voltage and winding current for a unit Thevenin source, 50 Ω."""
    coil = winding_impedance(turns, length_mm, diameter_mm)
    shunt_b, series_x = reference_match()
    parallel = 1 / (1 / coil + 1j * shunt_b)
    load = parallel - 1j * series_x
    source_current = 1 / (50 + load)
    return abs(source_current * load), abs(source_current * parallel / coil)


def coil_factors(turns, length_mm, diameter_mm):
    feed, current = coil_drive(turns, length_mm, diameter_mm)
    ref_feed, ref_current = coil_drive(14, 15, 15.875)
    sensitivity = (turns / 14) * (15 / length_mm) * current / ref_current
    return feed / ref_feed, sensitivity


def pulse_gates(time_ms, te_ms):
    refocus = EXCITE_MS + te_ms / 2
    first = abs(time_ms - EXCITE_MS) <= WIDTH_MS / 2
    second = abs(time_ms - refocus) <= WIDTH_MS / 2
    tx = EXCITE_MS - WIDTH_MS / 2 - .1 <= time_ms <= refocus + WIDTH_MS / 2 + .1
    gradient = refocus + .5 <= time_ms < refocus + 1.5
    acquisition = abs(time_ms - EXCITE_MS - te_ms) <= 2.56
    return first, second, tx, gradient, acquisition


def oscillator(time_ms, frequency_hz):
    return cos(tau * time_ms / 1000 * frequency_hz)


def rf_source(first, second, carrier):
    return carrier if first or second else 0.


def attenuator(voltage, first):
    return voltage * 10**(-6 / 20) if first else voltage


def transmit_receive(tx, transmit_voltage, receive_voltage):
    return transmit_voltage if tx else receive_voltage


def spin_echo(time_ms, te_ms, sensitivity):
    """Analytic echo with Gaussian dephasing (0.75 ms) and transverse decay (80 ms)."""
    elapsed = time_ms - EXCITE_MS
    if elapsed < 0:
        return 0.
    refocus = EXCITE_MS + te_ms / 2
    alpha = pi / 2 * sensitivity
    beta = pi * sensitivity
    transverse = sin(alpha) * exp(-elapsed / 80)
    def spread(dt):
        return exp(-.5 * (dt / .75)**2)
    if time_ms < refocus:
        return -transverse * spread(elapsed)
    refocused = sin(beta / 2)**2 * spread(elapsed - te_ms)
    residual = cos(beta / 2)**2 * spread(elapsed)
    second_fid = cos(alpha) * sin(beta) * spread(time_ms - refocus) * exp(-(time_ms - refocus) / 80)
    return transverse * (refocused - residual) - second_fid


def gradient_area(time_ms, te_ms, amplitude_mt_m):
    duration_ms = min(1., max(0., time_ms - (EXCITE_MS + te_ms / 2 + .5)))
    return duration_ms * amplitude_mt_m


def column_phase(column, area):
    position_m = ((column + .5) / GRID - .5) * FOV_M
    return tau * GYRO_KHZ_PER_MT * area * position_m


def phantom_sum(columns, reference_area, area):
    """Coherent X-encoded sum, normalized to the reference water disk."""
    return sum(n * cmath.exp(1j * column_phase(i, area))
               for i, n in enumerate(columns) if n) / reference_area


def induced_voltage(magnetization, sensitivity):
    return 1e-4 * sensitivity * magnetization


def real_trace(phasor, time_ms, frequency_hz, carrier_view):
    if not carrier_view:
        return abs(phasor)
    return (phasor * cmath.exp(1j * tau * time_ms / 1000 * frequency_hz)).real


def preamp(voltage, gain_db):
    return voltage * 10**(gain_db / 20)


def rf_filter(voltage, frequency_hz):
    """Nominal single-pole magnitude at the carrier; phase delay omitted."""
    return voltage / hypot(1, frequency_hz / RF_CUTOFF_HZ)


def mixer(rf_voltage, lo_voltage):
    return rf_voltage * lo_voltage


def if_output(filtered_phasor, time_ms, rf_hz, lo_hz, carrier_view):
    """Ideal low-pass selects the difference term of the real mixer product."""
    difference_phasor = filtered_phasor * .5
    lf_voltage_gain = 2.
    return lf_voltage_gain * real_trace(difference_phasor, time_ms, rf_hz - lo_hz, carrier_view)


def frame(p, columns, reference_area, time_ms, probes, carrier_view):
    feed, sensitivity = coil_factors(p['turns'], p['length'], p['diam'])
    te, gx, lo = p['te'], p['gx'], p['lo'] * 1000

    @lru_cache(maxsize=128)
    def spatial(area):
        return phantom_sum(columns, reference_area, area)

    def sample(t):
        first, second, tx, _, _ = pulse_gates(t, te)
        area = gradient_area(t, te, gx)
        transverse = spin_echo(t, te, sensitivity) * spatial(area)
        pickup = induced_voltage(transverse, sensitivity)
        received = 0j if tx else pickup
        amplified = preamp(received, p['gain'])
        filtered = rf_filter(amplified, RF_HZ)
        def trace(value):
            return real_trace(value, t, RF_HZ, carrier_view)
        drive = rf_source(first, second, oscillator(t, RF_HZ) if carrier_view else 1.)
        pad = attenuator(drive, first)
        local = oscillator(t, lo) if carrier_view else 1.
        return {'W1':drive, 'T1':pad, 'T2':transmit_receive(tx, pad * feed, trace(pickup)),
                'coil':transmit_receive(tx, pad * sensitivity, trace(pickup)), 'T3':trace(amplified),
                'T4':trace(filtered), 'loNode':local, 'mix':mixer(trace(filtered), local),
                'out':if_output(filtered, t, RF_HZ, lo, carrier_view)}

    n = 1024 if carrier_view else 600
    start, span = (time_ms - .008, .016) if carrier_view else (0., 24.)
    traces = [[], []]
    for i in range(n + 1):
        values = sample(start + span * i / n)
        for channel, probe in enumerate(probes):
            traces[channel].append(values[probe])
    cursor = sample(time_ms)
    first, second, tx, gradient, acquisition = pulse_gates(time_ms, te)
    timing = []
    for i in range(601):
        a,b,gate,g,adc = pulse_gates(24 * i / 600, te)
        timing.append([attenuator(rf_source(a,b,1.),a), int(gate), int(a), gx if g else 0., int(adc)])
    area = gradient_area(time_ms, te, gx)
    coherence = spin_echo(time_ms, te, sensitivity)
    spins = [cmath.rect(abs(coherence), column_phase(i, area) + (pi/2 if coherence >= 0 else -pi/2)) for i in range(GRID)]
    return dict(traces=traces, values=[cursor[k] for k in probes], probes=probes, time=time_ms,
                carrier=carrier_view, timing=timing, tx=tx, flip_deg=degrees(pi/2*sensitivity),
                acq=[EXCITE_MS+te-2.56,EXCITE_MS+te+2.56], spins=[[v.real,v.imag] for v in spins],
                phase=next(label for on,label in [(first,'Excitation pulse'),(second,'Refocusing pulse'),
                    (acquisition,'Acquire echo'),(gradient,'Phase encoding'),(tx,'Transmit gate'),(True,'Receive gate')] if on))
