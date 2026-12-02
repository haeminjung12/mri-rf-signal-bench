'use strict';
const weeklyPlots=new WeakMap();
const weeklyResize=new ResizeObserver(entries=>{
 for(const {target} of entries){
  if(!target.isConnected){weeklyResize.unobserve(target);weeklyPlots.delete(target);continue}
  const state=weeklyPlots.get(target),r=target.getBoundingClientRect();
  if(state&&(r.width!==state.width||r.height!==state.height))weeklyPlot(target,state.options);
 }
});
// The axes carry both units and numeric ticks. Preserve specified domains across edits.
function weeklyPlot(canvas,options){
 const {xLabel='',yLabel='',traces=[],xDomain,yDomain}=options;
 const rect=canvas.getBoundingClientRect(),w=Math.max(1,rect.width),h=Math.max(1,rect.height);
 if(!weeklyPlots.has(canvas))weeklyResize.observe(canvas);
 weeklyPlots.set(canvas,{options,width:rect.width,height:rect.height});
 const dpr=Math.min(devicePixelRatio||1,2);
 canvas.width=Math.round(w*dpr);canvas.height=Math.round(h*dpr);
 const c=canvas.getContext('2d');c.scale(dpr,dpr);
 let xmin=Infinity,xmax=-Infinity,ymin=Infinity,ymax=-Infinity;
 for(const trace of traces)for(const [x,y] of trace.points){
  if(!Number.isFinite(x)||!Number.isFinite(y))continue;
  xmin=Math.min(xmin,x);xmax=Math.max(xmax,x);ymin=Math.min(ymin,y);ymax=Math.max(ymax,y);
 }
 function domain(requested,a,b){
  if(requested?.length===2&&requested.every(Number.isFinite)&&requested[1]>requested[0])return requested;
  if(!Number.isFinite(a))return [0,1];
  if(a===b){const pad=Math.abs(a)*.1||1;return [a-pad,b+pad]}
  return [a,b];
 }
 const [x0,x1]=domain(xDomain,xmin,xmax),[y0,y1]=domain(yDomain,ymin,ymax);
 const tick=(value,spacing)=>{
  const digits=Math.min(12,Math.max(0,1-Math.floor(Math.log10(Math.abs(spacing)))));
  return Number(value.toFixed(digits)).toString();
 };
 c.font='11px ui-monospace,Menlo,monospace';c.fillStyle='#202225';
 const left=Math.max(48,...[y0,y1].map(v=>c.measureText(tick(v,(y1-y0)/4)).width+9));
 const right=Math.max(left+1,w-18),top=28,bottom=Math.max(top+1,h-45);
 const X=x=>left+(right-left)*(x-x0)/(x1-x0),Y=y=>bottom-(bottom-top)*(y-y0)/(y1-y0);
 c.fillText(yLabel,2,13);c.textAlign='center';c.fillText(xLabel,(left+right)/2,h-5);
 c.lineWidth=1;
 const yTicks=4,xTicks=4;
 for(let i=0;i<=yTicks;i++){
  const y=y0+i*(y1-y0)/yTicks,py=Y(y);
  c.textAlign='right';c.fillText(tick(y,(y1-y0)/yTicks),left-6,py+3);
  c.strokeStyle='#e2e3e4';c.beginPath();c.moveTo(left,py);c.lineTo(right,py);c.stroke();
 }
 for(let i=0;i<=xTicks;i++){
  const x=x0+i*(x1-x0)/xTicks,px=X(x);
  c.textAlign=i===xTicks?'right':'center';c.fillText(tick(x,(x1-x0)/xTicks),px,bottom+15);
 }
 c.strokeStyle='#202225';c.beginPath();c.moveTo(left,top);c.lineTo(left,bottom);c.lineTo(right,bottom);c.stroke();
 c.save();c.beginPath();c.rect(left-.5,top-1,right-left+1,bottom-top+2);c.clip();
 for(const trace of traces){
  c.strokeStyle=c.fillStyle=trace.color||'#215d78';c.lineWidth=1.5;c.beginPath();
  let started=false;
  for(const [x,y] of trace.points){
   if(!Number.isFinite(x)||!Number.isFinite(y)){started=false;continue}
   if(started)c.lineTo(X(x),Y(y));else c.moveTo(X(x),Y(y));started=true;
  }
  if(!trace.dots)c.stroke();
  if(trace.dots)for(const [x,y] of trace.points){
   if(Number.isFinite(x)&&Number.isFinite(y)){c.beginPath();c.arc(X(x),Y(y),2.4,0,Math.PI*2);c.fill()}
  }
 }
 c.restore();
 // Keep series labels outside the data area, including on narrow screens.
 const label=traces.filter(t=>t.label).map(t=>t.label).join(', ');
 canvas.setAttribute('role','img');canvas.setAttribute('aria-label',[label,yLabel+' versus '+xLabel].filter(Boolean).join('. '));
 let legend=canvas.nextElementSibling;
 if(traces.some(t=>t.label)&&traces.length>1){
  if(!legend?.classList.contains('series-key')){legend=document.createElement('div');legend.className='series-key';canvas.after(legend)}
  legend.replaceChildren();
  for(const t of traces.filter(t=>t.label)){
   const item=document.createElement('span');item.style.setProperty('--trace',t.color||'#215d78');item.textContent=t.label;legend.append(item);
  }
 }else if(legend?.classList.contains('series-key'))legend.remove();
}
function weeklyBench(host,{view}){
 const titles={receiver:'RF receive front end',gradient:'Frequency encoding experiment',projection:'Projection Reconstruction Imaging',phaseEncoding:'Phase encoding experiment'};
 if(!Object.hasOwn(titles,view))throw Error('Unknown course instrument.');
 const frame=document.createElement('iframe');frame.className='weekly-frame';frame.title=titles[view];
 frame.addEventListener('load',()=>{
  const doc=frame.contentDocument,main=doc.querySelector('.workstation');
  if(!main)return;
  const resize=()=>{frame.style.height=Math.ceil(main.getBoundingClientRect().bottom+2)+'px'};
  resize();const observer=new ResizeObserver(resize);observer.observe(main);
  frame.contentWindow.addEventListener('pagehide',()=>observer.disconnect(),{once:true});
 });
 frame.src='/lab-bench/'+view+'#'+view;host.append(frame);
 return frame;
}
