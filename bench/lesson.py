"""Fixed teaching experiment, independent of the adjustable hardware bench."""
from functools import lru_cache

import stage1 as sim
from viewer import float_data


@lru_cache(maxsize=1)
def experiment():
    model = sim.Model(spin_t2_s=.020, spin_t1_s=1.)
    times = [i / 40_000 for i in range(-40, 641)]
    excitation = sim.Pulse(0., drive_v=.5)
    refocus = sim.Pulse(.005)
    offsets = sim.gaussian_packets()
    scenes = {}
    for name in ('uniform', 'dispersed', 'refocused'):
        pulses = [excitation, refocus] if name == 'refocused' else [excitation]
        packets = [(0., w) for _, w in offsets] if name == 'uniform' else offsets
        drives = [sim.w1_generator(t, pulses)[0].real for t in times]
        fields = [sim.transmit_coil(v, model) for v in drives]
        states = sim.spin_states(times, pulses, fields, packets, model.spin_t2_s,
                                 model.spin_t1_s, set(times))
        xyz, frames = [], []
        for drive, state in zip(drives, states):
            m = state['mxy']
            voltage = sim.receive_coil(m, model)
            frames.append([drive, voltage.real*1e6, voltage.imag*1e6,
                           m.real, m.imag, state['mz']])
            xyz.extend(c for v in state['packet_vectors'] for c in (v.mx, v.my, v.mz))
        scenes[name] = dict(frames=frames, xyz=float_data(xyz))
    return dict(times=[1000*t for t in times], rf=sim.RF_HZ, te=10., tau=5.,
                packets=len(offsets), scenes=scenes)
