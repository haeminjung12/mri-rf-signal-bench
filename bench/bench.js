
'use strict';
const el=id=>document.getElementById(id), excite=1, width=.5, fov=.02;
// Colors follow physical quantities across the plots. Acquisition, gates and
// cursor position use neutral line styles independent of probe assignment.
const ink=Object.freeze({axis:'#151515',cursor:'#4c4c4c',packet:'#666b70',
 net:'#006c73',mz:'#774b85',voltage:'#955016',rf:'#405e79',t2:'#686868',gradient:'#474747'});
const settings=[
 ['rfDrive','W1 pulse drive',0,5,.001,1,'V peak','rfCtrls'],
 ['t1','Spin T₁',250,2000,50,1000,'ms','coilCtrls'],['t2','Spin T₂',20,150,1,50,'ms','coilCtrls'],
 ['te','Echo time (TE)',6,18,.1,10,'ms','rfCtrls'],['adcOffset','Scope ADC center offset from TE',-10,55,.1,0,'ms','rfCtrls'],['tr','Repetition time (TR)',22,60,.5,24,'ms','rfCtrls'],['lo','Local oscillator',3150,3250,1,3200,'kHz','rfCtrls'],['gain','RF preamp gain',0,60,1,60,'dB','rfCtrls'],['gx','X phase encoding gradient',-1,1,.025,0,'mT/m','rfCtrls']];
const val=id=>Number(el(id).value);
// Keep the excitation centers one TR apart, with equal margins at both ends.
function inRecovery(){return activeView==='spin' && el('spinWindow').value==='recovery' && Boolean(data)}
function timeWindow(tr) {
 if(inRecovery())return {start:data.recoveryStart,end:data.recoveryEnd,span:data.recoveryEnd-data.recoveryStart};
 const margin=tr/24;
 const start=excite-margin,end=excite+tr+margin;
 return {start,end,span:end-start};
}
const msLabel=value=>Number(value.toFixed(2)).toString();
for(const [id,label,min,max,step,v,unit,parent] of settings){
 const item=document.createElement('div');
 item.className='ctrl';
 item.innerHTML='<label for="'+id+'">'+label+'</label><div class="fader"><input type="range" id="'+id+'" min="'+min+'" max="'+max+'" step="'+step+'" value="'+v+'"></div><div class="stepper"><button type="button" aria-label="Decrease '+label+'">−</button><output id="'+id+'Val" for="'+id+'"></output><button type="button" aria-label="Increase '+label+'">+</button></div>';
 const input=item.querySelector('input');
 const [down,up]=item.querySelectorAll('button');
 down.onclick=()=>{input.stepDown();input.dispatchEvent(new Event('input'))};
 up.onclick=()=>{input.stepUp();input.dispatchEvent(new Event('input'))};
 el(parent).append(item);
}
const names={W1:'W1 · RF source',T1:'T1 · attenuator output',T2:'T2 · coil feed',coil:'Coil · winding',T3:'T3 · RF preamp output',T4:'T4 · low pass filter output',mix:'Mixer output',out:'IF out · scope input',loNode:'W2 · oscillator'};
const taps = [
 ['W1',.105,.17,'RF source'], ['T1',.348,.17,'Attenuator'], ['T2',.705,.17,'Coil feed'], ['coil',.91,.17,'Solenoid'],
 ['out',.105,.56,'LF amplifier'], ['mix',.348,.56,'Mixer'], ['T4',.594,.56,'Low pass filter'], ['T3',.845,.56,'RF preamp'],
 ['loNode',.348,.85,'Local oscillator']
];
let assign='A', probes={A:'T4',B:'out'}, running=false,last=0, activeView='bench', custom=null, mask=[],columnCounts=[],water=0, referenceArea=0;

