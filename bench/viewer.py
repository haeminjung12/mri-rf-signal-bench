"""Adapt the Stage 1 experiment to the bench clock and spatial phantom display."""
from array import array
from base64 import b64encode
from dataclasses import replace
from functools import partial
from math import ceil, degrees, floor, inf, pi, isfinite, nextafter, tau
import inspect
import sys

import stage1 as sim
import coil_design
import field_lab


def display_ms(t):
    return 1.0 + 1000 * t


def column_phase(t, x_m, gradient, sequence):
    """Integrated phase at x for a 1 ms X lobe starting 0.5 ms after refocusing."""
    start = sequence.pulses[1].center_s + .0005
    duration = sum(max(0., min(.001, t - start - offset)) for offset in sequence.shot_offsets())
    return tau * sim.GAMMA_HZ_PER_T * x_m * gradient * .001 * duration


def float_data(values):
    floats = array('f', values)
    if sys.byteorder != 'little':
        floats.byteswap()
    return b64encode(floats.tobytes()).decode()


LIMITS = dict(diam=(5,50), turns=(1, 60), length=(2, 60), te=(6, 18), tr=(22, 60),
              lo=(3150, 3250), gx=(-1, 1), t1=(250, 2000), t2=(20, 150), gain=(0, 60))


def packet_snapshots(rows, times):
    return float_data(component for t in times for v in rows[t]['packet_vectors']
                      for component in (v.mx, v.my, v.mz))


def flip_path(before,pulse,b1,weights,field):
    from cmath import rect
    arc=[]
    packet_arc=array('f')
    selected=min(range(len(weights)),key=lambda i:abs(weights[i][0]))
    axis=b1*rect(1,tau*(field.rf-field.center)*pulse.center_s) if field else b1
    for step in range(73):
        duration=pulse.width_s*step/72
        for i,v in enumerate(before):
            xy,z=complex(v.mx,v.my),v.mz
            if field:
                xy,z=field_lab.center_rotation(xy,z,axis,duration,v.offset_hz+field.center-field.rf)
            else:
                xy,z=sim.rotate_packet(xy,z,b1,duration)
            packet_arc.extend((xy.real,xy.imag,z))
            if i==selected:arc.append([xy.real,xy.imag,z])
    return dict(flipPath=arc,packetFlip=float_data(packet_arc))


