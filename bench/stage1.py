"""Stage 1 MRI RF bench. Run with: python3 bench/stage1.py

Follow run_pipeline() for the signal path. Times are seconds relative to the
excitation center. RF envelopes are complex peak volts in the rotating frame.
The ADC samples the real IF waveform. Only the Python standard library is used.
"""
from __future__ import annotations

import argparse
import cmath
from bisect import bisect_right
from dataclasses import dataclass, replace
from functools import lru_cache
from math import asin, cos, degrees, exp, expm1, isfinite, pi, radians, sin, sqrt, tau

RF_HZ = 3_300_000.0
GAMMA_HZ_PER_T = 42.577e6  # proton gyromagnetic ratio divided by 2π
REFERENCE_WIDTH_S = 500e-6
CONTROL_MARGIN_S = 100e-6  # simulated setup/hold allowance, not a measured switch delay


@dataclass(frozen=True)
class Pulse:
    center_s: float
    width_s: float = REFERENCE_WIDTH_S
    drive_v: float = 1.0
    attenuation_db: float = 0.0
    phase_deg: float = 0.0

    @property
    def start_s(self):
        return self.center_s - self.width_s / 2

    @property
    def end_s(self):
        return self.center_s + self.width_s / 2


@dataclass(frozen=True)
class Sequence:
    pulses: tuple[Pulse, ...]
    adc_center_s: float
    adc_rate_hz: float = 1e6
    adc_count: int = 8192
    repetitions: int = 1
    tr_s: float = 0.500

    def shot_offsets(self):
        """Excitation-to-excitation offsets on the continuous experiment clock."""
        return [i * self.tr_s for i in range(self.repetitions)]


def spin_echo_sequence(refocus_s=0.005, *, repetitions=1, tr_s=0.500):
    """Class sequence. The ADC center follows the refocusing pulse offset."""
    return Sequence((Pulse(0.0, attenuation_db=6.0), Pulse(refocus_s)), 2 * refocus_s,
                    repetitions=repetitions, tr_s=tr_s)


@dataclass(frozen=True)
class Model:
    lo_hz: float = 3_200_000.0
    spin_t2_s: float = 0.080
    turns: int = 10
    winding_length_m: float = 0.012
    preamp_db: float = 60.0
    rf_insertion_db: float = 1.0  # narrowband fixture at 3.30 MHz, Table row 08
    lf_gain: float = 2.0
    lf_bandwidth_hz: float = 250_000.0  # ideal LF transfer in this simulation
    spin_t1_s: float = 1.0  # illustrative sample, M0 normalized to 1

    feed_gain: complex = 1.0  # RF port voltage per volt incident on the 50 Ω network
    winding_gain: complex = 1.0  # winding current per incident volt, relative to reference

    rx_hz: float = RF_HZ
    tx_hz: float = RF_HZ
    finite_rf: bool = False
    pickup_winding_gain: complex | None = None

    @property
    def relative_winding_sensitivity(self):
        """Ideal solenoid field per ampere relative to the reference winding."""
        return (self.turns / 10) * (0.012 / self.winding_length_m)


def transmit_gate(t, pulses):
    """Set TX before the first burst and hold it through the last."""
    return pulses[0].start_s - CONTROL_MARGIN_S <= t < pulses[-1].end_s + CONTROL_MARGIN_S


def attenuation_gate(t, pulses):
    """The 6 dB command settles before the excitation burst."""
    return any(p.attenuation_db and p.start_s-CONTROL_MARGIN_S <= t < p.end_s+CONTROL_MARGIN_S
               for p in pulses)


def w1_generator(t, pulses):
    """Loaded W1 peak voltage and programmed RF phase of the active burst."""
    for pulse in pulses:
        if pulse.start_s <= t < pulse.end_s:
            return cmath.rect(pulse.drive_v, radians(pulse.phase_deg)), pulse.attenuation_db
    return 0j, 0.0


def attenuator(w1_v, loss_db):
    return w1_v * 10 ** (-loss_db / 20)


def tr_transmit(t1_v, transmitting, feed_gain=1.0):
    """Drive delivered to the common coil feed by the TX contact."""
    return t1_v * feed_gain if transmitting else 0j