let functions = {};
const parts = {W1:'w1_generator',T1:'attenuator',T2:'tr_receive',coil:'transmit_coil',T3:'rf_preamp',T4:'rf_lowpass',mix:'real_mixer',out:'lf_amplifier',loNode:'w2_oscillator'};
let selectedControl;
function showSource(label, name, control, linePrefix='') {
 const entry = functions[name];
  if (!entry) return;
 if (selectedControl) selectedControl.setAttribute('aria-pressed','false');
 selectedControl = control;
 control.setAttribute('aria-pressed','true');
 el('source-context').textContent = label;
 el('source-location').textContent = entry.file + ' · L' + entry.line;
 const lines = entry.code.split('\n').map((code, i) => {
   const span = document.createElement('span');
   span.className = 'source-line';
   if (linePrefix && code.trim().startsWith(linePrefix)) span.classList.add('current');
   span.dataset.line = entry.line + i;
   span.textContent = code;
   return span;
 });
 el('source-code').replaceChildren(...lines);
 const pre = el('source-code').parentElement;
 pre.scrollTop = 0;
 pre.scrollLeft = 0;
 const highlighted = pre.querySelector('.current');
 if (highlighted) pre.scrollTop = Math.max(0, highlighted.getBoundingClientRect().bottom - pre.getBoundingClientRect().bottom + 8);
}
const tapOffsets = {W1:1,T1:1,T2:-1,coil:-1,out:-1,mix:-1,T4:-1,T3:-1};
for(const [id,x,y,caption] of taps){
 const button = document.createElement('button');
 button.className = 'node';
 button.dataset.id = id;
 button.style.left = (100*x)+'%'; button.style.top = (100*y)+'%';
 const short = names[id].split(' · ')[0];
 button.innerHTML = '<span class="nodeLabel"><strong>'+short+'</strong><small>'+caption+'</small></span>';
 button.title = 'Inspect '+caption;
 button.setAttribute('aria-label',button.title);
 button.onclick = () => showSource(caption+' · '+short,parts[id],button);
 const tap = document.createElement('button');
 tap.className = 'tap-hit'; tap.dataset.id = id;
 tap.style.left = 'calc('+(100*x)+'% + '+(tapOffsets[id] || 0)*23+'px)';
 tap.style.top = 'calc('+(100*y)+'% - '+(id==='loNode'?20:0)+'px)';
 tap.innerHTML = '<span class="probeLabel" aria-hidden="true"></span>';
 tap.title = 'Display '+short+' on selected scope channel';
 tap.onclick = () => {probes[assign]=id;draw()};
 el('nodes').append(button,tap);
}
const switchButton=document.createElement('button');
switchButton.className='switch-body';switchButton.title='Inspect transmit/receive switch';
switchButton.setAttribute('aria-label',switchButton.title);
switchButton.onclick=()=>showSource('Transmit/receive switch','tr_receive',switchButton);
el('nodes').append(switchButton);
function schematic(tx){
 const [c,w,h]=surface('wiremap'), txY=.17*h,rxY=.56*h, loY=.85*h, active='#33373d', passive='#9d9fa3', ground='#fafafa';
 const at=(x,y)=>[x*w,y];const wire=(points,color,weight=1.8)=>line(c,points,color,weight);
 c.fillStyle='#d9dadd';
 for(let x=12;x<w;x+=14)for(let y=8;y<h;y+=14)c.fillRect(x,y,1,1);
 const up=tx?active:passive,down=tx?passive:active;
 wire([at(.105,txY),at(.545,txY)],up);
 wire([at(.61,txY),at(.91,txY)],active);
 const matchX=.81*w;
 c.fillStyle=ground;c.fillRect(matchX-10,txY-6,20,12);c.strokeStyle=active;c.strokeRect(matchX-10,txY-6,20,12);
 c.fillStyle=active;c.font='10px system-ui';c.textAlign='center';c.fillText('C1/C2',matchX,txY-9);
 const branchY=txY+25;
 wire([at(.545,branchY),at(.545,.405*h),at(.945,.405*h),at(.945,rxY),[.105*w-23,rxY]],down);
 wire([at(.348,loY),at(.348,rxY)],active);
 wire([at(.61,txY),at(.545,tx?txY:branchY)],active,2.5);
 function socket(x,y){c.beginPath();c.arc(x*w,y,3.1,0,2*Math.PI);c.fillStyle=ground;c.fill();c.strokeStyle=active;c.lineWidth=1.4;c.stroke()}
 socket(.545,txY);socket(.545,branchY);socket(.61,txY);
 c.font='11px system-ui';c.fillStyle='#44474b';c.textAlign='center';c.fillText('T/R',.585*w,txY-11);
 function arrow(x,y,dir,col){const px=x*w;c.fillStyle=col;c.beginPath();c.moveTo(px+dir*4,y);c.lineTo(px-dir*3,y-3);c.lineTo(px-dir*3,y+3);c.closePath();c.fill()}
 arrow(.235,txY,1,up);arrow(.48,rxY,-1,down);arrow(.72,rxY,-1,down);
 for(const [id,x,y] of taps){
  const px=x*w,py=y*h;c.save();c.translate(px,py);
  c.lineWidth=1.7;c.strokeStyle='#373b40';c.fillStyle=ground;
  const stroke=(points)=>wire(points,'#373b40',1.7);
  function circle(r){c.beginPath();c.arc(0,0,r,0,Math.PI*2);c.fill();c.stroke()}
  if(id==='T2'){circle(5)}
  else if(id==='T3'||id==='out'){c.beginPath();c.moveTo(12,-11);c.lineTo(-12,0);c.lineTo(12,11);c.closePath();c.fill();c.stroke()}
  else if(id==='coil'){c.fillRect(-19,-10,38,20);c.beginPath();for(let k=0;k<5;k++)c.arc(-15+6*k,0,3,Math.PI,Math.PI*2);c.stroke();stroke([[12,0],[16,0],[16,8]]);stroke([[10,8],[22,8]]);stroke([[13,11],[19,11]])}
  else if(id==='T4'||id==='T1'){c.fillRect(-14,-9,28,18);c.strokeRect(-14,-9,28,18);
   if(id==='T4')stroke([[-9,-3],[-1,-3],[4,4],[10,4]]);
   else {stroke([[-11,11],[11,-11]]);stroke([[5,-11],[11,-11],[11,-5]])}}
  else {circle(11);if(id==='mix'){stroke([[-6,-6],[6,6]]);stroke([[6,-6],[-6,6]])}else{const points=Array.from({length:17},(_,i)=>[-8+i,-4*Math.sin(i*Math.PI/8)]);stroke(points)}}
  c.restore();
 }
}
for(const id of ['A','B'])el(id).onclick=()=>{assign=id;for(const x of ['A','B'])el(x).setAttribute('aria-pressed',String(x===id))};
const grid=48;
function chooseMask(type){stop();leaveFlip();mask=[];columnCounts=Array(grid).fill(0);water=0;
 const tubePixels=new Set();
 if(type==='tubes'){
 const distances=Array.from({length:grid*grid},(_,index)=>{const x=(index%grid+.5)/grid-.5,z=(Math.floor(index/grid)+.5)/grid-.5;return {index,distance:(Math.abs(x)-.215)**2+z*z}});
 distances.sort((a,b)=>a.distance-b.distance).slice(0,referenceArea).forEach(p=>tubePixels.add(p.index));
 }
 for(let j=0;j<grid;j++)for(let i=0;i<grid;i++){
 const x=(i+.5-grid/2)/grid,z=(j+.5-grid/2)/grid;
 const wet=type==='disk'?x*x+z*z<.25**2:type==='tubes'?tubePixels.has(j*grid+i):type==='custom'?custom[j*grid+i]:false;
 mask.push(wet);if(wet){water++;columnCounts[i]++}
 }
 if(!referenceArea)referenceArea=water;
 const m=el('mask');m.width=grid;m.height=grid;const c=m.getContext('2d');c.fillStyle='#192b24';c.fillRect(0,0,grid,grid);c.fillStyle='#bad6c4';mask.forEach((v,i)=>{if(v)c.fillRect(i%grid,Math.floor(i/grid),1,1)});
 el('area').textContent=water+' water pixels · 20 mm field';}
