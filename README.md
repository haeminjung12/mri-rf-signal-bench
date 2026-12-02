# MRI RF Signal Bench

MRI RF Signal Bench is a local, browser-based simulator for exploring how an MRI system produces a signal and turns it into an image. Follow an RF pulse from the transmit coil to the spins, watch their net transverse magnetization induce a receive voltage, and see how gradient encoding and reconstruction turn a series of sampled echoes into an image.

You can probe two points in the RF circuit, scrub through a pulse sequence, rotate a 3D magnetization map, and watch a reconstruction form one acquisition at a time. A Python model computes the signals and the browser displays them.

## Installation and launch

You need **Python 3.11** and a modern web browser. The simulator uses the Python standard library and runs offline on an ordinary computer. [Download Python](https://www.python.org/downloads/)

1. Download the repository using **Code → Download ZIP** and extract it, or clone it with Git.
2. Open a terminal in the extracted project folder, the one containing `bench/`.
3. Run the command for your platform.

| Platform | Launch command |
| --- | --- |
| macOS or Linux | `python3 bench/serve.py --open` |
| Windows with the Python launcher | `py -3.11 bench/serve.py --open` |

On macOS, you can also double-click **Start MRI Bench.command**. The launcher starts a server on your own computer and opens the hardware bench in your browser. Keep the terminal open while using the simulator. Press **Ctrl+C** in that terminal to stop it.

## First experiment · Follow an echo through the receiver

1. Open **Hardware bench** with the default preset. Channel A probes **T4**, the RF filter output. Channel B probes **IF out**, the signal sent to the digitizer.
2. At T4 the receive carrier is **3.30 MHz**. With the local oscillator at **3200 kHz**, the mixer produces a **100 kHz** difference frequency. Change **Local oscillator** to **3210 kHz**. Channel B now reads **90 kHz**, while channel A still reads **3.30 MHz**. The frequency shift occurs in the receiver.
3. Open **Magnetization vectors**. Use **Before 180°**, **After 180°**, and **Echo** to follow the same sequence. The refocusing pulse changes the packet orientations. They come back into phase later, at the echo. Their vector sum gives the net transverse magnetization that drives the receive signal.

## What you can simulate

| View | What to change and observe |
| --- | --- |
| **Hardware bench** | Move either scope probe between the RF source, attenuator, coil feed, preamp, filter, mixer and IF output. Change pulse drive, echo time, receiver gain or local oscillator frequency and compare signals at the same playhead time. Select a hardware block to inspect its Python calculation. |
| **Magnetization vectors** | Follow individual spin packets and their weighted sum through excitation, dephasing and refocusing. Compare transverse T₂ decay with longitudinal T₁ recovery. Rotate and zoom the vector display. |
| **NMR experiment** | Compare a uniform field, a spread of resonance frequencies, and a sequence with a refocusing pulse. Watch how packet alignment changes the induced signal. |
| **RF coil** | Change the winding geometry and tuning or matching capacitance. Inspect the impedance, the reflection coefficient (S₁₁) across frequency, and the estimated coil Q. |
| **Projection Reconstruction Imaging** | Combine X and Z readout gradients to choose a projection angle. Acquire several angles and follow each new projection into the sinogram and filtered backprojection. |
| **Phase encoding** | Step the X phase-encoding gradient and read along Z. Each acquisition fills one line of Cartesian k-space. Compare the voxel phases, complex echo and 2D Fourier reconstruction as lines accumulate. |

![Phase encoding with a 3D voxel magnetization map, pulse sequence, complex echo, one acquired k-space line and the corresponding partial reconstruction.](outputs/voxel-magnetization-3d.png)

The **guided experiments** are available at `/labs` on the same local server. They cover pulse spectra, digitizer sampling and aliasing, receiver noise, resonance search, DC shimming, gradient calibration, and fitting T₂ from acquired echoes. The imaging views also let you **Save acquisitions** to a JSON file and **Load acquisitions** to revisit the data.

## How to interpret the results

- **Spin echo.** Static frequency offsets make packets fan out after excitation. A 180° pulse lets those offsets rephase at the echo time (TE). Intrinsic T₂ relaxation continues through the sequence, so a longer TE gives a smaller ideal echo for the same initial magnetization.
- **Spatial encoding.** Both imaging views open with a Y slice-selection gradient during RF excitation. The RF bandwidth and gradient strength set the slice thickness. Z is the 0° projection readout direction. Cartesian imaging uses X for phase encoding and Z for readout. Adjust the slice gradients to explore oblique planes, or turn off **Slice-selective RF** to excite the full phantom depth.
- **Signal and noise.** Coil losses, amplifier gain, field variations and receiver noise are model parameters. Where noise is enabled, averaging independent acquisitions reduces the random contribution. Identical noiseless acquisitions give the same average signal.

## Running and troubleshooting

| If you see this | What to do |
| --- | --- |
| The browser did not open | Copy the `http://127.0.0.1:…` address printed in the terminal into your browser. The port is chosen at startup. |
| A page opened from disk has empty plots | Start the Python server and use its printed address. The HTML requests simulation results from that server. |
| You want a repeatable address | Add `--port 8000` to the launch command. The bench will open at `http://127.0.0.1:8000/` and the guided experiments at `http://127.0.0.1:8000/labs`. |
| A reference PDF does not open | The reference PDFs are optional and distributed separately. If you have copies, place `MR Engineering Lab Manual 2026 _1_.pdf` and `Lab Plan 26 MRE Class _1_.pdf` in `references/course/`. All simulations run without them. |

## Explore the implementation

- The RF chain and packet dynamics are in [stage1.py](bench/stage1.py). The hardware view obtains its frames and sampled echo from [viewer.py](bench/viewer.py).
- The winding and matching calculations are in [coil_design.py](bench/coil_design.py). Resonance sweeps and DC shimming use [field_lab.py](bench/field_lab.py).
- Gradient encoding and reconstruction are in [imaging.py](bench/imaging.py). The real IF digitizer and complex receive-band extraction are in [imaging_receiver.py](bench/imaging_receiver.py).

Run the verification suite from the project folder with `python3 -m unittest discover -s bench`. On Windows, use `py -3.11 -m unittest discover -s bench`.
