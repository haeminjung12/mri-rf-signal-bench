'use strict';
const weekNumber=Number(document.body.dataset.week);
const weeklyModule=weekNumber<=4?window.weeklyEarly:weekNumber<=8?window.weeklyHardware:window.weeklyImaging;
const weekHost=document.getElementById('weekExperiment');
Promise.resolve().then(()=>weeklyModule.mount(weekNumber,weekHost)).catch(error=>{
 const status=document.createElement('p');status.setAttribute('role','alert');
 status.textContent='The experiment could not load. '+error.message;weekHost.append(status);
});