el('upload').onchange=async e=>{const f=e.target.files[0];if(!f)return;try{const im=await createImageBitmap(f),c=document.createElement('canvas');c.width=c.height=grid;const ctx=c.getContext('2d');ctx.fillStyle='black';ctx.fillRect(0,0,grid,grid);const k=Math.min(grid/im.width,grid/im.height),w=im.width*k,h=im.height*k;ctx.drawImage(im,(grid-w)/2,(grid-h)/2,w,h);im.close();const rgb=ctx.getImageData(0,0,grid,grid).data;custom=Array.from({length:grid*grid},(_,i)=>.2126*rgb[4*i]+.7152*rgb[4*i+1]+.0722*rgb[4*i+2]>=128);el('shape').lastElementChild.disabled=false;el('shape').value='custom';chooseMask('custom');el('importState').textContent=f.name;draw()}catch{el('importState').textContent='Could not read this image. Try PNG or JPEG.'}};
el('shape').onchange=()=>{chooseMask(el('shape').value);el('importState').textContent='';draw()};
// The browser draws a single immutable Python experiment. A cursor move only
// selects its frame; changing a physical parameter requests a new experiment.
let data=null, currentKey='', version=0, beforePulse=false, fetching=false;
let params=null;
const scales={W1:1,T1:1,T2:1,coil:24,T3:.01,T4:.01,mix:.01,out:.01,loNode:1};
const coilFeedRange={};
for(const ch of ['A','B']){
 const range=document.createElement('select');
 range.setAttribute('aria-label','Channel '+ch+' T2 vertical range');
 range.add(new Option('RX ±10 µV','0.00001'));
 range.add(new Option('TX ±5 V','5'));
 range.hidden=true;
 range.onchange=()=>{if(data)render()};
 el(ch+'Scale').before(range);
 coilFeedRange[ch]=range;
}
function model(){return params}
function unpack(s){
 const bytes=Uint8Array.from(atob(s),c=>c.charCodeAt(0));
 return new Float32Array(bytes.buffer);
}
function benchExperiment(){
 const te=val('te'),offset=el('adcOffset');
 offset.min=(Math.ceil((.46-te/2)*10)/10).toFixed(1);
 offset.max=(Math.floor((val('tr')-te-.46)*10)/10).toFixed(1);
 const field=fieldLab.configuration();
 return {params:Object.fromEntries(settings.map(([id])=>[id,val(id)])),coil:coilLab.configuration(),referenceArea,
  ...(field?{field,mask:mask.map(Number).join('')}:{})};

}
async function draw(){
 fieldLab.refresh();
 const experiment=benchExperiment(),values=experiment.params;
 const body=JSON.stringify({...experiment,columns:columnCounts,repetitions:1});
 if(body===currentKey){if(data)render();return}
 currentKey=body; data=null;
 const ticket=++version;
 if(fetching)return;
 fetching=true;
 el('modelStatus').textContent='Computing Python experiment…';
 try{
  const r=await fetch('/experiment',{method:'POST',headers:{'Content-Type':'application/json'},body});
  if(!r.ok)throw Error(await r.text());
  const result=await r.json();
  if(ticket!==version)return;
  for(const name of ['local','localZ','resonant','adc','vectors','packetXYZ','packetFlip'])result[name]=unpack(result[name]);
  data=result;params={...values,coil:JSON.parse(body).coil,ref:excite+values.te/2,echo:excite+values.te};
  const received=result.frames.filter(row=>row[0]>=params.ref && row[0]<excite+values.tr && !row[5]);
  const peak=received.reduce((best,row)=>Math.hypot(row[14],row[15])>best.amplitude?
   {time:row[0],amplitude:Math.hypot(row[14],row[15])}:best,{time:0,amplitude:0});
  const measuredPeak=peak.amplitude>1e-15?peak.time.toFixed(2)+' ms':'—';
  el('scopeStatus').textContent='Echo target '+params.echo.toFixed(2)+' ms · RX peak '+measuredPeak+
   ' · ADC center '+(params.echo+values.adcOffset).toFixed(2)+' ms ('+(1000*result.count/result.rate).toFixed(3)+' ms window)';
  el('modelStatus').textContent='';
  render();
 }catch(e){if(ticket===version){currentKey='';stop();el('modelStatus').textContent='Python experiment: '+e.message}}
 finally{
  fetching=false;
  if(ticket!==version){currentKey='';draw()}
 }
}
// At a pulse center Python supplies both one-sided limits. All panels choose
// the same side. Intermediate carrier samples interpolate complex envelopes.
function frameIndex(t,pre=false){
 let low=0,high=data.frames.length;
 while(low<high){
  const mid=(low+high)>>>1,ms=data.frames[mid][0];
  if(pre?ms<t-1e-10:ms<=t+1e-10)low=mid+1;else high=mid;
 }
 if(pre && low<data.frames.length && Math.abs(data.frames[low][0]-t)<1e-9)return low;
 return Math.max(0,low-1);
}
function state(t,p){
 const index=frameIndex(t,beforePulse && Math.abs(t-p.ref)<1e-10),r=data.frames[index];
 const local=t;
 return {index,first:Math.abs(local-excite)<width/2,second:Math.abs(local-p.ref)<width/2,
         tx:!!r[5],pad:r[6],att:!!r[19],grad:p.gx!==0&&local>=p.ref+.5&&local<p.ref+1.5,
         acq:data.adcStarts.some(a=>t>=a&&t<a+1000*data.count/data.rate)};
}
function signal(id,t,p,carrier){
 const i=frameIndex(t,beforePulse && Math.abs(t-p.ref)<1e-10),a=data.frames[i],b=data.frames[i+1]||a;
 const f=b[0]>a[0]?Math.max(0,Math.min(1,(t-a[0])/(b[0]-a[0]))):0;
 const value=k=>a[k]+(b[k]-a[k])*f;
 const seconds=(t-excite)/1000;
 const real=(re,im,hz)=>carrier?re*Math.cos(2*Math.PI*seconds*hz)-im*Math.sin(2*Math.PI*seconds*hz):Math.hypot(re,im);
 if(id==='loNode')return real(1,0,data.lo);
 if(id==='coil')return real(value(17),value(18),data.txHz??data.rf);
 if(id==='W1'||id==='T1')return real(value(id==='W1'?6:7),0,data.txHz??data.rf);
 const k={T2:8,T3:10,T4:12,mix:12,out:14}[id];
 if(id==='mix')return real(value(k),value(k+1),data.rf)*(carrier?Math.cos(2*Math.PI*seconds*data.lo):1);
 const tx=id==='T2'&&Boolean(a[5]);
 return real(value(k),value(k+1),id==='out'?data.rf-data.lo:tx?(data.txHz??data.rf):data.rf);
}