def transmit_coil(feed_v, model):
    """B1+ from port voltage, network current transfer and winding geometry."""
    reference_b1_t = 0.5 / (GAMMA_HZ_PER_T * REFERENCE_WIDTH_S)
    return feed_v * (model.winding_gain/model.feed_gain) * reference_b1_t * model.relative_winding_sensitivity


def rotate_packet(mxy, mz, b1_t, width_s):
    """Hard rotation at pulse center about the RF axis in the transverse plane."""
    axis = b1_t / abs(b1_t) if b1_t else 1 + 0j
    local = mxy * axis.conjugate()
    angle = tau * GAMMA_HZ_PER_T * abs(b1_t) * width_s
    y = local.imag * cos(angle) - mz * sin(angle)
    z = local.imag * sin(angle) + mz * cos(angle)
    return complex(local.real, y) * axis, z


def gaussian_packets():
    """Static offsets in Hz and relative weights; σ = 120 Hz, truncated at ±4σ."""
    return tuple((hz, exp(-0.5 * (hz / 120) ** 2)) for hz in range(-480, 481, 15))


@dataclass(frozen=True)
class PacketVector:
    offset_hz: float
    weight: float
    mx: float
    my: float
    mz: float


# Each displayed packet represents a narrow band of static offsets. A comb of
# point frequencies alone creates an artificial echo every 1/spacing seconds.
BAND_WIDTH_HZ = 15.
BANDS = tuple((f, exp(-.5*f*f/(120.**2-BAND_WIDTH_HZ**2))) for f in range(-480,481,15))
BAND_WEIGHTS = tuple((f,w/sum(weight for _,weight in BANDS)) for f,w in BANDS)


def band_coherence(t):
    return exp(-.5*(tau*BAND_WIDTH_HZ*t)**2)


@lru_cache(maxsize=32768)
def ensemble_coherence(t):
    return band_coherence(t)*sum(w*cos(tau*f*t) for f,w in BAND_WEIGHTS)


class TwoPulseEcho:
    """Hard-pulse Bloch rotation resolved into independently encoded components."""
    def __init__(self,pulses,fields,t1,t2,initial_mz=1.):
        first,ref=pulses
        self.start=first.center_s
        self.delay=ref.center_s-first.center_s
        self.t1,self.t2=t1,t2
        self.initial_mz=initial_mz
        self.xy,self.z=rotate_packet(0j,initial_mz,fields[0],first.width_s)
        field=fields[1]
        axis=field/abs(field) if field else 1+0j
        beta=tau*GAMMA_HZ_PER_T*abs(field)*ref.width_s
        self.incoming_z=1+(self.z-1)*exp(-self.delay/t1)
        self.passed=self.xy*cos(beta/2)**2
        self.refocused=axis**2*self.xy.conjugate()*sin(beta/2)**2
        self.fid=-1j*axis*self.incoming_z*sin(beta)
        self.z_after=self.incoming_z*cos(beta)
        self.z_phase=axis.conjugate()*self.xy*sin(beta)*exp(-self.delay/t2)

    def components(self,t,coherence=ensemble_coherence):
        """Return M+ terms for +pre, −pre and zero pre-phase, and Mz terms."""
        dt=t-self.start
        if dt<0:
            return 0j,0j,0j,1+(self.initial_mz-1)*exp(-dt/self.t1),0j
        decay=exp(-dt/self.t2)
        after=dt-self.delay
        if after<0:
            return self.xy*decay*coherence(dt),0j,0j,1+(self.z-1)*exp(-dt/self.t1),0j
        recovery=exp(-after/self.t1)
        return (self.passed*decay*coherence(dt),
                self.refocused*decay*coherence(after-self.delay),
                self.fid*exp(-after/self.t2)*coherence(after),
                1+(self.z_after-1)*recovery,
                self.z_phase*coherence(self.delay)*recovery)

    def states(self,times,snapshots,gradient_phase):
        ref=self.start+self.delay
        def evaluate(components,pre,post):
            direct,echo,fid,z,z_phase=components
            u=cmath.rect(1,pre)
            return (direct*u+echo*u.conjugate()+fid)*cmath.rect(1,post),z+(z_phase*u).imag
        for t in times:
            split=min(t,ref)
            pre=gradient_phase(split)-gradient_phase(self.start) if gradient_phase else 0.
            post=gradient_phase(t)-gradient_phase(split) if gradient_phase else 0.
            xy,z=evaluate(self.components(t),pre,post)
            vectors=None
            if t in snapshots:
                local=self.components(t,band_coherence)
                vectors=[]
                for hz,w in BAND_WEIGHTS:
                    v,vz=evaluate(local,pre+tau*hz*(split-self.start),post+tau*hz*(t-split))
                    vectors.append(PacketVector(hz,w,v.real,v.imag,vz))
            incoming=self.initial_mz if t==self.start else self.incoming_z if t==ref else None
            yield dict(mxy=xy,mz=z,mz_before_pulse=incoming,packet_vectors=vectors)


