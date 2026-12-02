'use strict';
// Orthographic camera, with laboratory z up. Coordinates on the phantom are
// millimetres; glyph directions use the rotating-frame components Mx, My, Mz.
let azimuth=-.50, elevation=.32, drag=null, flipFrame=null;
let mapZoom=1;
function setMapZoom(value){
 mapZoom=Math.max(.5,Math.min(3,value));
 el('zoomReset').textContent=Math.round(100*mapZoom)+'%';
 el('zoomOut').disabled=mapZoom<=.5;
 el('zoomIn').disabled=mapZoom>=3;
 if(data)render();
}

// Both views use the same Python ensemble and its frequency-offset weights.
function spinEnsemble(index){
 if(!water)return null;
 const count=data.packets.length;
 const flipStep=flipOpen()?val('flipAngle'):playbackFlipStep;
 const xyz=flipStep===null?data.packetXYZ:data.packetFlip;
 const frame=flipStep===null?index:Math.round(flipStep);
 const offset=3*count*frame, vectors=[], net=[0,0,0];
 for(let j=0;j<count;j++){
  const v=xyz.subarray(offset+3*j,offset+3*j+3);
  vectors.push(v);
  for(let a=0;a<3;a++)net[a]+=data.packets[j][1]*v[a];
 }
 return {vectors,net};
}
function camera(x,y,z,yaw=azimuth,tilt=elevation){
 const depth=x*Math.sin(yaw)+y*Math.cos(yaw);
 return [x*Math.cos(yaw)-y*Math.sin(yaw),
         depth*Math.sin(tilt)-z*Math.cos(tilt),
         depth*Math.cos(tilt)+z*Math.sin(tilt)];
}
function projectAt(cx,cy,scale,v){
 const [x,y]=camera(...v);return [cx+x*scale,cy+y*scale];
}
function flipOpen(){return !document.getElementById('flipInspector').hidden}
function stopFlip(){
 if(flipFrame!==null)cancelAnimationFrame(flipFrame);
 flipFrame=null;document.getElementById('flipPlay').textContent='Play flip';
}
function leaveFlip(){
 playbackFlipStep=null;stopFlip();document.getElementById('flipInspector').hidden=true;
}
// The display sites separate offset packets inside a voxel. Origins, plane
// corners and moments are all projected by the same orthographic camera.
function packetSites(count){
 const columns=9, rows=Math.ceil(count/columns), sites=[];
 for(let row=0;row<rows;row++){
  const first=Math.round(count*row/rows),end=Math.round(count*(row+1)/rows);
  for(let j=first;j<end;j++)sites.push([j-first-(end-first-1)/2,0,(rows-1)/2-row]);
 }
 return sites;
}
function drawPlanarArray(c,cx,cy,pitch,unit,ensemble,project){
 const sites=packetSites(ensemble.vectors.length);
 const halfWidth=Math.max(...sites.map(([x])=>Math.abs(x)))+.5;
 const halfHeight=Math.max(...sites.map(site=>Math.abs(site[2])))+.5;
 c.beginPath();
 for(const [i,[x,z]] of [[-1,-1],[1,-1],[1,1],[-1,1]].entries()){
  const [dx,dy]=project(x*halfWidth,0,z*halfHeight);
  if(i===0)c.moveTo(cx+pitch*dx,cy+pitch*dy);else c.lineTo(cx+pitch*dx,cy+pitch*dy);
 }
 c.closePath();c.fillStyle='#edf0f0';c.fill();
 c.strokeStyle='#a5adae';c.lineWidth=1;c.stroke();
 ensemble.vectors.forEach((v,j)=>{
  const [sx,sy]=project(...sites[j]),x=cx+pitch*sx,y=cy+pitch*sy;
  c.fillStyle='#93999b';c.fillRect(x-.8,y-.8,1.6,1.6);
  const [vx,vy]=project(...v);
  solidArrow(c,x,y,vx*unit,vy*unit,ink.packet,2.3);
 });
 const [nx,ny]=project(...ensemble.net);
 solidArrow(c,cx,cy,nx*unit,ny*unit,ink.axis,4.5);
}
function drawPacketPane(id,ensemble,spaced){
 const [c,w,h]=surface(id),cx=w/2,cy=h/2;
 const pitch=Math.min(w/11,h/10)*mapZoom,unit=pitch*1.45;
 if(!ensemble?.vectors)return;
 if(spaced){drawPlanarArray(c,cx,cy,pitch,unit,ensemble,camera);return}
  for(const [axis,label] of [[[1,0,0],'Mx'],[[0,1,0],'My'],[[0,0,1],'Mz']]){
   const radius=unit*1.45;
   const tip=projectAt(cx,cy,radius,axis);
   line(c,[projectAt(cx,cy,-radius,axis),tip],ink.axis,1);
   c.fillStyle=ink.axis;c.font='11px Menlo, monospace';c.fillText(label,tip[0]+3,tip[1]-3);
  }
 for(const v of ensemble.vectors){
  const [vx,vy]=camera(...v);
  solidArrow(c,cx,cy,vx*unit,vy*unit,ink.packet,2.3);
 }
 const [nx,ny]=camera(...ensemble.net);
 solidArrow(c,cx,cy,nx*unit,ny*unit,ink.axis,4.5);
}
function showPacketComparison(ensemble){
 drawPacketPane('packets',ensemble,false);drawPacketPane('spins',ensemble,true);
 if(flipOpen())el('flipRead').textContent=(data.refocusDeg*val('flipAngle')/72).toFixed(0)+'° / '+data.refocusDeg.toFixed(0)+'°';

}
function drawRecovery(p,t){
 const [c,w,h]=surface('response'),win=timeWindow(p.tr),l=52,right=w-22,top=43,bottom=h-42;
 const rows=data.frames.filter(r=>r[0]>=win.start-1e-9 && r[0]<=win.end+1e-9);
 const x=ms=>l+(ms-win.start)*(right-l)/win.span;
 const extent=Math.max(1,...rows.map(r=>Math.abs(r[3])));
 const y=v=>bottom-(v/extent+1)*(bottom-top)/2;
 c.font='12px Menlo,monospace';c.fillStyle=ink.mz;c.fillText('Mz / M₀',l,19);
 c.fillStyle=ink.net;c.fillText('|Mxy| / M₀',l+95,19);
 for(const a of [-extent,0,extent]){
  line(c,[[l,y(a)],[right,y(a)]],a===0?ink.axis:'#d6d8da',1);
  c.fillStyle='#465651';c.fillText(a.toFixed(1),7,y(a)+4);
 }
 for(let i=0;i<=5;i++){
  const xx=l+i*(right-l)/5;line(c,[[xx,top],[xx,bottom]],'#e2e7e4',1);
  c.fillStyle='#465651';c.textAlign='center';c.fillText((p.t1*i/1000).toFixed(2),xx,bottom+15);
 }
 line(c,[[l,top],[l,bottom],[right,bottom]],ink.axis,1);
 c.fillText('Seconds since final refocusing pulse', (l+right)/2,h-6);c.textAlign='left';
 line(c,rows.map(r=>[x(r[0]),y(Math.hypot(r[1],r[2]))]),ink.net,1.8);
 line(c,rows.map(r=>[x(r[0]),y(r[3])]),ink.mz,2.4);
 const row=data.frames[frameIndex(t)];line(c,[[x(t),top],[x(t),bottom]],ink.cursor,1.4);
 c.beginPath();c.arc(x(t),y(row[3]),3,0,2*Math.PI);c.fillStyle=ink.mz;c.fill();

}
window.addEventListener('DOMContentLoaded',()=>{
 el('zoomIn').onclick=()=>setMapZoom(mapZoom*1.25);
 el('zoomOut').onclick=()=>setMapZoom(mapZoom/1.25);
 el('zoomReset').onclick=()=>setMapZoom(1);
 for(const canvas of [el('packets'),el('spins')]){
  canvas.addEventListener('wheel',e=>{
   e.preventDefault();
   const pixels=e.deltaY*(e.deltaMode===1?16:e.deltaMode===2?canvas.clientHeight:1);
   setMapZoom(mapZoom*Math.exp(-pixels*.002));
  },{passive:false});
  canvas.onpointerdown=e=>{drag={x:e.clientX,y:e.clientY,a:azimuth,b:elevation,moved:false};canvas.setPointerCapture(e.pointerId)};
  canvas.onpointermove=e=>{
   if(!drag)return;
   const dx=e.clientX-drag.x,dy=e.clientY-drag.y;
   if(Math.hypot(dx,dy)>3)drag.moved=true;
   if(drag.moved){azimuth=drag.a+dx*.012;elevation=Math.max(-1.25,Math.min(1.25,drag.b+dy*.012));render()}
  };
  canvas.onpointerup=()=>{drag=null};
  canvas.onpointercancel=()=>{drag=null};
  canvas.onkeydown=e=>{
   if(['+','=','-','0'].includes(e.key)){
    e.preventDefault();setMapZoom(e.key==='0'?1:mapZoom*(e.key==='-' ? .8 : 1.25));return;
   }
   if(!['ArrowLeft','ArrowRight','ArrowUp','ArrowDown'].includes(e.key))return;
   e.preventDefault();if(e.key==='ArrowLeft')azimuth-=.18;if(e.key==='ArrowRight')azimuth+=.18;
   if(e.key==='ArrowUp')elevation=Math.min(1.25,elevation+.15);
   if(e.key==='ArrowDown')elevation=Math.max(-1.25,elevation-.15);render();
  };
 }
 el('spinWindow').onchange=()=>{
  if(!data)return;
  leaveFlip();stop();beforePulse=false;render();
  el('time').value=inRecovery()?data.recoveryStart+params.t1:params.echo;
  render();
 };
 function playFlip(){
  if(flipFrame!==null){stopFlip();return}
  const slider=el('flipAngle');if(+slider.value>=72)slider.value=0;
  const from=+slider.value,start=performance.now();
  el('flipPlay').textContent='Pause flip';
  function advance(now){
   slider.value=Math.min(72,from+(now-start)*72/2200);
   render();
   if(+slider.value<72)flipFrame=requestAnimationFrame(advance);else stopFlip();
  }
  flipFrame=requestAnimationFrame(advance);
 }
 el('flipInspect').onclick=()=>{
  if(!data||!water)return;
  stop();leaveFlip();el('spinWindow').value='echo';beforePulse=false;render();
  el('time').value=params.ref;el('flipInspector').hidden=false;el('flipAngle').value=0;
  render();if(!matchMedia('(prefers-reduced-motion: reduce)').matches)playFlip();
 };
 el('flipPlay').onclick=playFlip;
 el('flipAngle').oninput=()=>{stopFlip();render()};
 el('flipDone').onclick=()=>{leaveFlip();render()};
});