function surface(id){const cv=el(id),r=cv.getBoundingClientRect(),w=Math.max(1,r.width),h=Math.max(1,r.height),dp=Math.min(devicePixelRatio||1,2);cv.width=Math.round(w*dp);cv.height=Math.round(h*dp);const c=cv.getContext('2d');c.scale(dp,dp);return [c,w,h]}
function line(c,xy,color,width=1.5){c.strokeStyle=color;c.lineWidth=width;c.beginPath();xy.forEach(([x,y],i)=>i?c.lineTo(x,y):c.moveTo(x,y));c.stroke()}
function overviewMaxHz(plotWidth,spanMs){
 const cycles=Math.min(32,Math.max(1,Math.floor(plotWidth/16)));
 return cycles*1000/spanMs;
}
function voltageLabel(volts,digits=4){
 const magnitude=Math.abs(volts);
 if(!magnitude)return '0 V';
 const [factor,unit]=magnitude>=1?[1,'V']:magnitude>=1e-3?[1e3,'mV']:magnitude>=1e-6?[1e6,'µV']:[1e9,'nV'];
 return Number((volts*factor).toPrecision(digits))+' '+unit;
}
function nearestAdcSample(t){
 const dwell=1000/data.rate;
 for(const [record,start] of data.adcStarts.entries()){
  if(t<start || t>=start+data.count*dwell)continue;
  const index=Math.min(data.count-1,Math.round((t-start)/dwell));
  return {time:start+index*dwell,value:data.adc[record*data.count+index]};
 }
 return null;
}
function drawAdcSamples(c,first,last,xTime,yAt,color){
 const dwell=1000/data.rate;
 const dense=xTime(first+dwell)-xTime(first)<2;
 c.fillStyle=color;c.strokeStyle=color;c.lineWidth=1;
 for(const [record,start] of data.adcStarts.entries()){
  const lo=Math.max(0,Math.ceil((first-start)/dwell-1e-8));
  const hi=Math.min(data.count-1,Math.floor((last-start)/dwell+1e-8));
  if(lo>hi)continue;
  c.beginPath();
  for(let i=lo;i<=hi;){
   const x=xTime(start+i*dwell),y=yAt(data.adc[record*data.count+i]);
   if(!dense){c.moveTo(x+2.2,y);c.arc(x,y,2.2,0,Math.PI*2);i++;continue}
   // Keep both extrema of every pixel column in the millisecond overview.
   const pixel=Math.floor(x);
   let min=y,max=y;
   for(i++;i<=hi&&Math.floor(xTime(start+i*dwell))===pixel;i++){
    const value=yAt(data.adc[record*data.count+i]);
    min=Math.min(min,value);max=Math.max(max,value);
   }
   c.moveTo(pixel+.5,min-.5);c.lineTo(pixel+.5,max+.5);
  }
  if(dense)c.stroke();else c.fill();
 }
}
function showScope(p,t){
 const [c,w,h]=surface('scope');
 const zoom=el('view').value==='carrier', points=Math.ceil(Math.max(w,zoom?2000:450));
 const left=10,right=w-10,top=6,bottom=h-24,plotHeight=bottom-top;
 const xAt=ratio=>left+(right-left)*ratio;
 for(let i=0;i<=40;i++){
  const major=i%5===0;
  line(c,[[xAt(i/40),top],[xAt(i/40),bottom]],major?'#d0d3d4':'#eceeef',major?.9:.55);
 }
 for(let i=0;i<=8;i++){
  const y=top+plotHeight*i/8;line(c,[[left,y],[right,y]],'#e3e4e5',.7);
 }
 const windowMs=timeWindow(p.tr);
 const first=zoom?t-.008:windowMs.start,last=zoom?t+.008:windowMs.end;
 const xTime=ms=>xAt((ms-first)/(last-first));
 const cursor=zoom?.5:(t-windowMs.start)/windowMs.span;
 for(const start of data.adcStarts){
  const from=Math.max(first,start),to=Math.min(last,start+1000*data.count/data.rate);
  if(from<to){c.fillStyle='rgba(88,114,130,.08)';c.fillRect(xTime(from),top,xTime(to)-xTime(from),plotHeight)}
 }
 if(!zoom){
  c.setLineDash([3,4]);line(c,[[xTime(p.echo),top],[xTime(p.echo),bottom]],ink.net,1);c.setLineDash([]);
  c.fillStyle=ink.net;c.font='11px system-ui';c.fillText('Echo target',xTime(p.echo)+4,top+12);
 }
 for(const [j,ch] of ['A','B'].entries()){
  const id=probes[ch],sampled=id==='out',color=sampled?ink.voltage:ink.rf;
  const laneTop=j?top+plotHeight*.51:top,laneBottom=top+plotHeight*(j?1:.5);
  const base=(laneTop+laneBottom)/2;
  line(c,[[left,base],[right,base]],ink.axis,1);
  const ampAt=tt=>signal(id,tt,p,zoom);
  coilFeedRange[ch].hidden=id!=='T2';
  const scaleFactor=['W1','T1','coil'].includes(id)?Math.max(1,Math.ceil(p.rfDrive)):1;
  const displayScale=id==='T2'?Number(coilFeedRange[ch].value):scales[id]*scaleFactor;
  const yAt=amp=>base-amp/displayScale*((laneBottom-laneTop)/2-3);
  const trace=[];
  let offScale=false;
  for(let i=0;i<=points;i++){
   const ratio=i/points,value=ampAt(first+(last-first)*ratio);
   if(Math.abs(value)>displayScale*(1+1e-6))offScale=true;
   trace.push([xAt(ratio),Math.max(laneTop+1,Math.min(laneBottom-1,yAt(value)))]);
  }
  c.save();c.beginPath();c.rect(left,laneTop,right-left,laneBottom-laneTop);c.clip();
  line(c,trace,sampled?'#83888b':color,sampled?1:1.65);
  if(sampled)drawAdcSamples(c,first,last,xTime,yAt,color);
  c.restore();
  el(ch+'Value').style.color=color;
  const sample=sampled?nearestAdcSample(t):null;
  const value=sampled?sample?.value:ampAt(t),cy=yAt(value);
  if(cy>=laneTop&&cy<=laneBottom){c.beginPath();c.arc(sample?xTime(sample.time):xAt(cursor),cy,3,0,Math.PI*2);c.fillStyle=color;c.fill()}
  const frequency=id==='mix'?'sum + IF':id==='out'?(Math.abs(data.rf-data.lo)/1000).toFixed(1)+' kHz':
   ((id==='loNode'?data.lo:['W1','T1','coil'].includes(id)||(id==='T2'&&data.frames[frameIndex(t)][5])?(data.txHz??data.rf):data.rf)/1e6).toFixed(4)+' MHz';
  const range=id==='coil'?'±'+displayScale+' µT':id==='loNode'?'Normalized LO':id==='T2'?'':'±'+voltageLabel(displayScale);
  const acquisition=sampled?'Gray analog · '+(sample?'ADC samples':'Outside ADC window'):'';
  el(ch+'Scale').textContent=[range,frequency,acquisition,offScale?'Off scale':''].filter(Boolean).join(' · ');
  el(ch+'Name').textContent=names[id];
  el(ch+'Value').textContent=value===undefined?'—':id==='coil'?Number(value.toPrecision(4))+' µT':id==='loNode'?Number(value.toPrecision(4)):voltageLabel(value);
  el(ch+'Value').title=sample?'ADC sample at '+sample.time.toFixed(3)+' ms':'';
 }
 line(c,[[left,top],[left,bottom],[right,bottom]],ink.axis,1);
 line(c,[[xAt(cursor),top],[xAt(cursor),bottom]],ink.cursor,1);
 c.fillStyle=ink.axis;c.font='11px monospace';
 for(let i=0;i<=4;i++){c.textAlign=i===4?'right':i===0?'left':'center';c.fillText(zoom?['−8 µs','−4','0','+4','+8 µs'][i]:msLabel(windowMs.start+windowMs.span*i/4)+(i===4?' ms':''),xAt(i/4),h-6)}
}
function timingBounds(width){return {left:width<500?76:116,right:width-12}}
function showTiming(p,t){
 if(inRecovery()){
  const [c,w,h]=surface('timing'),l=90,r=w-20,y=h*.52,win=timeWindow(p.tr);
  c.font='12px Menlo,monospace';c.fillStyle='#3c5352';c.fillText('After final refocusing pulse',12,25);
  line(c,[[l,y],[r,y]],ink.axis,1);
  for(let i=0;i<=5;i++){const x=l+(r-l)*i/5;line(c,[[x,y-5],[x,y+5]],ink.axis);
   c.fillText(i+' T₁',x-10,y+24)}
  const x=l+(r-l)*(t-win.start)/win.span;line(c,[[x,38],[x,y+4]],ink.cursor,2);
  return;
 }
 const [c,w,h]=surface('timing'),{left,right}=timingBounds(w);
 const windowMs=timeWindow(p.tr);
 const xAt=ms=>left+(right-left)*(ms-windowMs.start)/windowMs.span,top=63,bottom=h-23;
 const firstX=xAt(excite), nextX=xAt(excite+p.tr), echoX=xAt(p.echo);
 function dimension(endX,y,label){
  c.font='600 12px Menlo, Consolas, monospace';
  const middle=(firstX+endX)/2, gap=c.measureText(label).width/2+7;
  const fits=endX-firstX>2*gap+12;
  const color='#4c5258';
  line(c,[[firstX,y-3],[firstX,y+4]],color,1);
  line(c,[[endX,y-3],[endX,y+4]],color,1);
  if(fits){
   line(c,[[firstX,y],[middle-gap,y]],color,1);
   line(c,[[middle+gap,y],[endX,y]],color,1);
  }else{
   line(c,[[firstX,y],[endX,y]],color,1);
  }
  c.fillStyle=color;c.textAlign=fits?'center':'left';
  c.fillText(label,fits?middle:endX+7,y+4);
 }
 dimension(nextX,14,'TR = '+p.tr.toFixed(1)+' ms');
 dimension(echoX,35,'TE = '+p.te.toFixed(1)+' ms');
 c.font='11px Menlo, Consolas, monospace';c.textAlign='left';
 c.fillText('Excite',firstX+4,55);c.fillText('Echo',echoX+4,55);
 c.textAlign='right';c.fillText('Next RF',nextX-4,55);c.textAlign='left';
 const acqStart=data.adcStarts[0],acqEnd=acqStart+data.count*1000/data.rate;
 c.fillStyle='#e7eaee';for(const start of data.adcStarts)c.fillRect(xAt(start),top,xAt(start+acqEnd-acqStart)-xAt(start),bottom-top);
 const tickMs=p.tr<=30?4:p.tr<=48?6:10;
 for(let ms=Math.ceil(windowMs.start/(tickMs/2))*tickMs/2;ms<=windowMs.end;ms+=tickMs/2)line(c,[[xAt(ms),top],[xAt(ms),bottom]],'#d7d8dc',.8);
 const lanes=[['W1 RF drive',s=>s.pad/Math.max(1,p.rfDrive)],['DIO2 · T/R',s=>+s.tx],['DIO3 · ATT',s=>+s.att],['Gx phase enc.',s=>s.grad?p.gx:0],['DIO4 · ADC',s=>+s.acq]];
 const pitch=(bottom-top)/lanes.length;
 lanes.forEach(([title,fn],i)=>{
  const laneTop=top+i*pitch,bipolar=i===3;
  const y=laneTop+pitch*(bipolar?.5:.86),amplitude=pitch*(bipolar?.40:.72);
  const hit=timingPlot.children[i+1];
  hit.style.top=laneTop+'px';hit.style.height=pitch+'px';
  c.fillStyle='#414449';c.font=w<500?'10px monospace':'12px monospace';c.fillText(title,10,laneTop+pitch/2+4);
  line(c,[[left,y],[right,y]],ink.axis,.75);
  const xy=[];for(let j=0;j<=600;j++){const tt=windowMs.start+windowMs.span*j/600;xy.push([xAt(tt),y-amplitude*fn(state(tt,p))])}
  line(c,xy,i===3?ink.gradient:i===0?ink.rf:ink.axis,1.8);
  if(i===0){
   c.save();c.setLineDash([2,2]);
   const nextLevel=y-amplitude*fn(state(excite,p));
   line(c,[[xAt(excite+p.tr-width/2),y],[xAt(excite+p.tr-width/2),nextLevel],[xAt(excite+p.tr+width/2),nextLevel],[xAt(excite+p.tr+width/2),y]],ink.cursor,1);
   c.restore();
  }
 });
 c.save();c.setLineDash([2,3]);
 line(c,[[echoX,40],[echoX,bottom]],'#67747b',1);c.restore();
 const cursor=xAt(t);
 line(c,[[cursor,top],[cursor,bottom]],ink.cursor,1.65);
 c.fillStyle=ink.cursor;c.beginPath();c.moveTo(cursor-5,top-6);c.lineTo(cursor+5,top-6);c.lineTo(cursor,top+3);c.closePath();c.fill();
 for(let ms=Math.ceil(windowMs.start/tickMs)*tickMs;ms<=windowMs.end;ms+=tickMs){c.fillStyle='#53565b';c.font='11px monospace';c.textAlign=xAt(ms)>right-20?'right':ms===0?'left':'center';c.fillText(ms+' ms',xAt(ms),h-6)}c.textAlign='left';
}
function arrow(c,x,y,dx,dy,color,stroke,head){
 const distance=Math.hypot(dx,dy);
 if(distance<.35)return;
 line(c,[[x,y],[x+dx,y+dy]],color,stroke);
 const ux=dx/distance,uy=dy/distance,size=Math.min(distance*.4,head);
 line(c,[[x+dx-size*(ux+.48*uy),y+dy-size*(uy-.48*ux)],[x+dx,y+dy],
          [x+dx-size*(ux-.48*uy),y+dy-size*(uy+.48*ux)]],color,stroke);
}
function solidArrow(c,x,y,dx,dy,color,thickness){
 const length=Math.hypot(dx,dy);
 if(length<.45)return;
 const ux=dx/length,uy=dy/length;
 const width=Math.min(thickness,length*.22),head=Math.min(length*.45,width*3);
 c.save();c.transform(ux,uy,-uy,ux,x,y);c.fillStyle=color;c.beginPath();
 c.moveTo(0,-width/2);c.lineTo(length-head,-width/2);
 c.lineTo(length-head,-width*1.25);c.lineTo(length,0);c.lineTo(length-head,width*1.25);
 c.lineTo(length-head,width/2);c.lineTo(0,width/2);c.closePath();c.fill();c.restore();
}
function responsePlot(p,t){
 if(inRecovery()){drawRecovery(p,t);return}
 const [c,w,h]=surface('response'),win=timeWindow(p.tr);
 const l=48,r=w-58,x=ms=>l+(r-l)*(ms-win.start)/win.span;
 const rows=data.frames.filter(row=>row[0]>=win.start-1e-8&&row[0]<=win.end+1e-8);
 const duration=data.count*1000/data.rate;
 const envelope=v=>Math.hypot(v[14],v[15]);
 const transverse=v=>Math.hypot(v[1],v[2]);
 const mag=Math.max(1,...rows.map(transverse));
 // Match the voltage and magnetization scales at a measured receive frame.
 // This keeps the carrier inside its envelope even when the receiver gain changes.
 const strongest=rows.reduce((best,v)=>envelope(v)>envelope(best)?v:best);
 const volts=envelope(strongest)>0 && transverse(strongest)>0?
  mag*envelope(strongest)/transverse(strongest):.01;
 const ifHz=Math.abs(data.rf-data.lo),displayHz=Math.min(ifHz,overviewMaxHz(r-l,win.span));
 const top=38,bottom=h-35,mid=(top+bottom)/2,radius=(bottom-top)/2;
 const yOverview=v=>mid-v*radius/volts;
 const yMag=v=>mid-v*radius/mag;
 c.font='11px Menlo,monospace';
 function label(text,px,py,color=ink.axis,align='left'){
  c.fillStyle=color;c.textAlign=align;c.fillText(text,px,py);c.textAlign='left';
 }
 label('|Mxy| / M₀',l,16,ink.net);
 label('– – T₂ reference',l+90,16,ink.t2);
 label('Receiver IF · mV'+(displayHz<ifHz?' · cycles scaled':''),r,16,ink.voltage,'right');
 for(const start of data.adcStarts){
  c.fillStyle='#eff0f0';c.fillRect(x(start),top,x(start+duration)-x(start),bottom-top);
  label('ADC',x(start)+4,top+14);
 }
 line(c,[[l,top],[l,bottom],[r,bottom],[r,top]],ink.axis,1);
 line(c,[[l,mid],[r,mid]],ink.axis,.9);
 for(const fraction of [0,.5,1]){
  const y=mid-fraction*radius;
  label((fraction*mag).toFixed(1),l-6,y+4,ink.net,'right');
 }
 for(const fraction of [-1,-.5,0,.5,1]){
  label(Number((fraction*volts*1000).toPrecision(3)).toString(),r+6,mid-fraction*radius+4,ink.voltage);
 }
 c.setLineDash([4,4]);
 line(c,rows.filter(v=>v[0]>=excite).map(v=>[x(v[0]),yMag(v[4])]),ink.t2,1);
 c.setLineDash([]);
 // The solid upper curve is the transverse magnetization. The lower voltage
 // bound follows the receiver and therefore also reflects transmit blanking.
 c.save();c.globalAlpha=.55;c.setLineDash([3,3]);
 line(c,rows.map(v=>[x(v[0]),yOverview(-envelope(v))]),ink.voltage,1);
 c.restore();
 line(c,rows.map(v=>[x(v[0]),yMag(transverse(v))]),ink.net,2);
 const overview=[],points=Math.max(2,Math.ceil(r-l));
 let k=0;
 for(let i=0;i<=points;i++){
  const ms=win.start+win.span*i/points;
  while(k+1<rows.length && rows[k+1][0]<=ms)k++;
  const a=rows[k],b=rows[k+1]||a;
  const fraction=b[0]>a[0]?Math.max(0,Math.min(1,(ms-a[0])/(b[0]-a[0]))):0;
  const re=a[14]+fraction*(b[14]-a[14]),im=a[15]+fraction*(b[15]-a[15]);
  const phase=2*Math.PI*Math.sign(data.rf-data.lo)*(displayHz*(ms-p.echo)+ifHz*(p.echo-excite))/1000;
  overview.push([x(ms),yOverview(re*Math.cos(phase)-im*Math.sin(phase))]);
 }
 line(c,overview,ink.voltage,1.6);
 label('Echo · '+msLabel(p.echo)+' ms',x(p.echo),bottom+19,ink.axis,'center');
 label(msLabel(win.start)+' ms',l,bottom+19);
 label(msLabel(win.end)+' ms',r,bottom+19,ink.axis,'right');
 line(c,[[x(t),top],[x(t),bottom]],ink.cursor,1);

}

