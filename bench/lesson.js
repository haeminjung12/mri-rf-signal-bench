'use strict';
const nmrLesson=(()=>{
 const get=id=>document.getElementById(id);
 const slider=get('lessonTime'),pulse=get('lessonPulse');
 const descriptions={
  uniform:'After the 90° pulse, transverse magnetization precesses and induces a voltage in the coil. In this uniform field the signal envelope decays with T₂, while longitudinal magnetization recovers along B₀ with T₁.',
  dispersed:'Static field differences make the vectors precess at slightly different frequencies. Their phases spread, so the net magnetization and induced voltage fall below the uniform-field reference.',
  refocused:'At 5 ms the 180° pulse flips the phase pattern. The vectors rephase later, at TE = 10 ms. Toggle the pulse at TE to compare the induced voltage.'
 };
 let data=null,loading=false,scene='uniform',animation=null;
 let flipAngle=null;
 const time=()=>Number(slider.value);
 function activeKey(){return scene==='refocused'&&!pulse.checked?'dispersed':scene}
 function frameIndex(t){return Math.max(0,Math.min(data.times.length-1,Math.round((t-data.times[0])/(data.times[1]-data.times[0]))))}
 function pause(){
  if(animation!==null)cancelAnimationFrame(animation);
  animation=null;get('lessonPlay').textContent='Play';
 }
 function caption(){
  get('lessonCaption').textContent=scene==='refocused'&&!pulse.checked
   ? 'The refocusing pulse is off. At TE, the vectors remain out of phase. The dashed curve shows the echo produced with the pulse on.'
   : descriptions[scene];
  get('lessonBefore').disabled=get('lessonAfter').disabled=!pulse.checked;
 }
 function seek(t){slider.value=String(t);render()}
 function render(){
  if(!data||get('lesson').hidden)return;
  const t=time(),i=frameIndex(t),series=data.scenes[activeKey()];
  get('lessonClock').value=t.toFixed(3).replace(/0$/,'')+' ms';
  drawTraces(series,t);
  // Use equilibrium immediately before excitation and the pulse-off solution
  // immediately before refocusing. Each rotation starts from its own vectors.
  const tipping=flipAngle!==null && t===0;
  const refocusing=flipAngle!==null && t===data.tau;
  drawSpins(refocusing?data.scenes.dispersed:series,tipping?i-1:i);

 }
 function drawTraces(series,t){
  const [c,w,h]=surface('lessonTraces'),l=51,r=w-17;
  const first=data.times[0],last=data.times.at(-1);
  const x=ms=>l+(r-l)*(ms-first)/(last-first);
  function text(str,px,py,color=ink.axis,align='left'){
   c.font='12px Menlo,monospace';c.textAlign=align;c.fillStyle=color;c.fillText(str,px,py);c.textAlign='left';
  }
  function axes(top,bottom,zero,max,min){
   line(c,[[l,top],[l,bottom],[r,bottom]],ink.axis,1);
   if(zero<bottom)line(c,[[l,zero],[r,zero]],ink.axis,.8);
   text(max,l-5,top+8,ink.axis,'right');text(min,l-5,bottom,ink.axis,'right');
  }
  const txTop=35,txBot=h*.32,rxTop=txBot+44,rxBot=h-30,center=(rxTop+rxBot)/2;
  text('TX drive · V peak',l,20,ink.rf);
  axes(txTop,txBot,txBot,'1','0');
  const tx=[];
  series.frames.forEach((row,i)=>{
   const xx=x(data.times[i]),y=txBot-row[0]*(txBot-txTop);
   if(i&&row[0]!==series.frames[i-1][0])tx.push([xx,tx.at(-1)[1]]);
   tx.push([xx,y]);
  });
  line(c,tx,ink.rf,2);
  const displayHz=Math.min(data.rf,overviewMaxHz(r-l,last-first));
  text('Induced RX · µV'+(displayHz<data.rf?' · cycles scaled':''),l,rxTop-10,ink.voltage);
  const scale=(rxBot-rxTop)/20,env=(row)=>Math.hypot(row[1],row[2]);
  const curve=(s,sign)=>s.frames.map((v,i)=>[x(data.times[i]),center-sign*scale*env(v)]);
  axes(rxTop,rxBot,center,'10','−10');
  c.save();c.globalAlpha=.48;c.setLineDash([3,3]);
  line(c,curve(series,1),ink.voltage,1);line(c,curve(series,-1),ink.voltage,1);
  c.restore();
  const received=series.frames.map((row,i)=>{
   const ms=data.times[i],phase=2*Math.PI*displayHz*ms/1000;
   const voltage=row[1]*Math.cos(phase)-row[2]*Math.sin(phase);
   return [x(ms),center-scale*voltage];
  });
  line(c,received,ink.voltage,1.7);
  if(scene!=='uniform'){
   const reference=scene==='dispersed'?'uniform':pulse.checked?'dispersed':'refocused';
   c.setLineDash([5,4]);line(c,curve(data.scenes[reference],1),ink.packet,1.45);c.setLineDash([]);
   const name=scene==='dispersed'?'uniform field':pulse.checked?'180° off':'180° on';
   text('– – '+name,r,rxTop-10,ink.packet,'right');
  }
  for(const ms of [0,5,10,15]){
   line(c,[[x(ms),rxBot],[x(ms),rxBot+4]],ink.axis,1);
   text(ms+' ms',x(ms),rxBot+18,ink.axis,'center');
  }
  for(const [a,b] of [[txTop,txBot],[rxTop,rxBot]])line(c,[[x(t),a],[x(t),b]],ink.cursor,1);
 }
 function drawSpins(series,i){
  const [c,w,h]=surface('lessonVectors'),cx=w/2,cy=h*.50,r=Math.min(w*.33,h*.32);
  function direction(x,y,z){return [.80*x+.60*y,.25*x-.333333*y-.90906*z]}
  function project(x,y,z){const [dx,dy]=direction(x,y,z);return [cx+r*dx,cy+r*dy]}
  c.font='13px Menlo,monospace';
  for(const vertical of [false,true]){
   const ring=[];
   for(let n=0;n<=96;n++){
    const a=2*Math.PI*n/96;
    ring.push(project(Math.cos(a),vertical?0:Math.sin(a),vertical?Math.sin(a):0));
   }
   line(c,ring,'#d3d5d6',1);
  }
  for(const [label,v] of [['Mx',[1,0,0]],['My',[0,1,0]],['Mz',[0,0,1]]]){
   const tip=project(...v.map(a=>a*1.13)),base=project(...v.map(a=>-a*1.03));
   line(c,[base,tip],ink.axis,1);c.fillStyle=ink.axis;c.fillText(label,tip[0]+4,tip[1]);
  }
  // The fixed lesson uses a zero-phase RF pulse about the rotating-frame x axis.
  const theta=Math.PI*(flipAngle??0)/180,cos=Math.cos(theta),sin=Math.sin(theta);
  function vector(x,y,z,color,thickness){
   const rotated=[x,y*cos-z*sin,y*sin+z*cos];
   const [px,py]=project(...rotated);solidArrow(c,cx,cy,px-cx,py-cy,color,thickness);
   return rotated;
  }
  const vectors=[];
  for(let j=0;j<data.packets;j++){
   const k=3*(i*data.packets+j);
   vectors.push(vector(series.xyz[k],series.xyz[k+1],series.xyz[k+2],ink.packet,2));
  }
  const row=series.frames[i],net=vector(row[3],row[4],row[5],ink.axis,4.6);
  c.beginPath();c.arc(cx,cy,2.6,0,2*Math.PI);c.fillStyle=ink.axis;c.fill();
  const [plane,width,height]=surface('lessonArray'),pitch=Math.min(width/11,height/10);
  drawPlanarArray(plane,width/2,height/2,pitch,pitch*1.45,{vectors,net},direction);
 }
 function play(){
  if(!data)return;
  if(animation!==null){pause();return}
  let start=time();if(start>=Number(slider.max))start=Number(slider.min);
  const pulses=[{ms:0,degrees:90}];
  if(activeKey()==='refocused')pulses.push({ms:data.tau,degrees:180});
  // Equal pulse widths get equal viewing time. Only the vector rotation rate changes.
  const speed=.002,hold=1600;
  let offset=start/speed;
  for(const p of pulses){
   if(start>p.ms)offset+=hold;
   if(start===p.ms)offset+=hold*(flipAngle===null?1:flipAngle/p.degrees);
  }
  const wall=performance.now()-offset;
  function tick(now){
   let elapsed=now-wall;
   flipAngle=null;
   for(const p of pulses){
    const since=elapsed-p.ms/speed;
    if(since<0)break;
    if(since<hold){
     flipAngle=p.degrees*since/hold;
     elapsed=p.ms/speed;
     break;
    }
    elapsed-=hold;
   }
   const t=elapsed*speed;
   seek(t);if(t>=Number(slider.max)){pause();return}
   animation=requestAnimationFrame(tick);
  }
  get('lessonPlay').textContent='Pause';animation=requestAnimationFrame(tick);
 }
 async function open(){
  caption();
  if(data){render();return}
  if(loading)return;
  loading=true;get('lessonStatus').textContent='Loading Python spin states…';
  try{
   const r=await fetch('/nmr-lesson');if(!r.ok)throw Error('Could not load the NMR experiment.');
   const result=await r.json();
   for(const s of Object.values(result.scenes))s.xyz=unpack(s.xyz);
   data=result;get('lessonStatus').textContent='';render();
  }catch(e){get('lessonStatus').textContent=e.message+' Reopen this tab to retry.'}
  finally{loading=false}
 }
 for(const button of document.querySelectorAll('[data-scene]')){
  button.onclick=()=>{
   pause();flipAngle=null;scene=button.dataset.scene;
   for(const item of document.querySelectorAll('[data-scene]'))item.setAttribute('aria-pressed',String(item===button));
   get('lessonActions').hidden=scene!=='refocused';
   caption();seek(Number(slider.min));
  };
 }
 function jump(t){pause();flipAngle=null;seek(t)}
 slider.oninput=()=>jump(time());
 pulse.onchange=()=>{caption();jump(time())};
 get('lessonPlay').onclick=play;
 get('lessonBefore').onclick=()=>jump(4.975);
 get('lessonAfter').onclick=()=>jump(5);
 get('lessonTE').onclick=()=>jump(10);
 return {open,pause,render};
})();