def spin_states(times, pulses, fields, packets, t2_s, t1_s, snapshot_times, gradient_phase=None, rf_offset_hz=None):
    """Evolve one ensemble through all shots, starting at equilibrium (Mz = 1).

    Save states only at RF centers. All other observations are evaluated from
    the preceding pulse and do not change subsequent states. At an RF center
    mz is the post-pulse value; mz_before_pulse is the incoming value.
    """
    events = {pulse.center_s: pulse for pulse in pulses}
    total_weight = sum(weight for _, weight in packets)
    states = [(0j, 1.0)] * len(packets)
    anchor_s = times[0]
    for t, field in zip(times, fields):
        dt = t - anchor_s
        decay = exp(-dt / t2_s)
        recovery = -expm1(-dt / t1_s)  # 1 - exp(-dt/T1)
        spatial_phase = gradient_phase(t) - gradient_phase(anchor_s) if gradient_phase else 0.0
        pulse = events.get(t)
        transverse_sum = 0j
        longitudinal_sum = incoming_sum = 0.0
        vectors = [] if t in snapshot_times else None
        for i, (offset_hz, weight) in enumerate(packets):
            mxy, mz = states[i]
            mxy *= cmath.rect(decay, tau * offset_hz * dt + spatial_phase)
            mz += (1.0 - mz) * recovery
            if pulse is not None:
                incoming_sum += weight * mz
                if rf_offset_hz is None:
                    mxy, mz = rotate_packet(mxy, mz, field, pulse.width_s)
                else:
                    from field_lab import center_rotation
                    axis = field*cmath.rect(1,tau*rf_offset_hz*t)
                    mxy,mz = center_rotation(mxy,mz,axis,pulse.width_s,offset_hz-rf_offset_hz)
                states[i] = (mxy, mz)
            transverse_sum += weight * mxy
            longitudinal_sum += weight * mz
            if vectors is not None:
                vectors.append(PacketVector(offset_hz, weight / total_weight, mxy.real, mxy.imag, mz))
        if pulse is not None:
            anchor_s = t
        yield dict(mxy=transverse_sum / total_weight, mz=longitudinal_sum / total_weight,
                   mz_before_pulse=incoming_sum / total_weight if pulse is not None else None,
                   packet_vectors=vectors)


def spin_ensemble(times, pulses, fields, packets, t2_s, t1_s=1.0):
    """Transverse-only readout for callers that need the original list of Mxy values."""
    return [state['mxy'] for state in spin_states(times, pulses, fields, packets, t2_s, t1_s, ())]


def receive_coil(mxy, model):
    """Reciprocal sensitivity of the winding, with 10 µV per unit reference Mxy."""
    return 10e-6 * model.relative_winding_sensitivity * (model.winding_gain if model.pickup_winding_gain is None else model.pickup_winding_gain) * mxy


def tr_receive(tx_feed, pickup, transmitting):
    """Return the common T2 feed and the isolated/switched preamp input."""
    return (tx_feed, 0j) if transmitting else (pickup, pickup)


def rf_preamp(voltage, gain_db):
    return voltage * 10 ** (gain_db / 20)