/* 3D map and recovery plot are drawn by spin3d.js. */
function render(){if(!data||!['bench','spin'].includes(activeView))return; const p=model(), windowMs=timeWindow(p.tr);
 for(const slider of [el('time'),el('responseTime')]){
  slider.min=(Math.floor(windowMs.start*1000)/1000).toFixed(3);
  slider.max=(Math.ceil(windowMs.end*1000)/1000).toFixed(3);
  slider.step='0.001';
 }
 el('responseTime').value=el('time').value;
 el('view').querySelector('[value=envelope]').textContent='Envelope · '+msLabel(windowMs.span)+' ms';
 el('timing').setAttribute('aria-label','Sequence timing, TE '+p.te+' ms, echo at '+p.echo+' ms, TR '+p.tr+' ms, excitation centers at '+excite+' and '+(excite+p.tr)+' ms');
 const raw=val('time'),t=data.frames[frameIndex(raw,beforePulse && raw===p.ref)][0],s=state(t,p);
 settings.forEach(([id,label,min,max,step,initial,unit])=>{
   const output=el(id+'Val'), value=val(id), decimals=(String(step).split('.')[1] || '').length;
   output.textContent=value.toFixed(decimals)+(unit?' '+unit:'');
   output.previousElementSibling.disabled=value<=Number(el(id).min);
   output.nextElementSibling.disabled=value>=Number(el(id).max);
 });
 el('responseClock').value=el('clock').textContent=t.toFixed(2)+' ms';el('phase').textContent=beforePulse && Math.abs(t-p.ref)<1e-8?'Before 180°':s.first?'Excitation pulse':s.second?'Refocusing pulse':s.acq?'Acquire echo':s.grad?'Phase encoding':s.tx?'Transmit gate':'Receive gate';
 el('pathState').textContent='T/R · '+(s.tx?'TX':'RX')+(data.fieldMapUt?' · On-resonance flip settings ':' · Simulated flips ')+data.flip.toFixed(1)+'° / '+data.refocusDeg.toFixed(1)+'°'+
   (data.coil?' · S₁₁ '+data.coil.s11.toFixed(1)+' dB':'');
 document.querySelectorAll('.tap-hit').forEach(b=>{const id=b.dataset.id;b.classList.toggle('a',probes.A===id);b.classList.toggle('b',probes.B===id);const ch=(probes.A===id?'A':'')+(probes.B===id?'B':'');b.querySelector('.probeLabel').textContent=ch;b.setAttribute('aria-label','Display '+names[id]+(ch?' · connected '+ch:''));b.dataset.live=String(id==='loNode'||(s.tx?['W1','T1','T2','coil']:['T2','coil','T3','T4','mix','out']).includes(id))});
 el('timing').parentElement.classList.toggle('recovery',inRecovery());
 if(activeView==='spin'){
  const ensemble=spinEnsemble(s.index);
  showPacketComparison(ensemble);hardwareSpinMap(t,s.index,p,ensemble);responsePlot(p,t)
 }else {schematic(s.tx);showScope(p,raw)}
 showTiming(p,t)}
