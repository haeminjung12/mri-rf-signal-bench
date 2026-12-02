'use strict';
const fieldLab=(()=>{
 const get=id=>document.getElementById(id);
 const panel=get('fieldExperiment');
 const defaults={b0mT:3300000/42577,rfHz:3300000,shimXv:0,shimZv:0};
 const ids={b0mT:'fieldB0',rfHz:'fieldRf',shimXv:'fieldShimX',shimZv:'fieldShimZ'};
 const b0=get('fieldB0'),rfInput=get('fieldRf');
 Object.assign(b0,{min:'75',max:'80'});Object.assign(rfInput,{min:'3150',max:'3450'});
 let acquired=null,scan=null,scanKey='',lastBody='',version=0,pending=null,timer=null;
 function restore(field){
  ++version;pending?.abort();clearTimeout(timer);
  const values=field||defaults;
  for(const [key,id] of Object.entries(ids))get(id).value=key==='rfHz'?values[key]/1000:values[key];
  get('fieldEnabled').checked=Boolean(field);
  acquired=null;scan=null;lastBody='';scanKey='';
 }
 restore(null);
 function read(){
  const field={};
  for(const [key,id] of Object.entries(ids))field[key]=get(id).valueAsNumber*(key==='rfHz'?1000:1);
  field.loHz=get('lo').valueAsNumber*1000;
  const {fixedReadV,...calibration}=gradientDrive.controls();field.gradientDrive=calibration;
  return field;
 }
 function configuration(){return get('fieldEnabled').checked?read():null}
 function write(c,value,x,y,align='left'){
  c.font='11px Menlo,monospace';c.fillStyle=ink.axis;c.textAlign=align;c.fillText(value,x,y);
 }
 function chart(id,pairs,xTitle,yTitle,{normalized=false,half=false,selected=null}={}){
  const [c,w,h]=surface(id),left=54,right=w-14,top=22,bottom=h-36;
  line(c,[[left,top],[left,bottom],[right,bottom]],ink.axis,1);
  write(c,yTitle,left,13);write(c,xTitle,(right+left)/2,h-3,'center');
  if(!pairs?.length)return;
  const first=pairs[0][0],last=pairs.at(-1)[0],span=last-first||1;
  const max=pairs.reduce((value,p)=>Math.max(value,p[1]),0);
  const full=normalized?1:max||1;
  const x=f=>left+(f-first)*(right-left)/span,y=v=>bottom-v*(bottom-top)/full;
  if(half){c.setLineDash([3,3]);line(c,[[left,y(.5)],[right,y(.5)]],ink.axis,.7);c.setLineDash([]);write(c,'0.5',left-5,y(.5)+3,'right')}
  write(c,normalized?'1':Number(full.toPrecision(3)).toString(),left-5,top+4,'right');
  write(c,'0',left-5,bottom+3,'right');
  const path=pairs.map(([f,v])=>[x(f),y(normalized?(max?v/max:0):v)]);
  line(c,path,ink.voltage,1.7);
  write(c,(first/1000).toFixed(2),left,bottom+14);
  write(c,(last/1000).toFixed(2),right,bottom+14,'right');
  if(selected!==null&&selected>=first&&selected<=last){
   line(c,[[x(selected),top],[x(selected),bottom]],ink.cursor,.8);
  }
 }
 function render(){
  if(!panel.open||get('bench').hidden)return;
  const selected=rfInput.valueAsNumber*1000;
  chart('fieldSweepPlot',scan,'W1 (kHz)','Echo at TE (µV)',{selected});
  const values=acquired?.spectrumUv||[],freq=acquired?.spectrumHz||[];
  const extent=Math.max(1500,(acquired?.linewidthHz||0)*2);
  const pairs=[];
  freq.forEach((hz,i)=>{if(Math.abs(hz-Math.abs(acquired.ifHz))<=extent)pairs.push([hz,values[i]])});
  chart('fieldSpectrum',pairs,'IF (kHz)','Magnitude / peak',{normalized:true,half:true});
  const width=acquired?.linewidthHz;
  get('fieldWidth').value=acquired?(Number.isFinite(width)?'FWHM '+width.toFixed(1)+' Hz · '+acquired.linewidthPpm.toFixed(1)+' ppm':'FWHM unavailable')+
   ' · TE '+acquired.teMs+' ms · '+acquired.windowMs+' ms record':'';
  if(scan?.length){
   const peak=scan.reduce((a,b)=>a[1]>=b[1]?a:b);
   get('fieldPeak').value=peak[1]>0?'Largest sampled echo at '+(peak[0]/1000).toFixed(3)+' kHz':'No echo detected';
  }else get('fieldPeak').value='';
 }
 async function measure(sweep=false){
  if(!panel.open||get('bench').hidden)return;
  const ticket=++version;pending?.abort();pending=new AbortController();
  if(!Object.values(ids).every(id=>get(id).validity.valid)){
   scan=null;acquired=null;lastBody='';render();
   get('fieldStatus').textContent='Enter a valid field, frequency and shim voltage.';return;
  }
  const {params,coil,referenceArea}=benchExperiment();
  const field=read();
  const request={field,base:{...params,referenceArea},coil,mask:mask.map(Number).join('')};
  // Only the W1 marker can move without changing an already measured sweep.
  const key=JSON.stringify({...request,field:{...field,rfHz:0}});
  if(key!==scanKey){scan=null;scanKey=key;render()}
  if(sweep){
   const start=get('fieldStart').valueAsNumber*1000,stop=get('fieldStop').valueAsNumber*1000;
   const step=get('fieldStep').valueAsNumber,intervals=Math.round((stop-start)/step);
   if(!(start>=3150000&&stop<=3450000&&step>=1&&intervals>=2&&intervals<=120&&stop-start>=20&&stop-start<=100000&&
        Math.abs(stop-start-intervals*step)<.001)){
    get('fieldStatus').textContent='Use 3–121 equally spaced frequencies and a 20 Hz–100 kHz span inside the W1 range.';return;
   }
   request.sweep={centerHz:(start+stop)/2,spanHz:stop-start,count:intervals+1};
  }
  const body=JSON.stringify(request);
  if(!sweep&&body===lastBody&&acquired){get('fieldStatus').textContent='';render();return}
  get('fieldStatus').textContent=sweep?'Sweeping W1…':'Acquiring echo…';
  try{
   const response=await fetch('/field-lab',{method:'POST',headers:{'Content-Type':'application/json'},body,signal:pending.signal});
   if(!response.ok)throw Error(await response.text());
   const measured=await response.json();if(ticket!==version)return;
   acquired=measured;delete request.sweep;lastBody=JSON.stringify(request);
   if(sweep)scan=measured.sweep;
   get('fieldStatus').textContent='';render();
  }catch(error){if(ticket===version&&error.name!=='AbortError'){lastBody='';acquired=null;get('fieldStatus').textContent=error.message;render()}}
 }
 function refresh(){clearTimeout(timer);if(panel.open)timer=setTimeout(()=>measure(),100)}
 panel.ontoggle=()=>{if(panel.open)refresh()};
 panel.addEventListener('input',e=>{
  if(['fieldStart','fieldStop','fieldStep'].includes(e.target.id)){
   ++version;pending?.abort();scan=null;render();refresh();return;
  }
  if(Object.values(ids).includes(e.target.id)&&!e.target.validity.valid){refresh();return}
  refresh();
  if(configuration()||e.target.id==='fieldEnabled')document.dispatchEvent(new Event('field-settings-change'));
 });
 get('runFieldSweep').onclick=()=>{clearTimeout(timer);measure(true)};
 get('fieldSweepPlot').onclick=e=>{
  if(!scan?.length)return;
  const rect=e.currentTarget.getBoundingClientRect(),fraction=(e.clientX-rect.left-54)/(rect.width-68);
  if(fraction<0||fraction>1)return;
  const point=scan[Math.round(fraction*(scan.length-1))];rfInput.value=point[0]/1000;
  rfInput.dispatchEvent(new Event('input',{bubbles:true}));
 };
 return {configuration,restore,refresh,render};
})();