def rf_lowpass(voltage, insertion_db):
    """3.5 MHz LPF represented by its specified narrowband gain at the RF carrier."""
    return voltage * 10 ** (-insertion_db / 20)


@dataclass(frozen=True)
class Tone:
    peak_v: complex
    hz: float

    def voltage(self, t):
        return (self.peak_v * cmath.rect(1, tau * self.hz * t)).real


def w2_oscillator(lo_hz, drive_v=1.):
    return Tone(complex(drive_v), lo_hz)  # physical LO peak voltage, zero initial phase


def real_mixer(rf, lo):
    """Fundamental LO mixing products in the idealized RF front end.

    The switching function is a cosine limited to ±1 with a 1 V peak
    threshold. Its first harmonic approaches 4/π at large LO drive.
    """
    amplitude=abs(lo.peak_v)
    coefficient=lo.peak_v
    if amplitude>1:
        fundamental=(2/pi)*(amplitude*asin(1/amplitude)+sqrt(1-1/amplitude**2))
        coefficient*=fundamental/amplitude
    difference = Tone(rf.peak_v * coefficient.conjugate() / 2, rf.hz - lo.hz)
    summed = Tone(rf.peak_v * coefficient / 2, rf.hz + lo.hz)
    return difference, summed


def lf_amplifier(products, t, model):
    """Ideal LF passband acts on the mixer products and drives IF OUT."""
    return model.lf_gain * sum(tone.voltage(t) for tone in products
                               if abs(tone.hz) <= model.lf_bandwidth_hz)


def adc_clock(sequence):
    start = sequence.adc_center_s - sequence.adc_count / (2 * sequence.adc_rate_hz)
    return [offset + (start + i / sequence.adc_rate_hz)
            for offset in sequence.shot_offsets() for i in range(sequence.adc_count)]


def digitize_if(rows, sample_times):
    """Ideal ADC samples the real IF voltage at each clock tick."""
    return [rows[t]['if_out_v'] for t in sample_times]


def validate(sequence, model, packets, probe_times):
    if not sequence.pulses:
        raise ValueError("Define at least one RF event (drive may be zero).")
    for pulse in sequence.pulses:
        if not all(isfinite(v) for v in vars(pulse).values()) or pulse.width_s <= 0:
            raise ValueError("RF pulse fields must be finite and duration positive.")
        if pulse.drive_v < 0 or pulse.attenuation_db < 0:
            raise ValueError("Drive magnitude and attenuation must be nonnegative.")
    if any(a.end_s > b.start_s for a, b in zip(sequence.pulses, sequence.pulses[1:])):
        raise ValueError("RF events must be ordered and non-overlapping.")
    if not isfinite(sequence.adc_rate_hz) or sequence.adc_rate_hz <= 0:
        raise ValueError("ADC rate must be finite and positive.")
    if type(sequence.adc_count) is not int or sequence.adc_count < 1:
        raise ValueError("ADC count must be a positive integer.")
    if not isfinite(sequence.adc_center_s) or not all(map(isfinite, probe_times)):
        raise ValueError("ADC center and probe times must be finite.")
    half_span = sequence.adc_count / (2 * sequence.adc_rate_hz)
    if (sequence.adc_center_s - half_span < sequence.pulses[-1].end_s + CONTROL_MARGIN_S and
            sequence.adc_center_s + half_span > sequence.pulses[0].start_s - CONTROL_MARGIN_S):
        raise ValueError("ADC acquisition overlaps the transmit gate.")
    if type(sequence.repetitions) is not int or sequence.repetitions < 1:
        raise ValueError("Repetitions must be a positive integer.")
    if not isfinite(sequence.tr_s) or sequence.tr_s <= 0:
        raise ValueError("TR must be finite and positive.")
    shot_start = min(sequence.pulses[0].start_s-CONTROL_MARGIN_S, sequence.adc_center_s - half_span)
    shot_end = max(sequence.pulses[-1].end_s+CONTROL_MARGIN_S, sequence.adc_center_s + half_span)
    if sequence.repetitions > 1 and sequence.tr_s < shot_end - shot_start:
        raise ValueError("TR is too short for a complete RF and acquisition cycle.")
    if not (model.spin_t2_s > 0 and model.spin_t1_s > 0):
        raise ValueError("Use positive T1 and T2, or infinity to disable either process.")
    if not all(cmath.isfinite(v) for k, v in vars(model).items() if k not in ('spin_t1_s', 'spin_t2_s') and not (k=='pickup_winding_gain' and v is None)):
        raise ValueError("Hardware settings must be finite.")
    if (model.feed_gain == 0 or type(model.turns) is not int or model.turns <= 0 or model.winding_length_m <= 0
            or model.lo_hz <= 0 or model.lf_bandwidth_hz <= 0):
        raise ValueError("Winding dimensions, LO frequency and bandwidth must be positive.")
    if not packets or not all(isfinite(f) and isfinite(w) and w >= 0 for f, w in packets):
        raise ValueError("Each packet needs a finite offset and a nonnegative weight.")
    if sum(weight for _, weight in packets) <= 0:
        raise ValueError("The spin ensemble needs positive total weight.")


