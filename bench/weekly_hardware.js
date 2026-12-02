'use strict';
window.weeklyHardware=(()=>{
 const colors={rf:'#405e79',v:'#955016',reference:'#777b7e',field:'#006c73'};
 const num=(key,title,value,min,max,step)=>`<label>${title}<input name="${key}" type="number" min="${min}" max="${max}" step="${step}" value="${value}" required></label>`;
 const pick=(key,title,items)=>`<label>${title}<select name="${key}">${items.map(([v,t])=>`<option value="${v}">${t}</option>`).join('')}</select></label>`;
 function mount(week,host){
  if(week===5){window.weeklyBench(host,{view:'receiver'});return;}
  const controls=week===6?
   num('turns','Turns',10,1,60,1)+num('length','Winding length (mm)',12,2,60,.1)+
   num('trim1','C1 tune trimmer (pF)',41.9,.5,65,.1)+num('trim2','C2 match trimmer (pF)',35.6,.5,65,.1)+
   '<button type="button" data-coil="fit">Fit capacitor banks</button><button type="button" data-coil="reset">Reset coil</button>':
   week===7?num('rf','W1 frequency (kHz)',3300,3270,3330,.1)+num('drive','W1 drive (V peak)',1,0,5,.01)+
     num('width','RF pulse width (µs)',500,50,1500,1)+num('gate','Acquisition (ms)',8.192,2.56,8.192,.001)+
     pick('timeView','IF timebase',[['full','Full acquisition'],['zoom','80 µs around TE']])+
     '<button type="button" data-save-echo disabled>Save echo CSV</button>':
     pick('measurement','Measurement',[['shim','DC shimming'],['averaging','Echo averaging']])+num('x','X shim (V)',0,-.1,.1,.005)+
     num('z','Z shim (V)',0,-.1,.1,.005)+pick('averages','Averages',[[1,1],[4,4],[16,16],[64,64]])+
     num('te','TE (ms)',30,10,200,1)+num('tr','TR (ms)',1000,100,5000,1)+num('gate','Acquisition (ms)',8,2,32,.5);
  host.innerHTML=`<div class="lab-controls">${controls}</div><div class="lab-plots">
  <figure class="lab-plot"><figcaption></figcaption><canvas role="img"></canvas></figure>
  <figure class="lab-plot"><figcaption></figcaption><canvas role="img"></canvas></figure>
  ${week===7?'<figure class="lab-plot"><figcaption></figcaption><canvas role="img"></canvas></figure>':''}</div>
  <output class="lab-readout" aria-live="polite"></output>`;
  const fields=host.querySelector('.lab-controls'),plots=[...host.querySelectorAll('figure')],
    out=host.querySelector('output');
  const active=key=>fields.querySelector(`[name="${key}"]`);
  let current=0,result=null,pending=null;
  let masks=[21,2];
  const mode=()=>active('measurement')?.value;
  function plot(i,title,xLabel,yLabel,traces,xDomain,yDomain){
   const fig=plots[i],cv=fig.querySelector('canvas');
   fig.querySelector('figcaption').textContent=title;
   cv.setAttribute('aria-label',title+'; '+yLabel+' versus '+xLabel);
   window.weeklyPlot(cv,{xLabel,yLabel,traces,xDomain,yDomain});
  }
  function paint(){
   const d=result;if(!d)return;
   plots[1].hidden=false;
   if(week===6){
    const f=d.sweep.map(([hz,v])=>[hz/1e6,v]);
    plot(0,'Reflection coefficient','Frequency (MHz)','S₁₁ (dB)',[
     {points:f,color:colors.rf},{points:[[3,-7],[3.6,-7]],label:'−7 dB',color:colors.reference}], [3,3.6],[-80,0]);
    const lo=d.centerMT-.007,hi=d.centerMT+.007;
    plot(1,'Magnetic field survey','Position from center (mm)','B₀ (mT)',[
     {points:d.survey.map(r=>[r[0],r[1]]),color:colors.field,label:'Along X'},
     {points:d.survey.map(r=>[r[0],r[2]]),color:colors.reference,label:'Along Z'}],[-10,10],[lo,hi]);
    fields.querySelector('[data-coil=fit]').disabled=d.fit.length!==2;
    out.textContent='L '+d.inductance.toFixed(3)+' µH · C1 '+d.c1.toFixed(1)+' pF · C2 '+d.c2.toFixed(1)+' pF · Z at '+d.centerMHz.toFixed(3)+' MHz '+d.real.toFixed(1)+(d.imag<0?' − j':' + j')+Math.abs(d.imag).toFixed(2)+' Ω · '+
     (d.q==null?'Q requires a matched dip':('−7 dB bandwidth '+(d.bandwidth/1000).toFixed(1)+' kHz · Q '+d.q.toFixed(1)));
   }else if(week===7){
    plot(0,'Echo versus transmit frequency','W1 frequency (kHz)','Echo at TE (mV)',[
     {points:d.sweep,color:colors.rf},{points:[[Number(active('rf').value),d.atTe]],color:colors.v,dots:true,label:'Selected W1'}],[3270,3330],[0,9]);
    const zoom=active('timeView').value==='zoom';
    const bounds=zoom?[d.te-.040,d.te+.040]:[d.startMs,d.startMs+1000*d.rawUv.length/d.sampleRateHz];
    const xy=zoom?d.rawUv.map((v,i)=>[d.startMs+i*1000/d.sampleRateHz,v/1000]).filter(([t])=>t>=bounds[0]&&t<=bounds[1]):
     d.trace.flatMap(([t,lo,hi])=>[[t,lo],[t,hi]]);
    const wave=[{points:xy,color:colors.v}];
    if(zoom)wave.push({points:xy,dots:true,color:colors.v});
    plot(1,'Acquired IF echo · TE 10 ms','Time after excitation (ms)','IF OUT (mV)',wave,bounds,[-10,10]);
    plot(2,'FFT of the acquired echo','IF frequency (kHz)','Magnitude (mV)',[{points:d.spectrum,color:colors.rf}],[96,104],[0,9]);
    fields.querySelector('[data-save-echo]').disabled=false;
    out.textContent='On-resonance calibration '+d.calibration.toFixed(3)+' V for 90° · Applied '+d.flips.map(a=>a.toFixed(1)+'°').join(' / ')+
     ' · ADC '+d.rawUv.length+' samples at 1 MS/s · FFT spacing '+d.df.toFixed(1)+' Hz · FWHM '+(d.linewidthHz===null?'unresolved':d.linewidthHz.toFixed(1)+' Hz')+
     ' · SNR at TE '+(d.timeSnr?.toFixed(1)??'unresolved')+' · Spectral SNR '+d.snr.toFixed(1)+' · Simulated ADC noise '+d.adcNoiseRmsUv+' µV RMS';
   }else if(mode()==='shim'){
    plots[1].hidden=true;
    plot(0,'Echo spectrum before and after DC shimming','IF frequency (kHz)','Magnitude (mV)',[
     {points:d.before,color:colors.reference,label:'Zero shim'},
     {points:d.after,color:colors.v,label:'Current shims'}],[98.8,101.2],[0,2.2]);
    out.textContent='High-resolution linewidth measurement · 64 ms, 8 kS/s complex baseband · Zero-shim linewidth '+d.original.toFixed(1)+' Hz · Current linewidth '+(d.linewidth==null?'unresolved':d.linewidth.toFixed(1)+' Hz ('+d.ppm.toFixed(1)+' ppm)')+
     ' · X current '+(d.currents[0]*1000).toFixed(1)+' mA · Z current '+(d.currents[1]*1000).toFixed(1)+' mA';
   }else{
    const raw=d.trace.flatMap(([t,lo,hi])=>[[t,lo],[t,hi]]);
    plot(0,'Averaged IF acquisition','Time after excitation (ms)','IF OUT (mV)',[{points:raw,color:colors.v}],
        [d.trace[0][0],d.trace.at(-1)[0]],[-10,10]);
    plot(1,'Echo spectrum','IF frequency (kHz)','Magnitude (mV)',[{points:d.spectrum,color:colors.rf}],[96,104],[0,9]);
    out.textContent='Simulated ADC noise '+d.adcNoiseRmsUv+' µV RMS per sample, independent across shots · Steady-state spectral peak '+(d.signal/1000).toFixed(3)+' mV · Off-peak SD '+d.noise.toFixed(2)+' µV · SNR '+d.snr.toFixed(1)+' · FFT spacing '+d.df.toFixed(1)+' Hz';
   }
  }
  async function update(){
   clearTimeout(pending);const ticket=++current;result=null;
   if(week===6)fields.querySelector('[data-coil=fit]').disabled=true;
   if(week===7)fields.querySelector('[data-save-echo]').disabled=true;
   for(const cv of host.querySelectorAll('canvas'))cv.getContext('2d').clearRect(0,0,cv.width,cv.height);
   if(week===8)for(const name of ['averages','te','tr','gate']){
    const f=active(name);f.disabled=mode()!=='averaging';f.parentElement.hidden=f.disabled;f.parentElement.style.display=f.disabled?'none':'';
   }
   const inputs=[...fields.querySelectorAll('input:not(:disabled),select:not(:disabled)')];
   if(inputs.some(f=>!f.reportValidity())){out.textContent='Check the highlighted setting.';return;}
   out.textContent='Calculating…';
   pending=setTimeout(async()=>{
    const body={week};
    if(week===6)[body.mask1,body.mask2]=masks;
    for(const f of inputs)if(f.name!=='timeView')body[f.name]=f.name==='measurement'?f.value:Number(f.value);
    try{
     const response=await fetch('/weekly-hardware',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
     if(!response.ok)throw Error(await response.text());
     const next=await response.json();if(ticket!==current)return;
     result=next;paint();
    }catch(e){if(ticket===current)out.textContent=e.message;}
   },60);
  }
  fields.addEventListener('change',e=>e.target.name==='timeView'?paint():update());
  if(week===7)fields.querySelector('[data-save-echo]').addEventListener('click',()=>{
   if(!result)return;
   const csv=['time_ms,if_out_uV',...result.rawUv.map((v,i)=>(result.startMs+i*1000/result.sampleRateHz).toFixed(7)+','+v)].join('\n');
   const link=document.createElement('a'),file=URL.createObjectURL(new Blob([csv],{type:'text/csv'}));
   link.href=file;link.download='lab6-part1-echo.csv';link.click();setTimeout(()=>URL.revokeObjectURL(file),1000);
  });
  if(week===6)fields.addEventListener('click',e=>{
   if(e.target.dataset.coil==='reset'){
    masks=[21,2];for(const input of fields.querySelectorAll('input'))input.value=input.defaultValue;
    update();
   }else if(e.target.dataset.coil==='fit'&&result?.fit?.length===2){
    masks=result.fit.map(([mask])=>mask);
    active('trim1').value=result.fit[0][1];active('trim2').value=result.fit[1][1];update();
   }
  });
  let previousWidth=0;
  new ResizeObserver(entries=>{
   const width=entries[0].contentRect.width;if(Math.abs(width-previousWidth)<1)return;
   previousWidth=width;paint();
  }).observe(host);
  update();
 }
 return {mount};
})();
