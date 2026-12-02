'use strict';
const spatialImaging=(()=>{
 const get=id=>document.getElementById(id);
 const rail=get('imageControls'),axes=['x','y','z'];
 const kReferenceUv=10000; // 0 dB = 10 mV at the modeled receiver on every scan.
 function kBrightness(uv){
  if(uv<=0)return 0;
  return Math.max(0,Math.min(1,1+20*Math.log10(uv/kReferenceUv)/60));
 }
 const sessions={projection:{key:'',records:[],index:0},phaseEncoding:{key:'',records:[],index:2}};
 let componentEdit=false, resolutionEdit=false, firstImagingView=true;
 let lastReadGradient=18.789487;
 const storedFields=['records','readStrengths','acquisitionHistory'];
 for(const session of Object.values(sessions))session.sets=new Map();
 let mode='projection',data=null,generation=0,controller=null,animation=null;
 function number(name,label,min,max,step,initial){
  const field=document.createElement('input');
  field.type='number';field.required=name!=='resolutionMm';field.id='im-'+name;field.min=min;field.max=max;
  field.step=step;field.defaultValue=initial;field.setAttribute('aria-label',label);
  return field;
 }
 function setting(parent,name,label,min,max,step,value){
  const row=document.createElement('label');row.className='image-edit';
  row.append(label,number(name,label,min,max,step,value));get(parent).append(row);
 }
 for(const axis of axes)setting('zSliceSettings','sliceG'+axis,'Slice G'+axis+' (mT/m)',-30,30,'any',axis==='z'?8:0);
 setting('zSliceSettings','offsetHz','RF center offset (Hz)',-20000,20000,'any',0);
 setting('zSliceSettings','bandwidth','Ideal RF bandwidth (Hz)',50,4000,'any',681.232);
 setting('imageScanControls','index','Projection angle (°)',0,360,'any',0);
 setting('imageScanControls','receiverBw','Receiver BW (kHz)',4,32,.5,16);
 setting('imageScanControls','readMs','Acquisition time (ms)',.5,16,.1,2);
 setting('imageScanControls','resolutionMm','Readout resolution (mm)',.01,500,'any',.625);
 setting('imageScanControls','rampMs','Gradient ramp (ms)',0,1,.05,.5);
 setting('imageScanControls','readG','Readout G (mT/m)',0,40,'any',18.789487);
 const readComponents=document.createElement('div');
 readComponents.id='readComponents';get('imageScanControls').append(readComponents);
 for(const axis of ['x','z'])setting('readComponents','read'+axis,'Readout G'+axis+' (mT/m)',-40,40,'any',axis==='z'?18.789487:0);
 for(const spec of [['drive','Excitation W1 (V peak)',0,5,.001,1],['phase','Phase (°)',-180,180,1,0],
   ['width','Excitation duration (ms)',.1,2,.05,.5],['refWidth','Refocusing duration (ms)',.1,2,.05,.5],
   ['refDrive','Refocusing W1 (V peak)',0,5,.001,1]])setting('imageRfControls',...spec);
 setting('shotControls','teMs','Echo time (ms)',6,200,.1,10);
 setting('shotControls','trMs','Repetition time (ms)',22,5000,.5,1000);
 setting('shotControls','averages','Averages',1,64,1,1);
 setting('shotControls','noiseRmsUv','ADC noise (µV RMS)',0,10000,'any',50);
 get('imageDetails').ontoggle=()=>render();
 function context(){
  const spatial={excitation:'volume',gradientDrive:gradientDrive.controls()};
  for(const key of ['drive','phase','width','refWidth','refDrive','readMs','readG','receiverBw','rampMs','teMs','trMs','averages','noiseRmsUv'])
   if(!get('im-'+key).disabled)spatial[key]=get('im-'+key).valueAsNumber;
  if(resolutionEdit)spatial.resolutionMm=get('im-resolutionMm').valueAsNumber;
  spatial.steadyState=get('im-steadyState').checked;
  if(get('sliceEnabled').checked){
   spatial.excitation='slice';
   for(const a of axes){
    spatial['g'+a]=get('im-sliceG'+a).valueAsNumber;
    spatial['d'+a]=spatial.width;
   }
   spatial.offsetHz=get('im-offsetHz').valueAsNumber;
   spatial.bandwidth=get('im-bandwidth').valueAsNumber;
  }
  const {params,coil,referenceArea,field}=benchExperiment();
  const {adcOffset,...imagingParams}=params; // The scope window is independent of the encoded readout.
  return {spatial,coil,...(field?{field}:{}),base:{...imagingParams,referenceArea},mask:mask.map(Number).join('')};
 }
 function scanKey(ctx){
  const spatial={...ctx.spatial};
  if(mode==='projection'||Object.hasOwn(spatial,'resolutionMm'))delete spatial.readG;
  if(mode==='projection'){
   delete spatial.resolutionMm;
   const {fixedReadV,...calibration}=spatial.gradientDrive;spatial.gradientDrive=calibration;
  }
  return JSON.stringify({...ctx,spatial});
 }
 function buttons(busy){
  get('saveScan').disabled=busy||!data?.records.length;
  for(const id of ['acquireOne','acquireSeries','clearImage','storedScan'])get(id).disabled=busy;
 }
 async function update(action='inspect'){
  const ticket=++generation;controller?.abort();controller=new AbortController();
  const requestedMode=mode,sess=sessions[mode],ctx=context();
  const cartesian=mode==='phaseEncoding';
  const key=scanKey(ctx);
  const index=get('im-index').valueAsNumber;
  const invalid=(resolutionEdit&&!Number.isFinite(ctx.spatial.resolutionMm))||[...rail.querySelectorAll('input')].some(field=>!field.disabled&&!field.validity.valid);
  if(invalid){buttons(true);get('imageStatus').textContent='Check the parameter range. Showing the last calculated view.';return}
  buttons(true);
  get('imageStatus').textContent='Computing…';
  const stored=sess.sets.get(key);
  const records=action==='clear'?[]:stored?.records??[];
  const readStrengths=action==='clear'?[]:stored?.readStrengths??[];
  const readVector=!cartesian&&componentEdit?[get('im-readx').valueAsNumber,0,get('im-readz').valueAsNumber]:null;
  try{
   let result=action?.verified;
   if(!result){
    const r=await fetch('/imaging',{method:'POST',headers:{'Content-Type':'application/json'},signal:controller.signal,
     body:JSON.stringify({...ctx,mode,index,records,readStrengths,acquisitionHistory:action==='clear'?null:stored?.acquisitionHistory,readVector,action:action==='clear'?'inspect':action})});
    if(!r.ok)throw Error(await r.text());
    result=await r.json();
   }
   if(ticket!==generation||mode!==requestedMode)return;
   data=result;data.spin.local=unpack(data.spin.vectors);
   data.spin.localZ=unpack(data.spin.zVectors);
   if(data.spin.fieldSliceMap)data.spin.fieldSliceMap.xyz=unpack(data.spin.fieldSliceMap.vectors);
   get('spinMapTitle').textContent=result.excitation==='slice'?'Water spins across the slice':'Voxel magnetization';
   if(result.excitation==='slice'){
    get('sliceGeometry').value='Center '+result.offset.toFixed(2)+' mm · thickness '+result.thickness.toFixed(2)+' mm';
    get('sliceTiming').textContent=(cartesian?'Phase axis '+axisLabel(result.u)+' · ':'')+'Read axis '+axisLabel(result.readDir);
   }
   data.mapSites=mapSites(result);gradientDrive.render(result.gradientDrive);
   if(result.records.length)sess.sets.set(key,Object.fromEntries(storedFields.map(name=>[name,result[name]])));
   else if(action==='clear')sess.sets.delete(key);
   Object.assign(sess,{key,records:result.records,index:result.index,experiment:{...ctx,spatial:{...ctx.spatial,readG:result.readG}}});
   if(result.readG>0)lastReadGradient=result.readG;
   get('im-readG').value=result.readG;
   if(!resolutionEdit)get('im-resolutionMm').value=result.readPixel===null?'':Number(result.readPixel.toPrecision(8));
   get('readGeometry').value=result.reference?'Zero gradient · unencoded echo':'Readout FOV '+Number(result.readFov.toFixed(2))+' mm';
   const acquisition=result.receiverAcquisition;
   get('spectralSnr').value=ctx.spatial.noiseRmsUv===0?'Receiver noise off':
    Number.isFinite(acquisition?.spectralSnr)?'Spectral SNR '+acquisition.spectralSnr.toFixed(1):'';
   get('scanSpins').title='Magnetization relative to equilibrium on the final repetition. Drag to rotate. Scroll to zoom.';
   get('receiverView').title=acquisition.averages>1?'Coherent mean of '+acquisition.averages+' receiver records':'One receiver record';
   if(!cartesian){
    get('im-index').value=result.index;
    for(const a of ['x','z'])get('im-read'+a).value=Number((result.readG*result.readDir[axes.indexOf(a)]).toFixed(8));
   }
   componentEdit=false;
   const recall=get('storedScan');recall.replaceChildren(new Option('Recall acquisition',''));
   for(const [step] of sess.records)recall.add(new Option(cartesian?'Line '+step:step===-1?'Zero-gradient reference':formatAngle(step),String(step)));
   recall.value=result.recorded?String(result.reference?-1:result.index):'';
   const projections=sess.records.filter(([idx])=>idx>=0).length;
   get('imageSummary').value=cartesian?sess.records.length+' / '+result.n+' lines acquired':projections+(projections===1?' projection acquired':' projections acquired')+(sess.records.some(([idx])=>idx===-1)?' · reference saved':'');
   get('reconEmpty').textContent=(cartesian?result.records.length:projections)?'':cartesian?'Acquire a line':'Acquire a projection';
   get('imageStatus').textContent='';buttons(false);
   if(result.reference||result.gradientDrive?.fixed)get('acquireSeries').disabled=true;
   get('acquireOne').textContent=cartesian?'Acquire line':result.reference?'Acquire reference':'Acquire projection';
   render();
  }catch(e){
   if(ticket!==generation||e.name==='AbortError')return;
   get('imageStatus').textContent=e.message+(data?' Showing the last calculated view.':'');buttons(true);
  }
 }
 function axisLabel(vector){
  for(const [i,a] of axes.entries())if(Math.abs(vector[i])>1-1e-7)
   return (vector[i]<0?'−':'+')+a.toUpperCase();
  return '('+vector.map(v=>Number(v.toFixed(2))).join(', ')+')';
 }
 function formatAngle(angle){return Number(angle.toFixed(2))+'°'}
 function text(c,s,x,y,color=ink.axis,align='left'){
  c.fillStyle=color;c.font='11px Menlo,monospace';c.textAlign=align;c.fillText(s,x,y);c.textAlign='left';
 }
 function grayFrame(id,labels,aspect=1){
  const [c,w,h]=surface(id),s=Math.min(w-68,h-25),width=s/Math.max(1,aspect),height=s*Math.min(1,aspect);
  const l=(w-width)/2,top=3+(s-height)/2;
  text(c,labels[0],w/2,h-5,ink.axis,'center');text(c,labels[1],l-4,top+11,ink.axis,'right');
  if(labels[2])text(c,labels[2],l-4,top+height,ink.axis,'right');
  return {c,l,top,width,height};
 }
 function grayRow(c,values,offset,nx,max,l,y,width,height){
  const cellW=width/nx;
  for(let i=0;i<nx;i++){
   const v=values[offset+i];
   if(v===null)c.fillStyle='#dce1e4';
   else {const g=Math.round(240*Math.max(0,Math.min(1,v/(max||1))));c.fillStyle='rgb('+g+','+g+','+g+')'}
   c.fillRect(l+i*cellW,y,cellW+.4,height+.4);
  }
 }
 function gray(id,values,nx,ny,max,labels,selected=-1,aspect=1){
  const frame=grayFrame(id,labels,aspect),{c,l,top,width,height}=frame,cellH=height/ny;
  for(let j=0;j<ny;j++)grayRow(c,values,j*nx,nx,max,l,top+j*cellH,width,cellH);
  if(selected>=0){c.strokeStyle='#cb752b';c.lineWidth=1.5;c.strokeRect(l,top+selected*cellH,width,Math.max(1,cellH))}
  return frame;
 }
 function projectionProfile(leftLabel,rightLabel){
  const [c,w,h]=surface('profileImage'),l=54,r=w-10,top=14,b=h-27;
  const limit=data.whiteLevel*data.n;
  line(c,[[l,top],[l,b],[r,b]],ink.axis,1);
  c.save();c.beginPath();c.rect(l,top,r-l,b-top);c.clip();
  line(c,data.projection.map((v,i)=>[l+(r-l)*i/(data.projection.length-1),b-(b-top)*v/limit]),ink.rf,1.8);
  c.restore();
  text(c,voltageLabel(limit),l-3,top+6,ink.axis,'right');text(c,leftLabel,l,h-8);text(c,rightLabel,r,h-8,ink.axis,'right');
  if(data.projection.some(v=>v>limit))text(c,'Clipped',r,12,ink.axis,'right');
 }
 function rawWindow(acquisition,t){
  const samples=acquisition.rawUv;
  const dwell=1000/acquisition.sampleRateHz;
  const visible=Math.min(samples.length,61);
  const center=Math.round((t-acquisition.startMs)/dwell);
  const first=Math.max(0,Math.min(samples.length-visible,center-Math.floor(visible/2)));
  return {first,last:first+visible-1,dwell};
 }
 function voltageLabel(uv){
  return Math.abs(uv)>=1000?Number((uv/1000).toPrecision(3))+' mV':Number(uv.toPrecision(3))+' µV';
 }
 function receiverPlot(time){
  const acq=data.receiverAcquisition,view=get('receiverView').value;
  const [c,w,h]=surface('imageEcho'),l=55,r=w-9,top=19,b=h-23;
  const limit=Number(get('receiverScale').value);
  const spectrum=view==='spectrum',base=spectrum?b:(top+b)/2;
  const ys=(b-top)/(spectrum?limit:2*limit),y=v=>base-v*ys;
  let leftLabel,rightLabel,cursor=null,clipped=false;
  line(c,[[l,top],[l,b],[r,b]],ink.axis,1);
  if(!spectrum)line(c,[[l,base],[r,base]],scopeGrid,1);
  text(c,voltageLabel(limit),l-4,top+5,ink.axis,'right');
  if(!spectrum)text(c,voltageLabel(-limit),l-4,b,ink.axis,'right');
  c.save();c.beginPath();c.rect(l,top,r-l,b-top);c.clip();
  function trace(values,x,color,dots=false){
   const points=values.map((v,i)=>{if(Math.abs(v)>limit)clipped=true;return [x(i),y(v)]});
   line(c,points,color,1.5);
   if(dots)for(const [px,py] of points){
    c.fillStyle=color;c.beginPath();c.arc(px,py,1.6,0,2*Math.PI);c.fill();
   }
  }
  if(view==='iq'){
   const dt=data.readMs/data.readCount;
   const x=i=>l+(r-l)*i/data.readCount;
   trace(data.echo.map(z=>z[0]),x,ink.rf,true);trace(data.echo.map(z=>z[1]),x,ink.voltage,true);
   leftLabel=data.start.toFixed(3)+' ms';rightLabel=(data.start+data.readMs).toFixed(3)+' ms';
   cursor=l+(r-l)*(time-data.start)/data.readMs;
   get('imageEcho').setAttribute('aria-label','Recovered complex samples after IF passband selection; dwell '+dt.toFixed(4)+' ms');
  }else if(acq&&spectrum){
   const end=(acq.spectrumUv.length-1)*acq.binHz;
   const x=hz=>l+(r-l)*hz/end;
   const [low,high]=acq.passbandHz;
   c.fillStyle='#e0edef';c.fillRect(x(low),top,x(high)-x(low),b-top);
   trace(acq.spectrumUv,i=>x(i*acq.binHz),ink.voltage);
   leftLabel='0 kHz';rightLabel=(end/1000).toFixed(0)+' kHz';
   get('imageEcho').setAttribute('aria-label','FFT magnitude of the real IF record, selected passband '+low+' to '+high+' Hz');
  }else if(acq){
   const {first,last,dwell}=rawWindow(acq,time);
   const sampleX=i=>l+(r-l)*i/Math.max(1,last-first);
   trace(acq.rawUv.slice(first,last+1),sampleX,ink.voltage,true);
   leftLabel=(acq.startMs+first*dwell).toFixed(3)+' ms';rightLabel=(acq.startMs+last*dwell).toFixed(3)+' ms';
   cursor=sampleX((time-acq.startMs)/dwell-first);
   get('imageEcho').setAttribute('aria-label','Real IF OUT samples '+first+' to '+last+' at '+acq.sampleRateHz+' samples per second');
  }
  if(cursor!==null&&cursor>=l&&cursor<=r)line(c,[[cursor,top],[cursor,b]],ink.cursor,1);
  c.restore();
  if(leftLabel!==undefined){text(c,leftLabel,l,h-6);text(c,rightLabel,r,h-6,ink.axis,'right')}
  if(clipped)text(c,'Clipped',l+3,12,ink.axis);
  if(spectrum&&acq){
   text(c,acq.passbandHz.map(hz=>Number((hz/1000).toFixed(2))).join('–')+' kHz',r,12,ink.axis,'right');
  }else if(view==='iq'){
   text(c,'I',r-25,12,ink.rf);text(c,'Q',r-9,12,ink.voltage);
  }else if(acq&&(time<data.start||time>=data.start+data.readMs)){
   text(c,time<data.start?'First ADC samples':'Last ADC samples',r,12,ink.axis,'right');
  }
 }
 get('receiverView').onchange=get('receiverScale').onchange=()=>{
  if(data)receiverPlot(val('time'));
 };
 // Preserve the signed acquisition for recall. Its Radon orientation repeats
 // after 180°, with the detector coordinate reversed.
 function canonicalAngle(angle){return Number((angle%180).toFixed(8))%180}
 function bandEnd(i){
  const profiles=data.profiles;
  return Math.min(profiles[i][0]+data.projectionStepDeg,profiles[i+1]?.[0]??180);
 }
 function sinogram(){
  const {c,l,top,width,height}=grayFrame('acquiredImage',['Position ±'+data.fov/2+' mm','180°','0°']);
  c.fillStyle='#dce1e4';c.fillRect(l,top,width,height);
  const selected=canonicalAngle(sessions.projection.index),scale=height/180;
  // Each acquired angle starts a detector row. Stop at the next shot or the
  // nominal angular step, whichever comes first, so sparse scans retain gaps.
  for(const [i,[angle,profile]] of data.profiles.entries()){
   const end=bandEnd(i),y=top+(180-end)*scale,rowHeight=(end-angle)*scale;
   grayRow(c,profile,0,profile.length,data.whiteLevel*data.n,l,y,width,rowHeight);
   if(!data.reference&&angle===selected){
    c.fillStyle=ink.cursor;c.fillRect(l+width+2,y+rowHeight/2-1,5,2);
   }
  }
  get('acquiredImage').setAttribute('aria-label','Sinogram of acquired magnitude projections from 0 to 180 degrees. Gray gaps mark missing angles.');
 }
 const scopeGrid='#bfc5c7';
 const dot3=(a,b)=>a[0]*b[0]+a[1]*b[1]+a[2]*b[2];
 function nearest(times,t){
  let lo=0,hi=times.length-1;
  while(lo<hi){const mid=(lo+hi)>>1;if(times[mid]<t)lo=mid+1;else hi=mid}
  return lo>0&&t-times[lo-1]<times[lo]-t?lo-1:lo;
 }
 function spinFrameAt(time){
  // A future snapshot can already include the RF rotation or the next gradient edge.
  const index=nearest(data.spin.times,time);
  return index>0&&data.spin.times[index]>time?index-1:index;
 }
 function kSpace(frame){
  const n=data.n,m=data.readCount;
  const values=Array(n*m).fill(null);
  for(const [step,echo] of data.records)for(const [i,z] of echo.entries()){
   values[(n/2-1-step)*m+i]=kBrightness(Math.hypot(...z));
  }
  const readAxis='k '+axisLabel(data.v);
  const echoFrame=data.spin.frames[nearest(data.spin.times,excite+data.teMs)];
  const center=echoFrame.slice(4,7),biasU=dot3(center,data.u)-data.kPhase,biasV=dot3(center,data.v);
  const k=frame.slice(4,7),ku=dot3(k,data.u),kv=dot3(k,data.v);
  const labels=[readAxis+'  '+Math.round(data.k[0]+biasV)+' … '+Math.round(data.k.at(-1)+biasV)+' cycles/m',
                'k '+axisLabel(data.u)+' '+Math.round(biasU+750),String(Math.round(biasU-800))];
  const {c,l,top,width,height}=gray('acquiredImage',values,m,n,1,labels,n/2-1-sessions[mode].index);
  const col=(kv-biasV-data.k[0])/(data.k[1]-data.k[0]),row=n/2-1-(ku-biasU)*data.fov/1000;
  const x=l+(col+.5)*width/m,y=top+(row+.5)*height/n;
  if(x>=l&&x<=l+width&&y>=top&&y<=top+height){
   c.beginPath();c.arc(x,y,4,0,Math.PI*2);c.fillStyle='#067b8c';c.fill();c.strokeStyle='white';c.stroke();
  }
  get('acquiredImage').setAttribute('aria-label','Current k-space position '+ku.toFixed(2)+', '+kv.toFixed(2)+' cycles/m');
 }
 function radialKSpace(frame){
  const [c,w,h]=surface('radialPlot'),cx=w/2,cy=h/2-5,r=Math.min(w-84,h-38)/2;
  const echoFrame=data.spin.frames[nearest(data.spin.times,excite+data.teMs)];
  const center=echoFrame.slice(4,7),bias=[dot3(center,data.u),dot3(center,data.v)];
  const spacingPerGradient=data.spin.gamma*1e-6*data.readMs/data.readCount;
  const kAt=(i,strength)=>(i-Math.floor(data.readCount/2))*spacingPerGradient*strength;
  const maxG=Math.max(data.readG,...data.readStrengths.map(pair=>pair[1]));
  const limit=Math.max(1,Math.abs(bias[0]),Math.abs(bias[1]))+Math.abs(kAt(0,maxG));
  const point=(ku,kv)=>[cx+r*kv/limit,cy-r*ku/limit];
  line(c,[[cx-r,cy],[cx+r,cy]],ink.axis,1);
  line(c,[[cx,cy-r],[cx,cy+r]],ink.axis,1);
  const axial=data.u[0]===1&&data.v[2]===1;
  text(c,axial?'kX':'kᵤ',cx+5,cy-r+9);
  text(c,axial?'kZ':'kᵥ',cx+r+3,cy-2);
  function spoke(angle,strength,color){
   const theta=angle*Math.PI/180;
   const points=[0,data.readCount-1].map(i=>point(bias[0]+kAt(i,strength)*Math.sin(theta),bias[1]+kAt(i,strength)*Math.cos(theta)));
   line(c,points,color,1.5);
  }
  if(!data.recorded&&!data.reference){
   c.setLineDash([3,3]);spoke(data.index,data.readG,scopeGrid);c.setLineDash([]);
  }
  const strengths=new Map(data.readStrengths);
  for(const [angle,samples] of data.records){
   if(angle<0)continue;
   const theta=angle*Math.PI/180,strength=strengths.get(angle);
   const at=q=>point(bias[0]+q*Math.sin(theta),bias[1]+q*Math.cos(theta));
   const halfStep=spacingPerGradient*strength/2;
   samples.forEach((z,i)=>{
    const shade=Math.round(218-200*kBrightness(Math.hypot(...z)));
    const q=kAt(i,strength);
    line(c,[at(q-(i?halfStep:0)),at(q+(i+1<samples.length?halfStep:0))],'rgb('+shade+','+shade+','+shade+')',2);
   });
  }
  const k=frame.slice(4,7),ku=dot3(k,data.u),kv=dot3(k,data.v);
  const [x,y]=point(ku,kv);
  if(Math.max(Math.abs(ku),Math.abs(kv))<=limit){
   c.fillStyle=ink.cursor;c.beginPath();c.arc(x,y,3.5,0,2*Math.PI);c.fill();
  }
  text(c,'cycles/m · |S| −60…0 dB re 10 mV',cx,h-4,ink.axis,'center');
 }
 // The class model integrates an X–Z water mask through a uniform depth.
 function classMapSites(result,spacing,stride){
  const spin=result.spin,columns=new Map(),sites=[];
  spin.sites.forEach((site,j)=>{
   const row=Math.floor(site/result.n),col=site%result.n;
   const key=Math.floor(row/stride)+','+Math.floor(col/stride);
   const distance=(row%stride-1)**2+(col%stride-1)**2;
   const score=spin.weights[j]/(1+.05*distance);
   if(!columns.has(key)||columns.get(key).score<score)columns.set(key,{j,score});
  });
  const layers=Math.max(1,Math.round(result.thickness/spacing));
  for(const {j} of columns.values()){
   for(let i=0;i<layers;i++){
    const depth=result.thickness*((i+.5)/layers-.5);
    sites.push({j,pos:spin.positions[j].map((v,a)=>v+depth*result.normal[a])});
   }
  }
  return sites;
 }
 function mapSites(result){
  const stride=3,spacing=result.fov/result.n*stride;
  const spin=result.spin;
  const sites=result.excitation==='slice' ? result.cloud.map((pos,j)=>({pos,j,
   inSlice:Math.abs(dot3(pos,result.normal)-result.offset)<=result.thickness/2+1e-9
  })) : classMapSites(result,spacing,stride);
  const staticField=spin.fieldSliceMap?.staticFieldUt??spin.staticFieldUt;
  for(const site of sites)site.staticUt=staticField?.[site.j]??0;
  const gradients=new Map();
  for(const frame of result.spin.frames){
   const g=frame.slice(1,4);gradients.set(g.join(','),g);
  }
  let fieldLimit=0;
  for(const g of gradients.values())for(const {pos,staticUt} of sites)
   fieldLimit=Math.max(fieldLimit,Math.abs(dot3(g,pos)+staticUt));
  return {sites,spacing,fieldLimit};
 }
 const mapCanvas=get('scanSpins');
 let mapYaw=-.64,mapTilt=.43,zoom=1,orbit=null;
 function rotateMap(dx,dy){
  mapYaw+=dx;mapTilt=Math.max(-1.5,Math.min(1.5,mapTilt+dy));
 }
 function zoomMap(factor){zoom=Math.max(.4,Math.min(4,zoom*factor))}
 function refreshMap(){
  if(data&&!get('imaging').hidden)drawVoxelMap(spinFrameAt(val('time')));
 }
 mapCanvas.onpointerdown=e=>{
  if(!e.isPrimary||e.button!==0)return;
  orbit=[e.clientX,e.clientY];mapCanvas.setPointerCapture(e.pointerId);
 };
 mapCanvas.onpointermove=e=>{
  if(!orbit||!e.isPrimary)return;
  rotateMap((e.clientX-orbit[0])*.012,(e.clientY-orbit[1])*.012);
  orbit=[e.clientX,e.clientY];refreshMap();
 };
 mapCanvas.onlostpointercapture=mapCanvas.onpointercancel=mapCanvas.onpointerup=()=>{orbit=null};
 mapCanvas.addEventListener('wheel',e=>{
  e.preventDefault();
  zoomMap(Math.exp(-.002*e.deltaY*(e.deltaMode===1?16:e.deltaMode===2?mapCanvas.clientHeight:1)));
  refreshMap();
 },{passive:false});
 mapCanvas.onkeydown=e=>{
  switch(e.key){
   case 'ArrowLeft':rotateMap(-.15,0);break;
   case 'ArrowRight':rotateMap(.15,0);break;
   case 'ArrowUp':rotateMap(0,.15);break;
   case 'ArrowDown':rotateMap(0,-.15);break;
   case '+':case '=':zoomMap(1.25);break;
   case '-':zoomMap(.8);break;
   case '0':zoom=1;mapYaw=-.64;mapTilt=.43;break;
   default:return;
  }
  e.preventDefault();refreshMap();
 };
 function fieldColor(value,limit){
  const t=Math.max(-1,Math.min(1,value/(limit||1)));
  const from=[78,82,84],to=t<0?[35,82,183]:[186,79,14];
  return 'rgb('+from.map((v,i)=>Math.round(v+(to[i]-v)*Math.abs(t))).join(',')+')';
 }
 function sliceSiteMoment(site,spin,frame,index){
  if(!site.inSlice)return [0,0,1];
  const model=spin.sliceMap,[dx,dy,ex,ey,fx,fy,z,zx,zy]=model.components[index];
  // k is the sequence's refocused moment in cycles/m. Separate the phase
  // built up on each side of the pulse for each coherence pathway.
  const k=frame.slice(4,7),scale=2*Math.PI/1000;
  const effective=scale*dot3(site.pos,k);
  const after=frame[0]>=model.ref;
  const pre=after?scale*dot3(site.pos,model.pre):effective;
  const post=after?effective+pre:0;
  const c=Math.cos(pre),s=Math.sin(pre),cp=Math.cos(post),sp=Math.sin(post);
  const mx=(dx+ex)*c+(ey-dy)*s+fx,my=(dy+ey)*c+(dx-ex)*s+fy;
  return [mx*cp-my*sp,my*cp+mx*sp,z+zx*s+zy*c];
 }
 function drawVoxelMap(index){
  const [c,w,h]=surface('scanSpins'),{sites,spacing,fieldLimit}=data.mapSites;
  if(!sites.length){text(c,'No water voxels',w/2,h/2,ink.axis,'center');return}
  const spin=data.spin,frame=spin.frames[index],g=frame.slice(1,4);
  const project=v=>camera(...v,mapYaw,mapTilt);
  const projected=sites.map(site=>({site,p:project(site.pos)}));
  projected.sort((a,b)=>a.p[2]-b.p[2]);
  const xs=projected.map(s=>s.p[0]),ys=projected.map(s=>s.p[1]);
  const left=Math.min(...xs),right=Math.max(...xs),top=Math.min(...ys),bottom=Math.max(...ys);
  const scale=zoom*Math.min((w-16)/(right-left+1.8*spacing),(h-36)/(bottom-top+1.8*spacing));
  const cx=w/2-scale*(left+right)/2,cy=(h-22)/2-scale*(top+bottom)/2;
  const length=spacing*scale*.70,weightCount=spin.weights.length;
  c.save();c.beginPath();c.rect(0,0,w,h-23);c.clip();
  for(const {site,p} of projected){
   const {j,pos}=site;
   let moment;
   if(spin.fieldSliceMap){
    const offset=3*(index*sites.length+j);
    moment=spin.fieldSliceMap.xyz.subarray(offset,offset+3);
   }else if(spin.sliceMap){
    moment=sliceSiteMoment(site,spin,frame,index);
   }else{
    const i=index*weightCount+j,m0=spin.weights[j];
    moment=[spin.local[2*i]/m0,spin.local[2*i+1]/m0,spin.localZ[i]/m0];
   }
   const x=cx+p[0]*scale,y=cy+p[1]*scale;
   const color=fieldColor(dot3(g,pos)+site.staticUt,fieldLimit);
   // The full-length reference is the site's equilibrium M0 at every frame.
   if(length*Math.hypot(...moment)<2.5){
    c.fillStyle=color;c.fillRect(x-1,y-1,2,2);continue;
   }
   const [vx,vy,vz]=project(moment);
   const dx=vx*length,dy=vy*length;
   if(Math.hypot(dx,dy)<2.5){
    // A vector viewed end-on remains visible at its actual position.
    c.beginPath();c.arc(x,y,2,0,Math.PI*2);c.strokeStyle=color;c.stroke();
    if(vz>0){c.fillStyle=color;c.fillRect(x-.7,y-.7,1.4,1.4)}
   }else solidArrow(c,x-.38*dx,y-.38*dy,dx,dy,color,Math.max(1.6,Math.min(3.2,length*.13)));
  }
  c.restore();
  const ox=27,oy=h-21;
  for(const [i,name] of ['X','Y','Z'].entries()){
   const v=[0,0,0];v[i]=1;const [x,y]=project(v);
   solidArrow(c,ox,oy,14*x,14*y,ink.axis,1.5);
   text(c,name,ox+21*x,oy+19*y+4,ink.axis,'center');
  }
  if((spin.staticFieldUt||g.some(v=>v!==0))&&fieldLimit){
   const bar=Math.min(86,w*.27),x=w-bar-7;
   const ramp=c.createLinearGradient(x,0,x+bar,0);
   for(const t of [-1,0,1])ramp.addColorStop((t+1)/2,fieldColor(t,1));
   c.fillStyle=ramp;c.fillRect(x,h-18,bar,3);
   text(c,'ΔB (µT)',x-5,h-8,ink.axis,'right');
   text(c,'−'+Math.round(fieldLimit),x,h-3);text(c,'+'+Math.round(fieldLimit),x+bar,h-3,ink.axis,'right');
  }
 }
 function drawTransverseSum(frameIndex){
  if(!get('imageDetails').open)return;
  const spin=data.spin,count=spin.sites.length,net=spin.frames[frameIndex].slice(7,9);
  const localScale=Math.max(0,...spin.weights)||1,sumScale=spin.weights.reduce((sum,v)=>sum+v,0)||1;
  const [sc,sw,sh]=surface('spinSum'),radius=(sh-26)*.46,cy=radius+4;
  const stackX=sw*.30,sumX=sw*.70;
  for(const x of [stackX,sumX]){
   sc.strokeStyle=scopeGrid;sc.beginPath();sc.arc(x,cy,radius,0,2*Math.PI);sc.stroke();
   line(sc,[[x-radius,cy],[x+radius,cy]],scopeGrid,1);
   line(sc,[[x,cy-radius],[x,cy+radius]],scopeGrid,1);
  }
  for(let j=0;j<count;j++){
   const k=2*(frameIndex*count+j);
   solidArrow(sc,stackX,cy,radius*spin.local[k]/localScale,-radius*spin.local[k+1]/localScale,ink.packet,1.6);
  }
  solidArrow(sc,sumX,cy,net[0]*radius/sumScale,-net[1]*radius/sumScale,ink.net,3);
  text(sc,'Local',stackX,sh-5,ink.axis,'center');
  text(sc,'Sum',sumX,sh-5,ink.axis,'center');
 }
 function spinResponse(frameIndex){
  const frame=data.spin.frames[frameIndex];
  drawVoxelMap(frameIndex);drawTransverseSum(frameIndex);
  if(mode==='phaseEncoding')kSpace(frame);else if(get('imageDetails').open)radialKSpace(frame);

 }
 function timingWindow(){
  const first=Math.min(0,data.spin.times[0]),end=excite+data.trMs+1;
  const sequenceEnd=Math.max(excite+data.teMs+2,data.start+data.readMs+1);
  const lastStart=excite+data.trMs-1;
  // Long TR has an idle period. Compress only that part and mark both scale changes.
  if(lastStart-sequenceEnd>sequenceEnd*1.5){
   const fraction=t=>t<=sequenceEnd?.82*(t-first)/(sequenceEnd-first):
    t<lastStart?.82+.10*(t-sequenceEnd)/(lastStart-sequenceEnd):.92+.08*(t-lastStart)/(end-lastStart);
   const time=f=>f<=.82?first+f/.82*(sequenceEnd-first):
    f<.92?sequenceEnd+(f-.82)/.10*(lastStart-sequenceEnd):lastStart+(f-.92)/.08*(end-lastStart);
   return {first,end,fraction,time,displaySpan:(sequenceEnd-first)/.82,compressed:true};
  }
  return {first,end,displaySpan:end-first,fraction:t=>(t-first)/(end-first),time:f=>first+f*(end-first)};
 }
 function timeline(time){
  const [c,w,h]=surface('imageTiming'),l=53,r=w-20,top=16,b=h-24;
  const win=timingWindow(),{first,end}=win,x=ms=>l+(r-l)*win.fraction(ms);
  const lanes=data.excitation==='slice'?['RF','Gz','Gx','Gy','ADC']:['RF','Gx','Gz','ADC'];
  get('imageTiming').setAttribute('aria-label','Pulse sequence showing '+lanes.join(', ')+' at the shared playhead');
  const pitch=(b-top)/lanes.length,colors={RF:ink.rf,Gy:'#684d80',Gx:'#984f4d',Gz:'#387449',ADC:ink.axis};
  c.fillStyle='#e6ecee';c.fillRect(x(data.start),top,x(data.start+data.readMs)-x(data.start),b-top);

  const eventLevel=(events,t,left=false)=>events.reduce((sum,e)=>{
   if(left ? t<=e[1]||t>e[2] : t<e[1]||t>=e[2])return sum;
   return sum+e[3]+((e[4]??e[3])-e[3])*(t-e[1])/(e[2]-e[1]);
  },0);
  const lanePeak=events=>Math.max(1,...events.flatMap(e=>e.slice(1,3)).flatMap(t=>[Math.abs(eventLevel(events,t,true)),Math.abs(eventLevel(events,t))]));
  const gradientPeak=Math.max(...lanes.filter(lane=>lane.startsWith('G')).map(lane=>lanePeak(data.events.filter(e=>e[0]===lane))));
  text(c,'G ±'+Number(gradientPeak.toFixed(2))+' mT/m',6,12);
  for(const [i,lane] of lanes.entries()){
   const signed=lane.startsWith('G'),zero=top+pitch*(i+(signed?.5:.82)),amp=pitch*(signed?.43:.68);
   const events=data.events.filter(e=>e[0]===lane),max=signed?gradientPeak:lanePeak(events);
   const color=colors[lane];
   line(c,[[l,zero],[r,zero]],scopeGrid,.9);text(c,lane,6,zero+3,color);
   c.save();c.beginPath();c.rect(l,top,r-l,b-top);c.clip();
   const edges=[...new Set(events.flatMap(e=>[e[1],e[2]]))].sort((a,b)=>a-b);
   const path=[[l,zero]];
   for(const ms of edges){
    path.push([x(ms),zero-amp*eventLevel(events,ms,true)/max],[x(ms),zero-amp*eventLevel(events,ms)/max]);
   }
   path.push([r,zero]);line(c,path,color,1.8);c.restore();
  }
  const echo=excite+data.teMs,teLabel='TE '+data.teMs+' ms',trLabel='TR '+data.trMs+' ms';
  const trX=x(excite+data.trMs);
  const teRight=Math.min(x(echo)+c.measureText(teLabel).width/2,trX-c.measureText(trLabel).width-10);
  text(c,teLabel,teRight,12,ink.axis,'right');
  text(c,trLabel,trX,12,ink.axis,'right');
  c.setLineDash([4,3]);line(c,[[x(time),top],[x(time),b]],ink.cursor,1.4);c.setLineDash([]);
  if(win.compressed)text(c,'//',l+.87*(r-l),b+2,ink.axis,'center');
  text(c,first.toFixed(2)+' ms',l,h-5,ink.axis);text(c,end.toFixed(2)+' ms',r,h-5,ink.axis,'right');
  get('imageClock').value=time.toFixed(3)+' ms';
  const shared=get('time'),slider=get('imageTime');
  shared.min=first;shared.max=data.spin.end;shared.value=time;
  slider.min=first;slider.max=first+win.displaySpan*win.fraction(data.spin.end);
  slider.value=first+win.displaySpan*win.fraction(time);
  slider.setAttribute('aria-valuetext',time.toFixed(3)+' ms');

 }
 function render(dynamicOnly=false){
  if(!data||get('imaging').hidden)return;
  const readAxis=axisLabel(data.v);
  // Manual p. 89: +z to the right, +x up. Python stores rows in ascending u.
  const oriented=(values,columns)=>values.map((_,i)=>values[(data.n-1-Math.floor(i/columns))*columns+i%columns]);
  const time=Math.min(data.spin.end,Math.max(data.spin.times[0],val('time')));
  spinResponse(spinFrameAt(time));
  if(!dynamicOnly){
   if(mode==='projection'){
    if(data.reference){
     const [c,w,h]=surface('profileImage');text(c,'No spatial encoding',w/2,h/2,ink.axis,'center');
    }else{
     const half=data.readFov/2;
     projectionProfile('−'+half.toFixed(1)+' mm','+'+half.toFixed(1)+' mm');
    }
    sinogram();
   }
   const columns=mode==='phaseEncoding'?data.readCount:data.n, halfFov=(mode==='phaseEncoding'?data.readFov:data.fov)/2;
   gray('reconImage',oriented(data.recon,columns),columns,data.n,data.whiteLevel,[readAxis+' ±'+halfFov.toFixed(1)+' mm',axisLabel(data.u),axisLabel(data.u.map(v=>-v))],-1,data.fov/(2*halfFov));
  }
  receiverPlot(time);
  timeline(time);
 }
 function pause(){
  if(animation!==null)cancelAnimationFrame(animation);
  animation=null;get('imagePlay').textContent='▶ Play';
 }
 function seek(t){get('time').value=Math.min(t,data?.spin.end??t);render(true)}
 get('acquiredImage').onclick=e=>{
  if(!data||get('storedScan').disabled)return;
  const rect=e.target.getBoundingClientRect(),size=Math.min(rect.width-68,rect.height-25);
  const x=e.clientX-rect.left-(rect.width-size)/2,y=e.clientY-rect.top-3;
  if(x<0||x>=size||y<0||y>=size)return;
  if(mode==='phaseEncoding'){
   const step=data.n/2-1-Math.floor(y*data.n/size);
   if(sessions[mode].records.some(([idx])=>idx===step))recallScan(step);
  }else{
   const theta=Math.min(180-1e-10,180*(1-y/size));
   const band=data.profiles.find(([angle],i)=>angle<=theta&&theta<bandEnd(i));
   if(!band)return;
   const session=sessions.projection;
   const match=session.records.find(([angle])=>angle>=0&&canonicalAngle(angle)===band[0]);
   if(match)recallScan(!data.reference&&canonicalAngle(session.index)===band[0]&&data.recorded?session.index:match[0]);
  }

 };
 get('imageTime').oninput=e=>{
  if(!data)return;
  const win=timingWindow();pause();seek(win.time((e.target.valueAsNumber-win.first)/win.displaySpan));
 };
 get('imageEcho').onclick=e=>{
  if(!data)return;
  const rect=e.target.getBoundingClientRect();
  const fraction=Math.max(0,Math.min(1,(e.clientX-rect.left-55)/(rect.width-64)));
  if(get('receiverView').value==='spectrum')return;
  pause();
  if(get('receiverView').value==='if'&&data.receiverAcquisition){
   const acq=data.receiverAcquisition,{first,last,dwell}=rawWindow(acq,val('time'));
   seek(acq.startMs+(first+Math.round(fraction*(last-first)))*dwell);return;
  }
  const sample=Math.min(data.readCount-1,Math.round(fraction*data.readCount));
  seek(data.spin.adcTimes[sample]);
 };
 get('imageTiming').onclick=e=>{
  if(!data)return;const rect=e.target.getBoundingClientRect(),win=timingWindow();
  const fraction=Math.max(0,Math.min(1,(e.clientX-rect.left-53)/(rect.width-73)));
  pause();seek(win.time(fraction));
 };
 function play(start,end,speed){
  pause();seek(start);
  const wall=performance.now(),win=timingWindow(),initial=win.fraction(start);
  function step(now){
   const fraction=initial+(now-wall)*speed/win.displaySpan;
   const t=Math.min(end,win.time(fraction));seek(t);
   if(t>=end)pause();else animation=requestAnimationFrame(step);
  }
  get('imagePlay').textContent='Ⅱ Pause';animation=requestAnimationFrame(step);
 }
 get('imagePlay').onclick=()=>{
  if(animation!==null){pause();return}
  if(!data)return;
  const range=timingWindow(),start=val('time')>=data.spin.end-.001?range.first:val('time');
  play(start,data.spin.end,.001);
 };
 function recallScan(index){
  gradientDrive.clearTest();
  if(mode==='projection'){
   const strength=data.readStrengths.find(([angle])=>angle===index);
   if(strength)get('im-readG').value=strength[1];
   resolutionEdit=false;
  }
  if(mode==='phaseEncoding'||index!==-1)get('im-index').value=index;
  componentEdit=false;pause();update();
 }
 function configureGeometry(){
  const selective=get('sliceEnabled').checked;
  get('zSliceSettings').hidden=!selective;
  get('sliceTiming').hidden=!selective;
  for(const input of get('zSliceSettings').querySelectorAll('input'))input.disabled=!selective;
  readComponents.hidden=mode==='phaseEncoding'||selective;
  for(const input of readComponents.querySelectorAll('input'))input.disabled=readComponents.hidden;
 }
 // Keep timing edits shared wherever the Stage 1 scope supports the interval.
 // Imaging also runs the longer TE/TR protocols used for the averaging exercise.
 document.addEventListener('input',e=>{
  if(e.target.id==='te'||e.target.id==='tr')get('im-'+e.target.id+'Ms').value=e.target.value;
  if(e.target.id==='rfDrive')get('im-refDrive').value=e.target.value;
 });
 document.addEventListener('load-lab7-prelab',()=>{
  if(document.documentElement.dataset.lab!=='gradient')return;
  const preset={index:0,width:.2,refWidth:.2,drive:2.5,refDrive:2.5,phase:0,
   teMs:15,trMs:250,readMs:6.4,resolutionMm:.333,rampMs:.5};
  for(const [name,value] of Object.entries(preset))get('im-'+name).value=value;
  get('te').value=preset.teMs;get('sliceEnabled').checked=false;configureGeometry();
  gradientDrive.restore();get('im-resolutionMm').dispatchEvent(new Event('input',{bubbles:true}));
 });
 rail.addEventListener('input',e=>{
  if(e.target.id==='storedScan'||e.target.id==='scanFile')return;
  if(['sliceEnabled','im-index','im-readG','im-resolutionMm','im-readx','im-readz'].includes(e.target.id))gradientDrive.clearTest();
  if(e.target.id==='sliceEnabled')configureGeometry();
  if(e.target.id==='im-teMs'||e.target.id==='im-trMs'){
   const field=get(e.target.id==='im-teMs'?'te':'tr'),value=e.target.valueAsNumber;
   if(value>=Number(field.min)&&value<=Number(field.max))field.value=value;
  }
  componentEdit=readComponents.contains(e.target);
  if(e.target.id==='im-resolutionMm')resolutionEdit=true;
  if(componentEdit||e.target.id==='im-readG')resolutionEdit=false;
  pause();update();
 });
 get('storedScan').onchange=e=>{if(e.target.value!=='')recallScan(Number(e.target.value))};
 get('acquireOne').onclick=()=>update('acquire');get('acquireSeries').onclick=()=>update('series');
 get('clearImage').onclick=()=>update('clear');
 function saveScan(){
  if(!data?.records.length)return;
  const sess=sessions[mode];
  const archive={
   format:'MRI RF Signal Bench',version:1,mode,index:data.index,
   phantom:get('shape').value,experiment:sess.experiment,
   records:data.records,readStrengths:data.readStrengths,acquisitionHistory:data.acquisitionHistory,
   units:{echo:'µV, [I,Q]',readStrength:'mT/m',angle:'degrees',detector:'mm'}
  };
  if(mode==='projection'){
   archive.projections={
    detectorMm:Array.from({length:data.n},(_,i)=>((i+.5)/data.n-.5)*data.fov),
    anglesDeg:data.profiles.map(([angle])=>angle),
    magnitudeUv:data.profiles.map(([,row])=>row)
   };
  }
  const url=URL.createObjectURL(new Blob([JSON.stringify(archive)],{type:'application/json'}));
  const link=document.createElement('a');link.href=url;link.download='mri-'+mode+'-acquisitions.json';link.click();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
 }
 function checkArchive(a){
  if(a?.format!=='MRI RF Signal Bench'||a.version!==1||!Object.hasOwn(sessions,a.mode)||
     !Array.isArray(a.records)||!a.records.length||!Array.isArray(a.readStrengths)||!a.acquisitionHistory)
   throw Error('Choose a bench acquisition file.');
  const {spatial,base,coil,mask}=a.experiment;
  if(!/^[01]{2304}$/.test(mask)||!Number.isInteger(base.referenceArea)||base.referenceArea<1||base.referenceArea>2304||
     !['slice','volume'].includes(spatial.excitation))throw Error('Invalid phantom or excitation.');
  function check(field,value){
   const copy=field.cloneNode(true);copy.disabled=false;copy.required=true;copy.value=value;
   if(typeof value==='number'&&!Number.isFinite(value)||!copy.value||!copy.checkValidity())throw Error('Invalid saved '+(field.getAttribute('aria-label')||field.name||field.id)+'.');
  }
  for(const [name,,low,high] of settings)if(name!=='adcOffset'){
   if(!Number.isFinite(base[name])||base[name]<low||base[name]>high)throw Error('Invalid saved '+name+'.');
  }
  for(const name of ['drive','phase','width','readMs','readG','receiverBw','rampMs','teMs','trMs','averages','noiseRmsUv'])
   check(get('im-'+name),spatial[name]);
  if(spatial.resolutionMm!==undefined)check(get('im-resolutionMm'),spatial.resolutionMm);
  for(const name of ['refWidth','refDrive'])if(spatial[name]!==undefined)check(get('im-'+name),spatial[name]);
  if(spatial.excitation==='slice'){
   for(const a of axes)check(get('im-sliceG'+a),spatial['g'+a]);
   for(const n of ['bandwidth','offsetHz'])check(get('im-'+n),spatial[n]);
  }
  const form=get('coilControls');
  for(const name of ['turns','length','diam','awg','material','loss','q','target','trim1','trim2'])check(form.elements.namedItem(name),coil[name]);
  if(![coil.mask1,coil.mask2].every(n=>Number.isInteger(n)&&n>=0&&n<64))throw Error('Invalid saved capacitor bank.');
 }
 function restoreArchive(a){
  const {base,spatial,coil,mask:savedMask}=a.experiment;
  for(const [name] of settings)if(name!=='adcOffset')get(name).value=base[name];
  referenceArea=base.referenceArea;
  gradientDrive.restore(spatial.gradientDrive);fieldLab.restore(a.experiment.field);
  let shape=['disk','tubes','air'].includes(a.phantom)?a.phantom:'custom';
  if(shape!=='custom'){chooseMask(shape);if(mask.map(Number).join('')!==savedMask)shape='custom'}
  if(shape==='custom'){
   custom=Array.from(savedMask,c=>c==='1');get('shape').querySelector('[value=custom]').disabled=false;chooseMask('custom');
  }
  get('shape').value=shape;get('importState').textContent='';coilLab.restore(coil);
  get('sliceEnabled').checked=spatial.excitation==='slice';
  get('im-steadyState').checked=spatial.steadyState===true;
  get('im-refWidth').value=spatial.refWidth??.5;
  get('im-refDrive').value=spatial.refDrive??base.rfDrive??1;
  for(const [key,value] of Object.entries(spatial)){
   if(typeof value!=='number')continue;
   const field=get('im-'+key);
   if(field)field.value=value;
  }
  if(get('sliceEnabled').checked)for(const axis of axes)get('im-sliceG'+axis).value=spatial['g'+axis];
  resolutionEdit=spatial.resolutionMm!==undefined;componentEdit=false;get('im-index').value=a.index;
  lastHardwareDrive=base.rfDrive;
  configureGeometry();
 }
 get('saveScan').onclick=saveScan;
 get('loadScan').onclick=()=>get('scanFile').click();
 get('scanFile').onchange=async e=>{
  const file=e.target.files[0];e.target.value='';if(!file)return;
  const ticket=++generation;controller?.abort();controller=new AbortController();
  try{
   if(file.size>64*1024*1024)throw Error('The acquisition file exceeds 64 MiB.');
   const a=JSON.parse(await file.text());checkArchive(a);
   if(ticket!==generation||rail.hidden)return;
   buttons(true);get('imageStatus').textContent='Loading acquisition…';
   const response=await fetch('/imaging',{method:'POST',headers:{'Content-Type':'application/json'},signal:controller.signal,
    body:JSON.stringify({...a.experiment,mode:a.mode,index:a.index,records:a.records,readStrengths:a.readStrengths,
     acquisitionHistory:a.acquisitionHistory,action:'inspect'})});
   if(!response.ok)throw Error(await response.text());
   const verified=await response.json();
   if(ticket!==generation||rail.hidden)return;
   page(a.mode,{archive:a,verified});
  }catch(error){
   if(ticket!==generation||error.name==='AbortError')return;
   buttons(!data);if(data?.reference)get('acquireSeries').disabled=true;
   get('imageStatus').textContent='Load failed. '+error.message;
  }
 };
 get('resetScan').onclick=()=>{
  pause();
  for(const field of rail.querySelectorAll('input[type=number]'))field.value=field.defaultValue;
  gradientDrive.restore();get('sliceEnabled').checked=false;get('im-steadyState').checked=false;resolutionEdit=false;configureGeometry();
  if(mode==='projection')get('im-readG').value=0;
  get('time').value=excite+val('te');
  componentEdit=false;update('clear');
 };
 let lastHardwareDrive=1;
 function open(view,action='inspect'){
  mode=view;data=null;
  if(view==='phaseEncoding')gradientDrive.clearTest();
  const drive=get('im-drive');
  if(drive.valueAsNumber===lastHardwareDrive)drive.value=val('rfDrive');
  if(get('im-refDrive').valueAsNumber===lastHardwareDrive)get('im-refDrive').value=val('rfDrive');
  lastHardwareDrive=val('rfDrive');
  for(const canvas of get('imaging').querySelectorAll('canvas'))canvas.getContext('2d').clearRect(0,0,canvas.width,canvas.height);
  get('imageSummary').value='';
  const cartesian=view==='phaseEncoding',field=get('im-index');
  if(firstImagingView&&!cartesian){get('im-readG').value=0;resolutionEdit=false}
  if(cartesian&&get('im-readG').valueAsNumber===0){get('im-readG').value=lastReadGradient;resolutionEdit=false}
  firstImagingView=false;
  const label=cartesian?'Phase encoding step':'Projection angle (°)';
  field.min=cartesian?-16:0;field.max=cartesian?15:359.999999999;field.step=cartesian?1:'any';
  componentEdit=false;readComponents.hidden=cartesian;
  field.defaultValue=cartesian?2:0;field.value=sessions[view].index;
  field.parentElement.firstChild.nodeValue=label;field.setAttribute('aria-label',label);
  const titles=cartesian?
   ['Phase encoding','','Acquired k-space · dB re 10 mV','2D Fourier reconstruction','Acquire line','Acquire 32 lines']:
   ['Projection Reconstruction Imaging','Projection magnitude · µV','Sinogram','Filtered backprojection','Acquire projection','Acquire 36 projections'];
  ['imageTitle','profileTitle','dataTitle','reconTitle','acquireOne','acquireSeries'].forEach((id,i)=>get(id).textContent=titles[i]);
  get('imaging').classList.toggle('cartesian',cartesian);
  configureGeometry();get('sliceTiming').textContent='';
  get('spinWindow').value='echo';
  if(action?.archive)restoreArchive(action.archive);
  const shared=get('time');
  shared.min=excite-Math.min(60,get('im-trMs').valueAsNumber)/24;
  shared.max=excite+get('im-trMs').valueAsNumber;shared.step=.001;
  update(action);
 }
 return {open,render,pause,isView:view=>Object.hasOwn(sessions,view)};
})();