def run_pipeline(sequence=None, model=Model(), *, packets=None, probe_times_s=(), gradient_phase=None):
    """Execute TX → spins → RX → ADC. Return rows, ADC times, and real voltages.

    All rows include normalized ensemble mz and complex mxy. Explicit probe
    times also include packet_vectors for rendering spins at the shared cursor.
    The ADC arrays concatenate one record per repetition on an absolute clock.
    Optional gradient_phase(t) supplies the accumulated spatial phase in radians
    at one fixed location. Its increments apply during free precession.
    Packet coherences persist across repetitions; no spoiling is applied.
    """
    sequence = spin_echo_sequence() if sequence is None else sequence
    continuous_echo = not model.finite_rf and packets is None and len(sequence.pulses)==2 and sequence.repetitions==1
    packets = gaussian_packets() if packets is None else tuple(packets)
    probe_times_s = tuple(probe_times_s)
    validate(sequence, model, packets, probe_times_s)

    sample_times = adc_clock(sequence)
    shots = [tuple(replace(p, center_s=offset + p.center_s) for p in sequence.pulses)
             for offset in sequence.shot_offsets()]
    shot_starts = [shot[0].start_s-CONTROL_MARGIN_S for shot in shots]
    excitation_centers = [shot[0].center_s for shot in shots]
    pulses = [pulse for shot in shots for pulse in shot]
    centers = [pulse.center_s for pulse in pulses]
    times = sorted(set(sample_times).union(probe_times_s, centers))

    # Transmit path: W1 → attenuator (T1) → switch (T2) → matching network → coil.
    tx_rows = []
    fields = []
    for t in times:
        shot = shots[max(0, bisect_right(shot_starts, t) - 1)]
        tx = transmit_gate(t, shot)
        w1, loss_db = w1_generator(t, shot)
        t1 = attenuator(w1, loss_db)
        feed = tr_transmit(t1, tx, model.feed_gain)
        fields.append(transmit_coil(feed, model))
        tx_rows.append((tx, w1, t1, feed))

    # Sample response: actual B1 pulse areas rotate the offset packets.
    spins = spin_states(times, pulses, fields, packets, model.spin_t2_s,
                        model.spin_t1_s, set(probe_times_s), gradient_phase,
                        model.tx_hz-model.rx_hz if model.finite_rf else None)
    if continuous_echo:
        pulse_fields=[fields[bisect_right(times,c)-1] for c in centers]
        echo=TwoPulseEcho(pulses,pulse_fields,model.spin_t1_s,model.spin_t2_s)
        spins=echo.states(times,set(probe_times_s),gradient_phase)

    # Receive path: coil → T2 → switch → T3 → T4 → mixer (+ W2) → LF → IF OUT.
    lo = w2_oscillator(model.lo_hz)
    rows = {}
    for t, tx_row, b1, spin in zip(times, tx_rows, fields, spins):
        tx, w1, t1, feed = tx_row
        pickup = receive_coil(spin['mxy'], model)
        t2, rx = tr_receive(feed, pickup, tx)
        t3 = rf_preamp(rx, model.preamp_db)
        t4 = rf_lowpass(t3, model.rf_insertion_db)
        products = real_mixer(Tone(t4, model.rx_hz), lo)
        if_out = lf_amplifier(products, t, model)
        # Reference curve for a fully coherent unit ensemble after excitation.
        excitation = max(0, bisect_right(excitation_centers, t) - 1)
        elapsed = t - excitation_centers[excitation]
        intrinsic_t2 = exp(-elapsed / model.spin_t2_s) if elapsed >= 0 else 0.0
        rows[t] = dict(w1_v=w1, t1_v=t1, t2_v=t2, t3_v=t3, t4_v=t4, b1_t=b1,
                       **spin, intrinsic_t2=intrinsic_t2, w2=lo.voltage(t), mixer_v=sum(p.voltage(t) for p in products),
                       if_out_v=if_out, transmitting=tx)

    # ADC samples only IF OUT at its own clock. Additional probe times are passive.
    adc_volts = digitize_if(rows, sample_times)
    return rows, sample_times, adc_volts