// Python applies an ideal rotation at the pulse center. Hold experiment time
// there while playing its 73 computed orientations, then resume the echo.
let playbackFlipStep=null,playbackFrame=null;
function setTransport(playing){
 running=playing;
 for(const id of ['play','spinPlay'])el(id).textContent=playing?'Ⅱ Pause':'▶ Play';
}
function stop(){
 if(playbackFrame!==null)cancelAnimationFrame(playbackFrame);
 playbackFrame=null;setTransport(false);
}
function tick(now){
 if(!running)return;
 const elapsed=now-last;
 last=now;
 const start=val('time'),end=Number(el('time').max);
 let next=Math.min(end,start+elapsed*(inRecovery()?timeWindow(params.tr).span/8000:.004));
 if(playbackFlipStep!==null){
  next=params.ref;
  playbackFlipStep=Math.min(72,playbackFlipStep+elapsed*72/1600);
  if(playbackFlipStep>=72){playbackFlipStep=null;beforePulse=false}
 }else if(data && water && activeView==='spin' && !inRecovery() &&
          (start<params.ref || (start===params.ref && beforePulse)) && next>=params.ref){
  next=params.ref;playbackFlipStep=0;beforePulse=false;
 }else{beforePulse=false}
 el('time').value=next;
 draw();
 if(next>=end)stop();else playbackFrame=requestAnimationFrame(tick);
}
function togglePlayback(){
 if(running){stop();return}
 if(!data)return;
 if(flipOpen())leaveFlip();
 if(val('time')>=Number(el('time').max))el('time').value=el('time').min;
 setTransport(true);last=performance.now();playbackFrame=requestAnimationFrame(tick);
}
el('play').onclick=el('spinPlay').onclick=togglePlayback;
el('timing').onclick=e=>{leaveFlip();beforePulse=false;const r=e.target.getBoundingClientRect(),b=timingBounds(r.width);const windowMs=timeWindow(val('tr'));el('time').value=windowMs.start+windowMs.span*Math.max(0,Math.min(1,(e.clientX-r.left-b.left)/(b.right-b.left)));stop();draw()};
let settingsTimer;
document.addEventListener('field-settings-change',()=>{if(activeView==='bench'||activeView==='spin'){stop();clearTimeout(settingsTimer);settingsTimer=setTimeout(draw,120)}});
document.addEventListener('bench-winding-input',()=>{
 if(activeView!=='bench' && activeView!=='spin')return;
 leaveFlip();stop();clearTimeout(settingsTimer);settingsTimer=setTimeout(draw,100);
});
for(const [id] of settings)el(id).oninput=()=>{leaveFlip();stop();clearTimeout(settingsTimer);settingsTimer=setTimeout(draw,100)};el('view').onchange=draw;
function scrubTo(value){
 leaveFlip();beforePulse=false;stop();
 el('time').value=value;el('responseTime').value=el('time').value;
 draw();
}
for(const slider of [el('time'),el('responseTime')]){
 slider.oninput=()=>scrubTo(slider.value);
 slider.addEventListener('keydown',e=>{
  if(!data||!['ArrowRight','ArrowLeft'].includes(e.key))return;
  e.preventDefault();
  const step=inRecovery()?params.t1/200:.05;
  scrubTo(val('time')+(e.key==='ArrowRight'?step:-step));
 });
}
function page(view,acquisition){
 const spatial=spatialImaging.isView(view);
 spatialImaging.pause();
 if(view==='lesson'||view==='coilDesign'||spatial){
  stop();leaveFlip();
  if(view!=='lesson')nmrLesson.pause();
 }else{
  nmrLesson.pause();
  if(activeView!=='lesson')leaveFlip();
 }
 activeView=view;coilLab.placeWinding(view==='coilDesign');
 document.querySelector('main').classList.toggle('lesson-open',view==='lesson');
 document.querySelector('main').classList.toggle('coil-open',view==='coilDesign');
 el('coilControls').hidden=view!=='coilDesign';
 document.querySelector('main').classList.toggle('imaging-open',spatial);
 el('imaging').hidden=el('imageControls').hidden=!spatial;
 for(const name of ['bench','spin','lesson','coilDesign','projection','phaseEncoding']){
  if(!spatialImaging.isView(name))el(name).hidden=name!==view;
  el(name+'Tab').classList.toggle('active',name===view);
  el(name+'Tab').setAttribute('aria-pressed',String(name===view));
 }
 if(spatial)spatialImaging.open(view,acquisition);else if(view==='lesson')nmrLesson.open();else if(view==='coilDesign')coilLab.open();else draw();
}
el('imagePhantom').onclick=()=>page('phaseEncoding','series');
for(const view of ['bench','spin','lesson','coilDesign','projection','phaseEncoding'])el(view+'Tab').onclick=()=>page(view);
for(const id of ['beforeRefocus','afterRefocus','atEcho','adcClose']){
 el(id).onclick=()=>{
  const p=model();
  if(!p||!data)return;leaveFlip();el('spinWindow').value='echo';render();beforePulse=id==='beforeRefocus';
   const instant=id==='adcClose'?data.adcStarts[0]+1000*data.count/data.rate:id==='atEcho'?p.echo:p.ref;
  stop();el('time').value=instant.toFixed(3);draw();
 };
}
el('reset').onclick=()=>{fieldLab.restore(null);coilLab.reset();leaveFlip();el('spinWindow').value='echo';stop();settings.forEach(([id,label,min,max,step,initial])=>el(id).value=initial);probes={A:'T4',B:'out'};el('A').click();el('shape').value='disk';chooseMask('disk');el('upload').value='';el('importState').textContent='';el('time').value=11;el('view').value='envelope';page('bench')};

