'use strict';
const coilLab=(()=>{
 const get=id=>document.getElementById(id), form=get('coilControls');
 const input=name=>form.elements.namedItem(name);
 const bankValues=[47,100,220,470,680,1000];
 let result=null,params=null,revision=0,timer=null;
 // 10 turns on the class former. Fixed banks plus the two trimmers approximate the analytic match.
 const preset=[{mask:21,trim:41.9},{mask:2,trim:35.6}];
 const bankRoot=get('capacitorBanks');
 for(const [i,title] of ['C1 · Parallel tune','C2 · Series match'].entries()){
  const n=i+1,box=document.createElement('section');
  box.className='coil-bank';
  box.innerHTML='<h3>'+title+' (pF)</h3><label class="coil-trim">Trimmer (pF)<input type="number" name="trim'+n+'" aria-label="C'+n+' trimmer in pF" min="0.5" max="65" step="0.1" value="'+preset[i].trim+'" required></label><div class="coil-switches"></div>';
  for(const [bit,pf] of bankValues.entries()){
   const label=document.createElement('label'),toggle=document.createElement('input');
   toggle.type='checkbox';toggle.name='bank'+n;toggle.value=1<<bit;
   toggle.defaultChecked=Boolean(preset[i].mask & (1<<bit));
   toggle.setAttribute('aria-label','C'+n+' switch '+(bit+1)+', '+pf+' pF');
   label.title='S'+(bit+1)+' · '+pf+' pF';
   label.append(toggle,pf+'');box.lastElementChild.append(label);
  }
  bankRoot.append(box);
 }
 const sliderSteps={length:.1,diam:.125,q:1,target:.001};
 const numericControls=[...form.querySelectorAll('input[type=number]')].map(field=>{
  const label=field.parentElement;
  const name=field.getAttribute('aria-label')||label.textContent.trim();
  const control=document.createElement('div');
  control.className='ctrl';
  control.innerHTML='<div class="fader"><input type="range"></div><div class="stepper"><button type="button">−</button><button type="button">+</button></div>';
  const slider=control.querySelector('input'),[down,up]=control.querySelectorAll('button');
  slider.id='coil-slider-'+field.name;
  slider.min=field.min;slider.max=field.max;
  slider.step=sliderSteps[field.name]||field.step;
  slider.defaultValue=field.defaultValue;
  label.replaceWith(control);control.prepend(label);
  label.htmlFor=slider.id;label.classList.remove('coil-trim');
  up.before(field);field.setAttribute('aria-label',name+' value');
  slider.setAttribute('aria-label',name);
  down.setAttribute('aria-label','Decrease '+name);up.setAttribute('aria-label','Increase '+name);
  slider.oninput=e=>{
   e.stopPropagation();
   field.value=slider.value;
   field.dispatchEvent(new Event('input',{bubbles:true}));
  };
  for(const button of [down,up]){
   button.onclick=()=>{
    if(button===down)slider.stepDown();else slider.stepUp();
    slider.dispatchEvent(new Event('input',{bubbles:true}));
   };
  }
  return {field,slider,down,up};
 });
 // Work in tenths of a pF so the trimmer limits and gaps between banks are exact.
 const banks=Array.from({length:1<<bankValues.length},(_,mask)=>({
  mask,fixed:bankValues.reduce((sum,pf,bit)=>sum+((mask&(1<<bit))?10*pf:0),0)
 }));
 const totalMax=banks.at(-1).fixed+650;
 function selectedMask(n){
  return [...input('bank'+n)].reduce((mask,box)=>box.checked?mask|Number(box.value):mask,0);
 }
 function setBank(n,mask,trim){
  for(const box of input('bank'+n))box.checked=Boolean(mask&Number(box.value));
  input('trim'+n).value=trim;
 }
 const totals=[1,2].map(n=>{
  const control=document.createElement('div');
  control.className='ctrl';
  control.innerHTML='<label>Total (pF)</label><div class="fader"><input type="range"></div><div class="stepper"><button type="button">−</button><output></output><button type="button">+</button></div>';
  const slider=control.querySelector('input'),display=control.querySelector('output');
  const [down,up]=control.querySelectorAll('button');
  const name='C'+n+' total capacitance';
  slider.id='coil-total-'+n;slider.min=.5;slider.max=totalMax/10;slider.step=.1;
  control.querySelector('label').htmlFor=slider.id;display.htmlFor.value=slider.id;
  slider.setAttribute('aria-label',name+' in pF');
  down.setAttribute('aria-label','Decrease '+name);up.setAttribute('aria-label','Increase '+name);
  bankRoot.children[n-1].querySelector('h3').after(control);
  function adjust(target){
   const mask=selectedMask(n),trim=Math.round(Number(input('trim'+n).value)*10);
   const current=banks[mask].fixed+trim;
   const step=Math.abs(target-current)===1?Math.sign(target-current):0;
   let best=null;
   for(const bank of banks){
    const fine=Math.max(5,Math.min(650,target-bank.fixed)),actual=bank.fixed+fine;
    // A single step at a gap jumps to the next attainable capacitance.
    if(step && (actual-current)*step<=0)continue;
    const error=Math.abs(actual-target);
    const changes=bankValues.reduce((count,_,i)=>count+(((mask^bank.mask)>>i)&1),0);
    if(!best || error<best.error || (error===best.error && changes<best.changes)){
     best={mask:bank.mask,fine,error,changes};
    }
   }
   if(best)setBank(n,best.mask,best.fine/10);
   schedule();
  }
  slider.oninput=e=>{e.stopPropagation();adjust(Math.round(slider.valueAsNumber*10))};
  down.onclick=()=>adjust(Math.round(slider.valueAsNumber*10)-1);
  up.onclick=()=>adjust(Math.round(slider.valueAsNumber*10)+1);
  return {n,slider,display,down,up};
 });
 function read(){
  const p={};
  for(const name of ['turns','length','diam','awg','q','target','trim1','trim2'])p[name]=input(name).valueAsNumber;
  p.material=input('material').value;p.loss=input('loss').value;
  if(p.loss==='wire')p.q=60;
  for(const n of [1,2])p['mask'+n]=selectedMask(n);
  return p;
 }
 function readout(id,items){
  const list=get(id);list.replaceChildren();
  for(const [name,value] of items){
   const group=document.createElement('div'),term=document.createElement('dt'),definition=document.createElement('dd');
   term.textContent=name;definition.textContent=value;group.append(term,definition);list.append(group);
  }
 }
 function winding(){
  const [c,w,h]=surface('windingFigure'),p=params;
  const scale=Math.min(w*.48/p.length,h*.60/p.diam),length=p.length*scale,diam=p.diam*scale;
  const cx=w*.48,cy=h*.46,left=cx-length/2,right=cx+length/2,rad=diam/2;
  const tube=length*.13+7,edge=Math.min(12,rad*.16);
  c.fillStyle='#edf0f0';c.strokeStyle='#9aa3a5';c.lineWidth=1;
  c.fillRect(left-tube,cy-rad,length+2*tube,diam);c.strokeRect(left-tube,cy-rad,length+2*tube,diam);
  c.beginPath();c.ellipse(right+tube,cy,edge,rad,0,0,2*Math.PI);c.fill();c.stroke();
  const turns=[];
  for(let j=0;j<=p.turns*36;j++){
   const angle=j*2*Math.PI/36;
   turns.push([left+length*j/(36*p.turns)+edge*Math.sin(angle),cy-rad*Math.cos(angle)]);
  }
  line(c,turns,p.material==='copper'?'#985426':'#596875',Math.max(1.2,Math.min(6,result.wireDiameter*scale*.55)));
  const dy=cy+rad+16;
  line(c,[[left,dy-4],[left,dy],[right,dy],[right,dy-4]],ink.axis,1);
  c.font='12px Menlo,monospace';c.fillStyle=ink.axis;c.textAlign='center';c.fillText(p.length+' mm',cx,dy+15);
  c.textAlign='left';c.fillText('Ø '+p.diam+' mm',right+tube+edge+6,cy+4);
 }
 function circuit(){
  const [c,w,h]=surface('networkFigure');
  c.save();c.translate(w/2,h/2);const k=Math.min(w/380,h/160);c.scale(k,k);
  const wire=pts=>line(c,pts,ink.axis,1.7);
  wire([[-158,-35],[-94,-35]]);wire([[-94,-49],[-94,-21]]);
  wire([[-86,-49],[-86,-21]]);wire([[-86,-35],[104,-35],[104,-23]]);
  wire([[0,-35],[0,2]]);wire([[-14,2],[14,2]]);wire([[-14,10],[14,10]]);wire([[0,10],[0,51]]);
  wire([[104,-23],[100,-20],[108,-15],[100,-10],[108,-5],[104,-2],[104,3]]);
  c.strokeStyle=ink.axis;c.lineWidth=1.7;c.beginPath();c.moveTo(104,3);
  for(let i=0;i<4;i++)c.bezierCurveTo(119,3+10*i,119,13+10*i,104,13+10*i);
  c.lineTo(104,51);c.stroke();
  wire([[104,51],[-158,51]]);
  for(const y of [-35,51]){c.beginPath();c.arc(-161,y,3,0,2*Math.PI);c.stroke()}
  c.fillStyle=ink.axis;c.beginPath();c.arc(0,-35,2.8,0,2*Math.PI);c.fill();
  c.font='12px Menlo,monospace';c.fillText('50 Ω',-166,14);c.fillText('C2',-99,-56);
  c.fillText('C1',-39,10);c.fillText('R',122,-11);c.fillText('L',122,30);c.restore();
 }
 function sweep(){
  const [c,w,h]=surface('coilSweep'),l=50,r=w-22,top=30,b=h-39;
  const xx=f=>l+(r-l)*(f/1e6-3)/.6,yy=db=>top+(b-top)*Math.min(60,Math.max(0,-db))/60;
  c.font='12px Menlo,monospace';c.fillStyle=ink.axis;
  for(const db of [0,-10,-20,-30,-40,-50,-60]){
   const y=yy(db);line(c,[[l,y],[r,y]],'#dbdfe0',.8);
   c.textAlign='right';c.fillText(db===-60?'≤−60':String(db),l-7,y+4);
  }
  for(let i=0;i<=6;i++){
   const f=3e6+i*1e5,x=xx(f);line(c,[[x,top],[x,b]],'#e0e3e4',.8);
   c.textAlign=i===0?'left':i===6?'right':'center';c.fillText((f/1e6).toFixed(1)+(i===6?' MHz':''),x,b+20);
  }
  line(c,[[l,top],[l,b],[r,b]],ink.axis,1);c.setLineDash([4,4]);
  line(c,[[l,yy(-14)],[r,yy(-14)]],'#8b7562',1);
  const target=xx(params.target*1e6);
  line(c,[[target,top],[target,b]],'#575f61',1);c.setLineDash([]);
  c.textAlign='left';c.fillStyle='#665242';c.fillText('−14 dB',l+6,yy(-14)-5);
  c.textAlign=target>r-90?'right':'left';c.fillStyle=ink.axis;c.fillText(params.target.toFixed(3)+' MHz',target,top-8);
  line(c,result.sweep.map(([f,db])=>[xx(f),yy(db)]),ink.rf,2);
  c.fillStyle=ink.rf;c.beginPath();c.arc(target,yy(result.s11),3.6,0,2*Math.PI);c.fill();
 }
 function render(){
  if(get('coilDesign').hidden||!result)return;
  winding();circuit();sweep();
 }
 function showInputError(message){
  get('coilMessage').textContent=message+(result?' Showing last calculated settings.':'');
  get('solveCoil').disabled=true;
 }
 async function update(ticket){
  if(!form.checkValidity()){showInputError('Check the highlighted winding or capacitor value.');return}
  const request=read();
  try{
   const response=await fetch('/coil-design',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(request)});
   if(!response.ok)throw Error(await response.text());
   const value=await response.json();
   if(ticket!==revision)return;
   params=request;result=value;
   const z=(re,im)=>re.toFixed(2)+(im<0?' − j':' + j')+Math.abs(im).toFixed(2)+' Ω';
   readout('windingReadout',[['Inductance',value.L.toFixed(3)+' µH'],['Winding pitch',value.pitch.toFixed(2)+' mm'],['Wire length',value.wireLength.toFixed(3)+' m'],['Bare diameter',value.wireDiameter.toFixed(3)+' mm'],['DC resistance',value.dc.toFixed(3)+' Ω'],['Coil Q',value.Q.toFixed(1)]]);
   readout('networkReadout',[['C1 · Tune',value.c1.toFixed(1)+' pF'],['C2 · Match',value.c2.toFixed(1)+' pF'],['Coil resistance',value.R.toFixed(2)+' Ω'],['Coil reactance',value.X.toFixed(2)+' Ω'],['Input impedance',z(value.real,value.imag)]]);
   const boundary=value.dip===3e6||value.dip===3.6e6;
   readout('sweepReadout',[[boundary?'Minimum at sweep edge':'Dip frequency',(value.dip/1e6).toFixed(4)+' MHz'],['−7 dB bandwidth',value.bandwidth?(value.bandwidth/1000).toFixed(1)+' kHz':'Outside sweep or no crossing'],['Q · −7 dB method',value.measuredQ?value.measuredQ.toFixed(1):value.bandwidth?'Match to −14 dB first':'—']]);
   get('solveCoil').disabled=!value.settings;
   const matchingMessage=value.settings?'':value.ideal?'Required C1 / C2 exceeds the available bank combinations.':'This winding cannot reach 50 Ω with this capacitor network.';
   const windingMessage=value.turnsOverlap?'Turns overlap. Minimum winding length '+(Math.ceil(value.minimumLength*100)/100).toFixed(2)+' mm.':'';
   get('coilMessage').textContent=[windingMessage,matchingMessage].filter(Boolean).join(' ');
   render();
  }catch(error){if(ticket===revision)showInputError(error.message)}
 }
 let lastValid=read();
 function schedule(){
  input('q').disabled=input('loss').value==='wire';
  for(const {n,slider,display,down,up} of totals){
   const field=input('trim'+n);
   if(field.validity.valid){
    slider.value=(banks[selectedMask(n)].fixed/10+field.valueAsNumber).toFixed(1);
    display.value=Number(slider.value).toFixed(1);
   }else display.value='—';
   down.disabled=slider.valueAsNumber<=.5;up.disabled=slider.valueAsNumber>=totalMax/10;
  }
  for(const {field,slider,down,up} of numericControls){
   if(Number.isFinite(field.valueAsNumber))slider.value=field.value;
   slider.disabled=field.disabled;
   down.disabled=field.disabled||slider.valueAsNumber<=Number(slider.min);
   up.disabled=field.disabled||slider.valueAsNumber>=Number(slider.max);
  }
  const ticket=++revision;
  clearTimeout(timer);get('solveCoil').disabled=true;
  if(form.checkValidity())lastValid=read();
  if(!get('coilDesign').hidden)timer=setTimeout(()=>update(ticket),35);
  else if(!get('lesson').hidden)return;
  else document.dispatchEvent(new Event('bench-winding-input'));

 }
 form.onsubmit=e=>e.preventDefault();
 form.oninput=e=>{
  if(['material','awg'].includes(e.target.name))input('loss').value='wire';
  schedule();
 };
 get('solveCoil').onclick=()=>{
  if(!result?.settings)return;
  for(const [i,setting] of result.settings.entries()){
   const n=i+1;
   setBank(n,setting.mask,setting.trim);
  }
  schedule();
 };
 get('resetCoil').onclick=()=>{form.reset();schedule()};
 get('calibrateCoil').onclick=async()=>{
  const button=get('calibrateCoil'),status=get('calibrationStatus');
  if(!form.checkValidity()){status.value='Enter valid winding settings first.';return}
  const ticket=revision,drive=get('rfDrive'),previousDrive=drive.value;
  const frequency=fieldLab.configuration()?.rfHz??3300000;
  const target=frequency/1e6;
  button.disabled=true;status.value='Matching at '+target.toFixed(4)+' MHz…';
  try{
   const res=await fetch('/coil-design',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({...read(),target})});
   if(!res.ok)throw Error(await res.text());
   const model=await res.json();
   if(ticket!==revision || previousDrive!==drive.value || (fieldLab.configuration()?.rfHz??3300000)!==frequency){status.value='Settings changed. Calibrate again.';return}
   if(!model.settings){status.value='This winding cannot be matched with the available capacitor banks.';return}
   if(model.matchedDrive>Number(drive.max)){status.value='Required W1 drive exceeds '+drive.max+' V peak.';return}
   model.settings.forEach((setting,i)=>setBank(i+1,setting.mask,setting.trim));
   input('target').value=target;drive.value=model.matchedDrive.toFixed(3);
   schedule();drive.dispatchEvent(new Event('input',{bubbles:true}));
   status.value='Matched at '+target.toFixed(4)+' MHz · W1 '+drive.value+' V peak.';
  }catch(e){status.value=e.message}finally{button.disabled=false}
 };
 get('sharedWinding').addEventListener('input',()=>{
  get('calibrationStatus').value='';
  if(!form.contains(get('sharedWinding')))schedule();
 });
 function placeWinding(design){
  const slot=get(design?'designWindingSlot':'benchWindingSlot');
  slot.append(get('sharedWinding'));
 }
 placeWinding(false);
 function restore(config){
  for(const name of ['turns','length','diam','awg','q','target','material','loss'])input(name).value=config[name];
  for(const n of [1,2])setBank(n,config['mask'+n],config['trim'+n]);
  schedule();
 }
 return {open:schedule,render,placeWinding,restore,configuration:()=>lastValid,reset:()=>{form.reset();schedule()}};

})();
