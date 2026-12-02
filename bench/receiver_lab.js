'use strict';
(() => {
 const host=document.getElementById('receiverCharacterization');
 if(!host)return;
 host.innerHTML=`<details><summary>RF receive front end</summary>
 <div class="field-lab-controls">
 <label>Input<select id="rxSource"><option value="tone">RF test tone</option><option value="termination">50 Ω termination</option></select></label>
 <label>Probe<select id="rxProbe"><option value="source">Direct AD2 input</option><option value="T2">T2 · Preamp input</option><option value="T3" selected>T3 · Preamp output</option><option value="T4">T4 · 3.5 MHz filter output</option><option value="mixer">Mixer output</option><option value="IF">IF OUT · LF amplifier</option></select></label>
 <label>Display<select id="rxDisplay"><option value="trace">Sampled voltage</option><option value="frequency">RF frequency sweep</option><option value="drive">LO drive sweep</option></select></label>
 <label>Vertical range<select id="rxRange"></select></label></div>
 <div class="field-lab-controls">
 <label>Loaded W1 (V peak)<input id="rxSourceV" type="number" min="0" max="5" step="any" value="1.5"></label>
 <label>RF (MHz)<input id="rxRf" type="number" min=".1" max="6" step="any" value="3.3"></label>
 <label>LO (MHz)<input id="rxLo" type="number" min=".1" max="6" step="any" value="3.2"></label>
 <label>LO drive (V peak)<input id="rxDrive" type="number" min="0" max="4" step=".25" value="1"></label>
 <label>Noise bandwidth (kHz)<input id="rxBw" type="number" min="10" max="3500" step="any" value="3500"></label>
 </div><figure style="margin:0;padding:8px 12px;border-top:1px solid var(--line)">
 <figcaption id="rxCaption"></figcaption><canvas id="rxPlot" style="display:block;width:100%;height:180px" role="img"></canvas></figure>
 <output id="rxReadout" aria-live="polite" style="display:block;padding:3px 12px 8px;font:12px var(--mono)"></output>
 <p id="rxSetup" style="margin:0;padding:0 12px 10px;color:var(--muted);font-size:12px"></p></details>`;
 const find=id=>document.getElementById(id);
 const details=host.querySelector('details');
 let data=null,ticket=0;
 const savedRanges=new Map();
 let rangeKey='';
 for(const [m,unit] of [[1e-6,'µV'],[1e-3,'mV'],[1,'V']]){
  for(const step of [1,2,5,10,20,50,100,200,500]){
   if(m===1&&step>10)break;
   find('rxRange').add(new Option('±'+step+' '+unit,String(step*m)));
  }
 }
 function draw(){
  if(!data||!details.open)return;
  const view=find('rxDisplay').value,noise='noiseRmsV' in data,probe=find('rxProbe').value;
  const probeName=find('rxProbe').selectedOptions[0].text;
  const trace=view==='trace';
  const values=trace?data.traceV.map((v,i)=>[i*1e6/data.sampleRateHz,v]):
      view==='drive'?data.driveSweep:data.frequencySweep;
  if(!values?.length)return;
  const cap=trace?probeName+(noise?' · Noise voltage':' · Sampled voltage'):
      probeName+(view==='drive'?' · Output versus LO drive':' · Output versus RF frequency');
  find('rxCaption').textContent=cap;
  const [c,w,h]=surface('rxPlot'),left=70,right=Math.max(left+10,w-18),top=14,bottom=h-32;
  const xmax=values.at(-1)[0],xmin=values[0][0];
  const bound=Number(find('rxRange').value);
  const ymin=trace?-bound:0;
  const X=x=>left+(right-left)*(x-xmin)/(xmax-xmin),Y=y=>bottom-(bottom-top)*(y-ymin)/(bound-ymin);
  c.font='11px Menlo, monospace';c.fillStyle=ink.axis;
  line(c,[[left,top],[left,bottom],[right,bottom]],ink.axis,1);
  if(trace)line(c,[[left,Y(0)],[right,Y(0)]],'#c9c9c9',1);
  for(const val of [ymin,bound]){c.textAlign='right';c.fillText(voltageLabel(val,3),left-5,Math.min(bottom,Math.max(top+4,Y(val))));}
  for(const x of [xmin,xmax]){c.textAlign=x===xmin?'left':'right';c.fillText(String(Number(x.toFixed(2))),X(x),bottom+14);}
  c.textAlign='center';c.fillText(trace?'Time (µs)':view==='drive'?'LO drive (V peak)':'RF frequency (MHz)',(left+right)/2,h-4);
  const color=ink.voltage;
  const xy=values.map(([x,y])=>[X(x),Y(y)]);
  c.save();c.beginPath();c.rect(left,top,right-left,bottom-top);c.clip();
  line(c,xy,color,1.25);
  if(trace){c.fillStyle=color;for(const [x,y] of xy){c.beginPath();c.arc(x,y,1.55,0,2*Math.PI);c.fill();}}
  c.restore();
  const stats=noise?'Noise (AC RMS) '+voltageLabel(data.noiseRmsV)+' · DC (sample mean) '+voltageLabel(data.dcV)+' · '+data.count+' samples':
     (data.outputV===null?'IF and sum coincide at the sampled frequency':'Output '+voltageLabel(data.outputV)+' peak at '+Number((data.frequencyHz/1e3).toFixed(3))+' kHz')+
     (probe==='source'||data.inputV===null?'':' · Input '+voltageLabel(data.inputV)+' peak'+(data.gainDb===null?'':' · Gain '+data.gainDb.toFixed(2)+' dB'))+
     (data.sumHz?' · Sum '+Number((data.sumHz/1e6).toFixed(3))+' MHz':'')+
     (trace&&data.frequencyHz>data.sampleRateHz/2?' · Sampled alias '+Number((data.aliasHz/1e3).toFixed(3))+' kHz':'');
  const offScale=values.some(([,v])=>v>bound||v<ymin);
  find('rxReadout').textContent=stats+(offScale?' · Off scale':'');
  find('rxPlot').setAttribute('aria-label',cap+'. '+stats);
  find('rxSetup').textContent=noise?
   (find('rxSource').value==='termination'?'290 K termination':'Zero W1 drive through a 290 K pad')+' · 2.5 dB preamp noise figure · 300 µV ADC step with a white noise floor. The model has zero DC bias. A finite noise record has a nonzero sample mean.':
   'W1 is the voltage across the 50 Ω load. A 60 dB pad feeds T2. The model uses the bench filter loss at 3.30 MHz, a 3.5 MHz cutoff and idealized mixer switching.';
 }
 async function update(){
  const id=++ticket,terminated=find('rxSource').value==='termination',probe=find('rxProbe').value;
  const noise=terminated||find('rxSourceV').valueAsNumber===0;
  const nextKey=(noise?'noise':'tone')+probe;
  if(rangeKey!==nextKey){
   rangeKey=nextKey;
   const defaultRange=noise?(['source','T2'].includes(probe)?.0005:.005):probe==='T2'?.002:2;
   find('rxRange').value=String(savedRanges.get(rangeKey)??defaultRange);
  }
  const isMixer=probe==='mixer'||probe==='IF';
  const show=(key,visible)=>{const input=find(key);input.disabled=!visible;input.closest('label').hidden=!visible;
    input.closest('label').style.display=visible?'':'none';};
  show('rxSourceV',!terminated);show('rxRf',!noise);show('rxLo',isMixer);show('rxDrive',isMixer);show('rxBw',noise);
  show('rxDisplay',!noise);
  find('rxDisplay').querySelector('[value=drive]').disabled=!isMixer;
  if(noise||(!isMixer&&find('rxDisplay').value==='drive'))find('rxDisplay').value='trace';
  if(!details.open)return;
  const controls=[...host.querySelectorAll('input:not(:disabled)')];
  if(controls.some(input=>!input.value||!input.validity.valid)){find('rxReadout').textContent='Enter a value within the indicated range.';return;}
  const read=(name,fallback)=>find(name).disabled?fallback:find(name).valueAsNumber;
  const body={source:find('rxSource').value,probe,sourceV:read('rxSourceV',1.5),rfMHz:read('rxRf',3.3),
   loMHz:read('rxLo',3.2),loV:read('rxDrive',1),bandwidthKHz:read('rxBw',3500),
   gainDb:Number(find('gain')?.value??60)};
  try{
   const r=await fetch('/receiver-lab',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
   if(!r.ok)throw Error(await r.text());const result=await r.json();if(id!==ticket)return;
   data=result;draw();
  }catch(e){if(id===ticket)find('rxReadout').textContent=e.message;}
 }
 host.addEventListener('change',ev=>{
  if(ev.target.id==='rxRange'){savedRanges.set(rangeKey,ev.target.valueAsNumber||Number(ev.target.value));draw();}
  else if(ev.target.id==='rxDisplay')draw();
  else update();
 });
 document.addEventListener('input',ev=>{if(ev.target.id==='gain'&&details.open)update();});
 details.addEventListener('toggle',update);
 new ResizeObserver(()=>{if(details.open)draw();}).observe(host);
})();