const timingPlot = el('timing').parentElement;
const lanes = [
 ['RF drive','w1_generator','for pulse'],['T/R gate','transmit_gate','return'],
 ['Attenuator gate','attenuation_gate','return'],['X phase encoding gradient','column_phase','duration ='],
 ['ADC gate','adc_clock','start =']
];
for (const [i, [label, name, prefix]] of lanes.entries()) {
 const button = document.createElement('button');
 button.className = 'lane-hit';
 button.title = 'Inspect '+label;
 button.setAttribute('aria-label',button.title);
 button.onclick = e => {
   if (i === 0 && e.detail) {
     const box = button.getBoundingClientRect(), b = timingBounds(box.width);
     const p=model(), windowMs=timeWindow(p.tr);
     const ms = windowMs.start+windowMs.span*(e.clientX-box.left-b.left)/(b.right-b.left);
     if (Math.abs(ms-model().ref) < .45) return showSource('RF drive · Refocusing pulse',name,button,'if pulse.start_s');
     if (Math.abs(ms-excite-p.tr) < .45) return showSource('RF drive · Next excitation',name,button,'if pulse.start_s');
     if (Math.abs(ms-excite) < .45) return showSource('RF drive · Excitation pulse',name,button,'if pulse.start_s');
   }
   showSource(label,name,button,prefix);
 };
 timingPlot.append(button);
}
function initialSource(){timingPlot.querySelector('[aria-label="Inspect ADC gate"]').click()}
el('reset').addEventListener('click',initialSource);
async function loadSources(){const r=await fetch("/stage1-source"); functions=await r.json(); initialSource()}
loadSources().catch(e=>el("modelStatus").textContent=e.message);
chooseMask('disk');
function openPacketView(){
 const labs={'#field':'fieldExperiment','#receiver':'receiverCharacterization','#gradient':'gradientDrivePanel'};
 if(labs[location.hash]){
  page(location.hash==='#gradient'?'projection':'bench');
  const container=el(labs[location.hash]);
  const details=container.matches('details')?container:container.querySelector('details');
  if(details)details.open=true;
  if(!document.documentElement.dataset.lab)requestAnimationFrame(()=>container.scrollIntoView({block:'center'}));
  return;
 }
 if(spatialImaging.isView(location.hash.slice(1))){page(location.hash.slice(1));return}
 if(location.hash==='#coil'){page('coilDesign');return}
 if(location.hash==='#nmr'){page('lesson');return}
 if(!['#vectors','#packets','#echo'].includes(location.hash))return;
 el('spinWindow').value='echo';
 stop();beforePulse=location.hash!=='#echo';el('time').value=excite+val('te')*(beforePulse ? .5 : 1);page('spin');
}
if(['#field','#receiver','#gradient','#echo','#vectors','#packets','#nmr','#coil','#projection','#phaseEncoding'].includes(location.hash))openPacketView();else draw();
window.addEventListener('hashchange',openPacketView);
window.addEventListener('resize',()=>{
 if(spatialImaging.isView(activeView))spatialImaging.render();
 else if(activeView==='coilDesign')coilLab.render();
 else if(activeView==='lesson')nmrLesson.render();
 else draw();
});