def main():
    parser = argparse.ArgumentParser(description="Run the Stage 1 spin-echo sequence.")
    parser.add_argument('--tr-ms', type=float, help="Time between excitations in ms; selects two shots by default.")
    parser.add_argument('--repetitions', type=int, help="Number of excitations.")
    parser.add_argument('--t1-ms', type=float, default=1000.0, help="Longitudinal relaxation time in ms.")
    args = parser.parse_args()
    tr_s = 0.500 if args.tr_ms is None else args.tr_ms / 1000
    repeats = args.repetitions if args.repetitions is not None else (1 if args.tr_ms is None else 2)
    sequence = spin_echo_sequence(repetitions=repeats, tr_s=tr_s)
    model = Model(spin_t1_s=args.t1_ms / 1000)
    echo = sequence.adc_center_s
    if repeats < 1 or not isfinite(tr_s) or tr_s <= 0:
        parser.error("Repetitions and TR must be positive and TR finite.")
    echo_centers = [offset + echo for offset in sequence.shot_offsets()]
    try:
        rows, times, samples = run_pipeline(sequence, model, probe_times_s=echo_centers)
    except ValueError as error:
        parser.error(str(error))
    print("Stage 1   |   W1 → T1 → T2 → coil/spins → T2 → T3 → T4 → mixer → IF OUT → ADC")
    for pulse in sequence.pulses:
        row = rows[pulse.center_s]
        angle = degrees(tau * GAMMA_HZ_PER_T * abs(row['b1_t']) * pulse.width_s)
        print(f"{pulse.center_s*1e3:6.3f} ms   W1 {abs(row['w1_v']):.3f} Vpk"
              f"   T1 {abs(row['t1_v']):.5f} Vpk   flip {angle:.3f}°")
    row = rows[echo]
    print(f"{echo*1e3:6.3f} ms   |Mxy| {abs(row['mxy']):.6f}"
          f"   T2 {abs(row['t2_v'])*1e6:.3f} µVpk   T3 {abs(row['t3_v'])*1e3:.3f} mVpk"
          f"   T4 {abs(row['t4_v'])*1e3:.3f} mVpk")
    print(f"IF {abs(RF_HZ-model.lo_hz)/1e3:.1f} kHz   ADC {sequence.adc_count} samples/shot"
          f"   {times[0]*1e3:.3f}–{times[-1]*1e3:.3f} ms   max |IF OUT| {max(map(abs,samples))*1e3:.3f} mV")

    print(f"T1 {args.t1_ms:g} ms   TR {tr_s*1000:g} ms   TE {echo*1000:g} ms")
    print("Shot    Mz/M0 before excitation    |Mxy|/M0 at echo")
    for shot_number, (start, center) in enumerate(zip(sequence.shot_offsets(), echo_centers), 1):
        print(f"{shot_number:4d}    {rows[start]['mz_before_pulse']:23.6f}    {abs(rows[center]['mxy']):16.6f}")


if __name__ == '__main__':
    main()
