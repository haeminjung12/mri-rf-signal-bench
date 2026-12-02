window.weeklyImaging=(()=>{
 const storageKey='mri-bench-week13-t2-v1';
 const defaults={t2:'50',tes:'10, 20, 40, 60, 80, 100',selected:0,result:null};
 let projectState;
 function loadProject(){
  if(projectState)return projectState;
  try{projectState=JSON.parse(sessionStorage.getItem(storageKey))}catch{ /* Storage can be disabled. */ }
  if(!projectState||typeof projectState.t2!=='string'||typeof projectState.tes!=='string')projectState={...defaults};
  return projectState;
 }
 function saveProject(){
  try{sessionStorage.setItem(storageKey,JSON.stringify(projectState))}catch{ /* Retain the in-memory measurement. */ }
 }
 function project(host){
  const state=loadProject();
  host.innerHTML=`<section>
   <h2>Measure T₂ from spin echoes</h2>
   <p>For each echo time TE, apply the 180° pulse at TE/2 and measure the echo at TE. Each shot starts at equilibrium with the same RF coil and receiver gain. The phantom has one T₂ and the receiver is noiseless.</p>
   <form class="lab-controls">
    <label>Phantom T₂ (ms) <input name="sampleT2" type="number" min="15" max="200" step="any" required></label>
    <label>Echo times (ms) <input name="echoTimes" type="text" required></label>
    <button type="submit">Acquire echo series</button>
   </form>
   <p class="lab-readout" role="status" data-status></p>
   <div class="lab-plots" data-plots hidden>
    <figure class="lab-plot"><figcaption>Echo magnitude and exponential fit</figcaption>
     <canvas data-decay aria-label="Measured echo magnitudes and the fitted T₂ decay"></canvas></figure>
    <figure class="lab-plot"><figcaption>Acquired IF <label>TE <select aria-label="Echo time for the displayed ADC record"></select></label></figcaption>
     <canvas data-if aria-label="Real IF voltage sampled around the selected echo center"></canvas></figure>
   </div></section>`;
  const section=host.firstElementChild,form=section.querySelector('form');
  const t2=form.elements.sampleT2,tes=form.elements.echoTimes,button=form.querySelector('button');
  const status=section.querySelector('[data-status]'),plots=section.querySelector('[data-plots]');
  const choice=plots.querySelector('select'),decay=plots.querySelector('[data-decay]'),raw=plots.querySelector('[data-if]');
  t2.value=state.t2;tes.value=state.tes;
  function echoTimes(){return tes.value.trim().split(/[\s,]+/).map(Number)}
  function report(){
   const d=state.result;if(!d)return;
   const times=echoTimes().sort((a,b)=>a-b);
   const pending=t2.valueAsNumber!==d.t2Ms||times.length!==d.points.length||times.some((t,i)=>t!==d.points[i][0]);
   const fit='Fitted T₂ '+d.fittedMs.toFixed(1)+' ms · acquired phantom '+d.t2Ms+' ms · '+d.points.length+' echoes';
   status.textContent=pending?fit+'. Settings changed. Acquire the series to update the plots.':fit;
  }
  function draw(){
   const d=state.result;if(!d||!section.isConnected)return;
   const last=d.points[d.points.length-1][0],fit=Array.from({length:121},(_,i)=>{
    const time=last*i/120;return [time,d.amplitudeMv*Math.exp(-time/d.fittedMs)];
   });
   weeklyPlot(decay,{xLabel:'Echo time (ms)',yLabel:'Echo magnitude (mV)',xDomain:[0,last],
    yDomain:[0,1.06*d.amplitudeMv],traces:[{points:fit,color:'#24617b',label:'Fit'},
     {points:d.points,color:'#111',label:'ADC magnitude',dots:true}]});
   const samples=d.tracesMv[state.selected];
   const points=samples.map((v,i)=>[(i-samples.length/2)*d.adcIntervalUs,v]);
   const span=1.08*Math.max(...d.tracesMv.flat().map(Math.abs));
   weeklyPlot(raw,{xLabel:'Time from echo center (µs)',yLabel:'IF OUT (mV)',
    yDomain:[-span,span],traces:[{points,color:'#24617b'}]});
  }
  function show(){
   const d=state.result;if(!d)return;
   state.selected=Math.min(Math.max(0,state.selected||0),d.points.length-1);
   choice.replaceChildren(...d.points.map(([time],i)=>new Option(time+' ms',i)));
   choice.value=state.selected;plots.hidden=false;
   report();
   draw();
  }
  choice.onchange=()=>{state.selected=Number(choice.value);saveProject();draw()};
  form.addEventListener('input',()=>{
   state.t2=t2.value;state.tes=tes.value;saveProject();
   report();
  });
  async function acquire(){
   const echoTimesMs=echoTimes();
   button.disabled=true;t2.disabled=true;tes.disabled=true;status.textContent='Acquiring echoes…';
   try{
    const response=await fetch('/weekly-project',{method:'POST',headers:{'Content-Type':'application/json'},
     body:JSON.stringify({t2Ms:t2.valueAsNumber,echoTimesMs})});
    if(!response.ok)throw Error(await response.text());
    state.result=await response.json();state.selected=0;saveProject();show();
   }catch(error){status.textContent=error.message}
   finally{button.disabled=false;t2.disabled=false;tes.disabled=false}
  }
  form.onsubmit=e=>{e.preventDefault();acquire()};
  if(state.result)show();else acquire();
  return draw;
 }
 function mount(week,host){
  if(week===13)return project(host);
  host.replaceChildren();
  const intro=document.createElement('p');
  if(week===10)intro.textContent='The prelab uses two 200 µs RF pulses, TE 15 ms, TR 250 ms and 0.5 ms gradient ramps. Acquire 6.4 ms at 1 MS/s for 0.333 mm resolution. Where on the Gz waveform does the ADC gate open?';
  if(week===11)intro.textContent='Use the 10 mm tube to check the 0° (Z) and 90° (X) projections. In a 20 mm field of view, how much of each projection should the tube occupy?';
  if(week===12)intro.innerHTML='Step the X phase-encoding gradient and read along Z. Compare the image with <a href="/labs/week-11">Lab 8 projection reconstruction</a>. Undergraduates can continue that lab or <a href="/labs/week-13">begin their Lab 10 project</a>.';
  const frameHost=document.createElement('div');host.append(intro,frameHost);
  const frame=weeklyBench(frameHost,{view:({10:'gradient',11:'projection',12:'phaseEncoding'})[week]});
  if(week===10){
   const load=document.createElement('button');load.type='button';load.textContent='Load Lab 7 prelab';load.disabled=true;
   frameHost.before(load);frame.addEventListener('load',()=>{load.disabled=false});
   load.onclick=()=>frame.contentDocument.dispatchEvent(new Event('load-lab7-prelab'));
  }
  return frame;
 }
 return {mount};
})();