def experiment(payload, *, packets_only=False):
    p, columns, reference = {'t1':1000, **payload['params']}, payload['columns'], payload['referenceArea']
    design = payload.get('coil')
    field=field_lab.Field.from_controls(payload['field'],p) if payload.get('field') is not None else None
    tx_hz=field.rf if field else sim.RF_HZ
    rx_hz=field.center if field else sim.RF_HZ
    feed, current, coil_summary = 1., 1., None
    rx_current=None
    if design is not None:
        feed, current, coil_summary = coil_design.bench_transfer(design,tx_hz)
        if field:rx_current=coil_design.bench_transfer(design,rx_hz)[1]
        p.update({key:design[key] for key in ('turns','length','diam')})
    for key, (low, high) in LIMITS.items():
        if type(p[key]) not in (int, float) or not isfinite(p[key]) or not low <= p[key] <= high:
            raise ValueError(f'{key} must be between {low} and {high}')
    if type(p['turns']) is not int or type(reference) is not int or not 1 <= reference <= 48**2:
        raise ValueError('Invalid winding turns or reference area')
    if len(columns) != 48 or any(type(n) is not int or not 0 <= n <= 48 for n in columns):
        raise ValueError('Invalid 48-column mask')
    te, tr = p['te'] / 1000, p['tr'] / 1000
    offset_ms=p.get('adcOffset',0.)
    if type(offset_ms) not in (int,float) or not isfinite(offset_ms):
        raise ValueError('Enter a finite ADC center offset.')
    adc_center=te+offset_ms/1000
    # At short TE/TR fit a centered acquisition between RF gates. Report its actual length.
    clearance=sim.REFERENCE_WIDTH_S/2+sim.CONTROL_MARGIN_S+.00001
    half_record = min(4096, floor((adc_center-te/2-clearance)*1e6), floor((tr-adc_center-clearance)*1e6))
    if half_record<1:
        raise ValueError('The ADC center must fall between the refocusing and next transmit gates.')
    repetitions = payload.get('repetitions', 2)
    if type(repetitions) is not int or repetitions not in (1, 2):
        raise ValueError('Viewer supports one or two shots')
    seq = replace(sim.spin_echo_sequence(te / 2, repetitions=repetitions, tr_s=tr),
                  adc_center_s=adc_center, adc_count=2*half_record)
    drive=p.get('rfDrive',1.)
    if type(drive) not in (int,float) or not isfinite(drive) or not 0<=drive<=5:
        raise ValueError('RF drive must be between 0 and 5 V peak.')
    seq=replace(seq,pulses=tuple(replace(pulse,drive_v=drive) for pulse in seq.pulses))
    model = sim.Model(feed_gain=feed,winding_gain=current,turns=p['turns'], winding_length_m=p['length']/1000, lo_hz=field.lo if field else p['lo']*1000,
                      rx_hz=rx_hz,tx_hz=tx_hz,finite_rf=bool(field),pickup_winding_gain=rx_current,
                      preamp_db=p['gain'], spin_t1_s=p['t1']/1000, spin_t2_s=p['t2']/1000)
    margin = tr / 24
    # 50 µs display frames plus exact samples on both sides of every visible RF edge.
    start, end = -margin, tr + margin
    n = ceil((end-start) / .00005)
    ts = {start + (end-start)*i/n for i in range(n+1)}
    ts.update([start, end, te, adc_center])
    last_rf = seq.shot_offsets()[-1] + te/2
    recovery_end = last_rf + 5*model.spin_t1_s
    # Keep both echoes finely resolved and use a coarser grid on the seconds-long tail.
    if repetitions == 2:
        ts.update(tr+i*.0001 for i in range(ceil((te+.010)/.0001)+1))
    ts.update(last_rf + model.spin_t1_s*i/200 for i in range(1001))
    for offset in seq.shot_offsets():
        for pulse in seq.pulses:
            center = offset + pulse.center_s
            for time in (center-pulse.width_s/2-sim.CONTROL_MARGIN_S, center-pulse.width_s/2,
                         center, center+pulse.width_s/2, center+pulse.width_s/2+sim.CONTROL_MARGIN_S):
                if start < time < recovery_end:
                    ts.update([nextafter(time, -inf), time])
    adc_clock = sim.adc_clock(seq)
    record_starts = range(0, len(adc_clock), seq.adc_count)
    for index in record_starts:
        ts.update([adc_clock[index], adc_clock[index+seq.adc_count-1] + 1/seq.adc_rate_hz])
    # Keep the intentional left/right event limits, remove almost-identical regular grid times.
    times = sorted(ts)
    wet = [i for i, count in enumerate(columns) if count]
    column = payload.get('packetColumn', min(wet, key=lambda i: abs(i-24)) if wet else None)
    if column is not None and (type(column) is not int or column not in wet):
        raise ValueError('Select an occupied packet column')
    if field:
        offsets=field.water(payload['mask'])
        if columns!=[sum(v is not None for v in offsets[i::48]) for i in range(48)]:
            raise ValueError('The water mask and column counts must describe the same phantom.')
        packet_groups={i:field_lab.water_packets([v for v in offsets[i::48] if v is not None]) for i in wet}

    def simulate_group(group):
        phase = None
        if p['gx'] and group:
            x = ((group[0]+.5)/48-.5)*.020
            phase = partial(column_phase, x_m=x, gradient=p['gx'], sequence=seq)
        return sim.run_pipeline(seq, model, probe_times_s=times, gradient_phase=phase,
                                packets=(packet_groups[group[0]] if group else field_lab.water_packets([])) if field else None)

    if packets_only:
        if column is None:
            raise ValueError('Select an occupied packet column')
        rows, _, _ = simulate_group([column])
        result=dict(packetColumn=column,packetXYZ=packet_snapshots(rows,times))
        if field:
            pulse=seq.pulses[1]
            before=rows[nextafter(pulse.center_s,-inf)]['packet_vectors']
            result.update(packets=packet_groups[column],
                          **flip_path(before,pulse,rows[pulse.center_s]['b1_t'],packet_groups[column],field))
        return result
    groups = [[i] for i in wet] if p['gx'] or field else [wet]
    if not wet:
        groups = [[]]  # still evaluate TX electronics and timing
    weights = sim.BAND_WEIGHTS if repetitions==1 else sim.gaussian_packets()
    if field:weights=packet_groups.get(column,field_lab.water_packets([]))
    packet_count = len(weights)
    vectors = array('d', [0]) * (len(times)*packet_count*2)
    local = array('f', [0]) * (len(times)*48*2)
    local_z = array('f', [0]) * (len(times)*48)
    # Each X column has its own gradient history. Preserve one identifiable packet per voxel.
    resonant = array('f', [0]) * (len(times)*48*3)
    zero_hz = min(range(len(weights)),key=lambda i:abs(weights[i][0]))
    adc = array('d', [0]) * len(adc_clock)
    net = [0j] * len(times)
    mz = [0.] * len(times)
    pickup = [0j] * len(times)
    packet_xyz = ''
    for group in groups:
        group_center=min(range(packet_count),key=lambda i:abs(packet_groups[group[0]][i][0])) if field and group else zero_hz
        fraction = sum(columns[col] for col in group)/reference
        rows, _, samples = simulate_group(group)
        if column in group:
            packet_xyz = packet_snapshots(rows, times)
            selected_before=rows[nextafter(seq.pulses[1].center_s,-inf)]['packet_vectors']
        for j, v in enumerate(samples):
            adc[j] += fraction * v
        for j, t in enumerate(times):
            row = rows[t]
            net[j] += fraction * row['mxy']
            mz[j] += fraction * row['mz']
            pickup[j] += fraction * sim.receive_coil(row['mxy'], model)
            for col in group:
                site = j*48 + col
                k = 2*site
                local_z[site] = row['mz']
                v = row['packet_vectors'][group_center]
                resonant[3*site], resonant[3*site+1], resonant[3*site+2] = v.mx, v.my, v.mz
                local[k], local[k+1] = row['mxy'].real, row['mxy'].imag
            for i, packet in enumerate(row['packet_vectors']):
                k = 2*(j*packet_count + i)
                vectors[k] += fraction*packet.mx
                vectors[k+1] += fraction*packet.my
    frames = []
    for i, t in enumerate(times):
        row = rows[t]
        tx = row['transmitting']
        feed = sim.tr_transmit(row['t1_v'],tx,model.feed_gain)
        t2, rx = sim.tr_receive(feed, pickup[i], tx)
        t3 = sim.rf_preamp(rx, model.preamp_db)
        t4 = sim.rf_lowpass(t3, model.rf_insertion_db)
        diff, _ = sim.real_mixer(sim.Tone(t4, model.rx_hz), sim.w2_oscillator(model.lo_hz))
        out = diff.peak_v * model.lf_gain if abs(diff.hz) <= model.lf_bandwidth_hz else 0j
        frames.append([display_ms(t), net[i].real, net[i].imag, mz[i], row['intrinsic_t2'],
                       int(tx), row['w1_v'].real, row['t1_v'].real, t2.real,t2.imag,
                       t3.real,t3.imag,t4.real,t4.imag,out.real,out.imag,abs(row['b1_t'])*1e6,
                       row['b1_t'].real*1e6,row['b1_t'].imag*1e6,
                       int(any(sim.attenuation_gate(t-offset,seq.pulses) for offset in seq.shot_offsets()))])
    pulse=seq.pulses[1]
    if column is None:
        selected_before=rows[nextafter(pulse.center_s,-inf)]['packet_vectors']
    b1=rows[pulse.center_s]['b1_t']
    flip=flip_path(selected_before,pulse,b1,weights,field)
    return dict(coil=coil_summary,recoveryStart=display_ms(last_rf), recoveryEnd=display_ms(recovery_end),
                refocusDeg=degrees(tau*sim.GAMMA_HZ_PER_T*abs(b1)*pulse.width_s),
                **flip, fieldMapUt=([None if v is None else v*1e6/sim.GAMMA_HZ_PER_T for v in offsets] if field else None),
                packetColumn=column, packetXYZ=packet_xyz,
                localZ=float_data(local_z), resonant=float_data(resonant),
                frames=frames, vectors=float_data(vectors), local=float_data(local),
                packets=[(hz,w/sum(v for _,v in weights)) for hz,w in weights],
                adc=float_data(adc), adcStarts=[display_ms(adc_clock[i]) for i in record_starts],
                inductance=4e-7*pi*p['turns']**2*pi*(p['diam']/2000)**2/model.winding_length_m*1e6,
                count=seq.adc_count, rate=seq.adc_rate_hz, rf=model.rx_hz, txHz=model.tx_hz, lo=model.lo_hz,
                flip=degrees(tau*sim.GAMMA_HZ_PER_T*abs(rows[0]['b1_t'])*seq.pulses[0].width_s))


def sources():
    blocks = [sim.w1_generator, sim.attenuator, sim.tr_transmit, sim.tr_receive,
              sim.transmit_coil, sim.rf_preamp, sim.rf_lowpass, sim.real_mixer,
              sim.lf_amplifier, sim.w2_oscillator, sim.transmit_gate, sim.adc_clock,
              sim.spin_states, sim.rotate_packet, sim.attenuation_gate, column_phase]
    return {fn.__name__:dict(file=inspect.getmodule(fn).__name__+'.py',
                             line=inspect.getsourcelines(fn)[1], code=inspect.getsource(fn)) for fn in blocks}
