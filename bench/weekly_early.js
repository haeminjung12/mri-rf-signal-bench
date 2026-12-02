(() => {
  'use strict';
  const numeric = (key, label, value, min, max, step) => ({key, label, value, min, max, step});
  const select = (key, label, value, options) => ({key, label, value, options});
  const pages = {
    1: {
      controls: [
        numeric('widthUs', 'Pulse width (µs)', 100, 10, 600, 1),
        select('view', 'Spectrum range', '±40 kHz', ['±40 kHz', '±10 kHz', 'Full spectrum']),
        numeric('b0T', 'Magnetic field (T)', 0.08, 0.001, 0.5, 0.001)
      ],
      note: 'The FFT uses 1000 samples spaced 1 µs apart. The solid detail curve interpolates the transform between the 1 kHz FFT bins. The spectrum is centered at baseband. The field sets the proton carrier frequency.'
    },
    2: {
      controls: [
        select('train', 'W1 program', 'Two RF bursts', ['Two RF bursts', 'Starter train', 'Custom']),
        numeric('widthUs', 'Pulse width (µs)', 400, 10, 5000, 1),
        numeric('predelayMs', 'Predelay per pulse (ms)', 3, 0, 20, 0.01),
        numeric('burstCount', 'Pulse count', 2, 1, 12, 1),
        numeric('frequencyKHz', 'W1 frequency (kHz)', 3300, 0.1, 5000, 0.1),
        select('rateKSps', 'Sample rate (kS/s)', 1000, [250, 500, 1000, 2000]),
        select('trigger', 'DIO1 trigger', 'Program start', ['Program start', 'Halfway through first', '1 ms before second']),
        numeric('gateMs', 'Acquisition time (ms)', 8, 1, 20, 0.1),
        select('sampling', 'AD2 sampling', 'Decimate', ['Decimate', 'Average']),
        numeric('phaseDeg', 'Carrier phase (°)', 0, 0, 360, 1)
      ],
      note: 'W1 feeds CH1 and DIO1 feeds EXT1. Decimation takes one 100 MS/s input sample per output interval. Average mode takes their mean. Set W1 to 1000 kHz at 1000 kS/s and change the carrier phase to reproduce the constant levels across repeated captures.'
    },
    3: {
      controls: [
        numeric('teMs', 'Echo time (ms)', 10, 5, 10, 1),
        select('shape', 'W2 waveform', 'Triangle', ['Ramp', 'Triangle', 'Trapezoid']),
        numeric('arbMs', 'W2 duration (ms)', 1, 0.5, 2, 0.1),
        numeric('arbDelayMs', 'W2 delay after first RF (ms)', 0, 0, 2, 0.1),
        select('trigger', 'DIO4 position', 'Expected echo', ['Expected echo', 'First RF pulse', 'Second RF pulse']),
        numeric('acqMs', 'Acquisition time (ms)', 5.12, 0.512, 8.192, 0.001),
        select('scopeSource', 'CH1 connection', 'W1', ['W1','W2','DIO2','DIO3']),
        select('rateKSps', 'CH1 sample rate (kS/s)', 1000, [500,1000])
      ],
      note: 'Time zero starts the AD2 program. Both W1 bursts are 1 ms, with equal 1.5 V peak amplitudes. The programmed DIO4 gate marks when the subsequent magnet experiment would acquire the echo.'
    },
    4: {
      controls: [
        numeric('sourceV', 'W1 into 50 Ω (V peak)', 1, 1, 5, 0.1),
        select('attenuation', 'Attenuator', 'First pulse −6 dB', ['First pulse −6 dB', 'Always 0 dB', 'Always −6 dB']),
        numeric('attDelayUs', 'Attenuation start relative to RF (µs)', -100, -1000, 1000, 10),
        select('switch', 'T/R switch', 'Timed T/R', ['Timed T/R', 'Transmit', 'Receive']),
        select('sweep', 'Voltage sweep', 'Output power', ['Output power', 'Switch loss'])
      ],
      note: 'Power is the sinusoid’s mean during a burst, Vpeak²/(2 × 50 Ω). The HMC284 model uses 0.5 dB insertion loss, nominal 50 dB isolation and a smooth response through 1 dB compression at 30 dBm. Switching edges are ideal. W1 is the loaded voltage.'
    }
  };

  function mount(week, host) {
    const spec = pages[week];
    if (!spec || !host) return;
    host.replaceChildren();
    const controls = document.createElement('div');
    controls.className = 'lab-controls';
    const readout = document.createElement('p');
    readout.className = 'lab-readout';
    readout.setAttribute('role', 'status');
    const plots = document.createElement('div');
    plots.className = 'lab-plots';
    const details = document.createElement('details');
    const summary = document.createElement('summary');
    summary.textContent = 'Model and units';
    const note = document.createElement('p');
    note.textContent = spec.note;
    details.append(summary, note);
    host.append(controls, plots, readout, details);

    let download, sourceCode, lastResult;
    if (week === 1) {
      download = document.createElement('button');
      download.type = 'button';
      download.textContent = 'Download FFT (.mat)';
      download.disabled = true;
      download.addEventListener('click', () => {
        if (!lastResult) return;
        const bytes = Uint8Array.from(atob(lastResult.matBase64), c => c.charCodeAt(0));
        const url = URL.createObjectURL(new Blob([bytes], {type:'application/octet-stream'}));
        const link = document.createElement('a');
        link.href = url;
        link.download = 'lab0-hard-pulse-' + inputs.get('widthUs').value + 'us.mat';
        document.body.append(link); link.click(); link.remove();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
      });
      const source = document.createElement('details'), heading = document.createElement('summary');
      const pre = document.createElement('pre');
      sourceCode = document.createElement('code');
      heading.textContent = 'Python transform';
      pre.append(sourceCode); source.append(heading,pre);
      host.append(source);
    }

    const inputs = new Map();
    let generation = 0, pending, timer, charts = [];
    function redraw() {
      for (const {canvas, data} of charts) window.weeklyPlot(canvas, data);
    }
    for (const cfg of spec.controls) {
      const label = document.createElement('label');
      const title = document.createElement('span');
      title.textContent = cfg.label;
      const input = document.createElement(cfg.options ? 'select' : 'input');
      input.id = 'week' + week + '-' + cfg.key;
      if (cfg.options) {
        for (const item of cfg.options) {
          const option = document.createElement('option');
          option.value = String(item);
          option.textContent = String(item);
          input.append(option);
        }
      } else {
        Object.assign(input, {type: 'number', min: cfg.min, max: cfg.max, step: cfg.step});
        input.required = true;
      }
      input.value = String(cfg.value);
      input.addEventListener('input', () => {
        if (week === 2) {
          const preset = inputs.get('train');
          const program = ['frequencyKHz','widthUs','predelayMs','burstCount'];
          if (cfg.key === 'train' && preset.value !== 'Custom') {
            const values = preset.value === 'Starter train' ? [1,1000,2,4] : [3300,400,3,2];
            program.forEach((key,i) => inputs.get(key).value = String(values[i]));
            inputs.get('gateMs').value = preset.value === 'Starter train' ? '20' : '8';
            inputs.get('rateKSps').value = preset.value === 'Starter train' ? '250' : '1000';
            inputs.get('trigger').value = 'Program start';
          } else if (program.includes(cfg.key)) {
            preset.value = 'Custom';
          }
          const trigger = inputs.get('trigger');
          const second = trigger.options[2];
          second.disabled = Number(inputs.get('burstCount').value) < 2;
          if (second.disabled && trigger.selectedIndex === 2) trigger.selectedIndex = 0;
        }
        schedule();
      });
      label.append(title, input);
      controls.append(label);
      inputs.set(cfg.key, input);
    }

    if (download) controls.append(download);

    function schedule() {
      if (download) download.disabled = true;
      generation++;
      pending?.abort();
      clearTimeout(timer);
      timer = setTimeout(update, 80);
    }
    async function update() {
      const version = ++generation;
      const params = {};
      for (const cfg of spec.controls) {
        const input = inputs.get(cfg.key);
        if (!input.checkValidity()) {
          readout.textContent = cfg.label + ' — ' + input.validationMessage;
          return;
        }
        params[cfg.key] = typeof cfg.value === 'number' ? Number(input.value) : input.value;
      }
      pending = new AbortController();
      try {
        const response = await fetch('/weekly-early', {method:'POST', headers:{'Content-Type':'application/json'},
          body:JSON.stringify({week, controls:params}), signal:pending.signal});
        if (!response.ok) throw new Error((await response.text()) || 'Could not calculate this experiment.');
        const result = await response.json();
        if (version !== generation) return;
        charts = result.plots.map((data, i) => {
          let figure = plots.children[i];
          if (!figure) {
            figure = document.createElement('figure');
            figure.className = 'lab-plot';
            figure.append(document.createElement('figcaption'), document.createElement('canvas'));
            plots.append(figure);
          }
          const caption = figure.querySelector('figcaption'), canvas = figure.querySelector('canvas');
          caption.textContent = data.title;
          canvas.setAttribute('role', 'img');
          canvas.setAttribute('aria-label', data.title + '. ' + data.xLabel + ' versus ' + data.yLabel);
          return {canvas, data};
        });
        lastResult = result;
        if (download) {
          download.disabled = false;
          sourceCode.textContent = result.fftSource;
        }
        readout.textContent = result.readout;
        redraw();
      } catch (error) {
        if (version === generation && error.name !== 'AbortError') readout.textContent = error.message;
      }
    }
    update();
  }

  window.weeklyEarly = {mount};
})();
