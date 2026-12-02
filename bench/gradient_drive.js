const gradientDrive=(()=>{
 const host=document.getElementById('gradientCalibration');
 const panel=host.closest('details')?host:document.createElement('details');
 if(panel!==host){
  const heading=document.createElement('summary');heading.textContent='Gradient drive calibration';
  panel.append(heading);host.append(panel);
 }
 panel.insertAdjacentHTML('beforeend',`
  <label class="image-edit"><span>Calibration</span><select name="driveModel">
   <option value="nominal">Lab 7 coil model</option><option value="measured">Measured X and Z</option>
   <option value="example">Lab 7 voltage example</option></select></label>
  <small data-description></small>
  <div data-measured></div>
  <div data-test><label class="image-edit"><span>Test fixed AD2 voltages</span><input name="testRead" type="checkbox"></label>
   <div data-volts></div></div>
  <table aria-label="Total drive during readout including DC shim"><caption>Readout drive including DC shim</caption>
   <thead><tr><th>Axis</th><th>AD2 V</th><th>OPA V</th><th>Coil A</th><th>mT/m</th></tr></thead><tbody></tbody></table>
  <small>OPA voltage and coil current assume linear amplification. The model enforces the AD2 ±5 V range.</small>`);
 const find=q=>panel.querySelector(q),model=find('[name=driveModel]'),test=find('[name=testRead]');
 const measured=find('[data-measured]'),voltages=find('[data-volts]');
 const inputs={};
 function field(parent,key,label,value,limit){
  const row=document.createElement('label');row.className='image-edit';
  const name=document.createElement('span');name.textContent=label;
  const input=document.createElement('input');input.type='number';input.step='any';input.required=true;
  input.value=value;input.name=key;if(limit){input.min=-limit;input.max=limit}
  row.append(name,input);parent.append(row);inputs[key]=input;
 }
 for(const axis of ['x','z']){
  const a=axis.toUpperCase();
  field(measured,axis+'calV',a+' calibration AD2 (V)',1,5);
  field(measured,axis+'calG',a+' observed G (mT/m)',13.75);
  field(voltages,axis+'testV',a+' readout AD2 (V)',axis==='z'?1:0,5);
 }
 function show(){
  measured.hidden=model.value!=='measured';voltages.hidden=!test.checked;
  for(const input of measured.querySelectorAll('input'))input.disabled=measured.hidden;
  for(const input of voltages.querySelectorAll('input'))input.disabled=voltages.hidden||test.disabled;
  find('[data-description]').textContent={
   nominal:'0.5 G/cm per A · gain 11 · 4 Ω total load (coil 2 Ω + series 2 Ω).',
   measured:'Enter a signed field measured at a known AD2 voltage for each axis. OPA voltage and current assume gain 11 and 4 Ω total.',
   example:'Lab 7 assumes 8 V per 2 G/cm, or 2.5 mT/m per AD2 V. The AD2 output range is ±5 V. OPA voltage and current use gain 11 and 4 Ω.'
  }[model.value];
 }
 model.addEventListener('input',show);test.addEventListener('input',show);
 function controls(){
  const settings={model:model.value};
  if(model.value==='measured')for(const a of ['x','z'])settings[a]=[inputs[a+'calV'].valueAsNumber,inputs[a+'calG'].valueAsNumber];
  if(test.checked&&!test.disabled)settings.fixedReadV=[inputs.xtestV.valueAsNumber,inputs.ztestV.valueAsNumber];
  return settings;
 }
 function clearTest(){test.checked=false;show()}
 function restore(config={}){
  model.value=config?.model||'nominal';
  for(const [i,a] of ['x','z'].entries()){
   const pair=config?.[a]||[1,13.75];
   inputs[a+'calV'].value=pair[0];inputs[a+'calG'].value=pair[1];
   inputs[a+'testV'].value=config?.fixedReadV?.[i]??i;
  }
  test.checked=Array.isArray(config?.fixedReadV);test.disabled=false;show();
 }
 function render(result){
  if(!result)return;
  test.disabled=!result.canTest;find('[data-test]').hidden=test.disabled;show();
  const rows=find('tbody');rows.replaceChildren();
  for(const a of ['x','y','z']){
   const drive=result.readout[a];if(a==='y'&&!drive.gradientMtm)continue;
   const row=rows.insertRow();row.insertCell().textContent=a.toUpperCase();
   for(const key of ['ad2V','ampV','currentA','gradientMtm'])row.insertCell().textContent=Number(drive[key].toPrecision(4));
  }
 }
 restore();return {controls,clearTest,restore,render};
})();
