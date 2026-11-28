(() => {
'use strict';
const D=window.C3_DATA, $=id=>document.getElementById(id);
let brand='Total', totalScope='all', gapTax='ht', brandTax='ht';
const gapSeries=(current,scope)=>gapTax==='ttc'?current.ttc['gaps_'+scope]:current.gaps[scope];
const brandValues=(current,key)=>brandTax==='ttc'?current.ttc[key]:key.startsWith('e10_')?current.e10_gaps[key.slice(4)]:key==='eni'?current.eni.map(r=>r.gap):current[key].map(r=>r.diagnostic);
const taxLabel=tax=>tax==='ttc'?'TTC':'hors TVA';
function setChartTax(chart,tax,diagnostic=false){const unit='c€/L '+taxLabel(tax);chart.options.scales.y.title.text=unit;chart.options.plugins.tooltip.callbacks.label=ctx=>`${ctx.dataset.label} : ${nf(ctx.parsed.y,2)} ${unit}${diagnostic?' · diagnostic':''}`;}

const intercoCatalog=Object.entries(D.fuels.Gazole.intercos).sort((a,b)=>a[1].name.localeCompare(b[1].name,'fr'));
let interco=intercoCatalog[0][0], intercoCompare='Corse';
const comparisonNode=()=>intercoCompare==='Corse'?{name:'Corse',prices:D.fuels[fuel].regions.Corse}:D.fuels[fuel].intercos[intercoCompare];
const totalSeries=current=>totalScope==='all'?current.total_all:current.total;
let fuel='Gazole', selected=D.dates.length-1;
const numberFormats=new Map();
const nf=(v,d=2)=>{if(!numberFormats.has(d))numberFormats.set(d,new Intl.NumberFormat('fr-FR',{minimumFractionDigits:d,maximumFractionDigits:d}));return numberFormats.get(d).format(v);};
const sign=(v,d=2)=>(v>0?'+':v<0?'−':'')+nf(Math.abs(v),d);
const dateFormats=[new Intl.DateTimeFormat('fr-FR',{day:'numeric',month:'short'}),new Intl.DateTimeFormat('fr-FR',{day:'numeric',month:'long',year:'numeric'})];
const dayLabel=(s,long=false)=>{const d=new Date(s+'T12:00:00');return Number.isNaN(d.getTime())?'Invalid Date':dateFormats[Number(long)].format(d);};
const movement=v=>v>0?'up':v<0?'down':'flat';
const escape=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const mobileChart=()=>typeof window.matchMedia==='function'&&window.matchMedia('(max-width:760px)').matches;
const baseOptions={responsive:true,maintainAspectRatio:false,animation:false,interaction:{mode:'index',intersect:false},plugins:{legend:{display:false},tooltip:{backgroundColor:'#183c3a',padding:12,titleFont:{size:11},bodyFont:{size:11},displayColors:true}},layout:{padding:{right:8,top:8}},scales:{x:{grid:{display:false},border:{display:false},ticks:{maxTicksLimit:6,maxRotation:0,color:'#72817a',font:{size:10},callback:function(value){return dayLabel(D.dates[value]);}}},y:{border:{display:false},grid:{color:'#e6e6dd'},ticks:{color:'#72817a',font:{size:10}}}}};
const cursor={id:'selectedDay',afterDatasetsDraw(chart){const {ctx,chartArea,scales}=chart;if(!chartArea)return;const x=scales.x.getPixelForValue(selected);if(x<chartArea.left||x>chartArea.right)return;ctx.save();ctx.setLineDash([3,5]);ctx.strokeStyle='#8c9c88';ctx.beginPath();ctx.moveTo(x,chartArea.top);ctx.lineTo(x,chartArea.bottom);ctx.stroke();ctx.restore();}};
// One selected date for all readouts, with vertical page scrolling left to the browser.
function bindChartScrub(chart){
 const canvas=chart.canvas;
 if(!canvas||typeof canvas.addEventListener!=='function')return;
 canvas.style.touchAction='pan-y pinch-zoom';
 let gesture=null;
 function indexAt(event,clamp=false){
  const rect=canvas.getBoundingClientRect(),area=chart.chartArea,scale=chart.scales?.x;
  if(!area||!scale||!rect.width||!rect.height)return null;
  const x=(event.clientX-rect.left)*chart.width/rect.width;
  const y=(event.clientY-rect.top)*chart.height/rect.height;
  if(!clamp&&(x<area.left||x>area.right||y<area.top||y>area.bottom))return null;
  const i=Math.round(scale.getValueForPixel(Math.max(area.left,Math.min(area.right,x))));
  return Number.isFinite(i)?Math.max(scale.min??0,Math.min(scale.max??D.dates.length-1,i)):null;
 }
 function choose(event,clamp=false){
  const i=indexAt(event,clamp);
  if(Number.isInteger(i)&&i!==selected)setDay(i);
 }
 canvas.addEventListener('pointerdown',event=>{
  if(event.isPrimary===false||event.pointerType==='mouse'||indexAt(event)===null)return;
  gesture={id:event.pointerId,x:event.clientX,y:event.clientY,axis:null};
 });
 canvas.addEventListener('pointermove',event=>{
  if(event.isPrimary===false)return;
  if(event.pointerType==='mouse'){choose(event);return;}
  if(!gesture||gesture.id!==event.pointerId)return;
  const dx=Math.abs(event.clientX-gesture.x),dy=Math.abs(event.clientY-gesture.y);
  if(!gesture.axis&&Math.max(dx,dy)>=6)gesture.axis=dx>dy?'x':'y';
  if(gesture.axis==='x')choose(event,true);
 });
 canvas.addEventListener('pointerup',event=>{
  if(!gesture||gesture.id!==event.pointerId)return;
  if(gesture.axis==='x')choose(event,true);
  else if(!gesture.axis)choose(event);
  gesture=null;
 });
 const cancel=event=>{if(gesture?.id===event.pointerId)gesture=null;};
 canvas.addEventListener('pointercancel',cancel);
 canvas.addEventListener('lostpointercapture',cancel);
}
function makeChart(id, datasets, unit, provisional=false){const options=structuredClone(baseOptions);options.plugins.tooltip.enabled=!mobileChart();options.events=['mousemove','mouseout','click'];options.scales.x.ticks.callback=function(value){return dayLabel(D.dates[value]);};options.scales.y.title={display:true,text:unit==='€'?'€/L TTC':'c€/L hors TVA',color:'#183c3a',font:{size:12,weight:'bold'}};options.scales.y.ticks.maxTicksLimit=6;options.scales.y.ticks.callback=v=>nf(v,unit==='€'?3:2)+(unit==='€'?' €':'');options.plugins.tooltip.callbacks={title:items=>dayLabel(D.dates[items[0].dataIndex],true),label:ctx=>`${ctx.dataset.label} : ${nf(ctx.parsed.y,unit==='€'?3:2)} ${unit==='€'?'€/L TTC':'c€/L hors TVA'}${provisional?' · diagnostic':''}`};options.onClick=(event,elements,chart)=>{let i=elements[0]?.index;if(i===undefined){const rect=chart.canvas.getBoundingClientRect();const e=event.native;if(e)i=Math.round(chart.scales.x.getValueForPixel(e.clientX-rect.left));}if(Number.isInteger(i)&&i>=0&&i<D.dates.length&&i!==selected)setDay(i);};const chart=new Chart($(id),{type:'line',data:{labels:D.dates,datasets},options,plugins:[cursor]});bindChartScrub(chart);return chart;}
function line(label,color,dashed=false){return {label,data:[],borderColor:color,backgroundColor:color,borderWidth:2,pointRadius:0,pointHoverRadius:4,pointHitRadius:14,tension:.15,borderDash:dashed?[5,4]:[],spanGaps:false};}
// Functions cannot be structured-cloned. Keep cloning to serializable options and restore callbacks.
delete baseOptions.scales.x.ticks.callback;
const charts={corse:makeChart('corse-chart',[line('Corse','#245d55')],'€'),gaps:makeChart('gap-chart',[line('Toutes stations Bouches-du-Rhône','#ae6b57'),line('Réseau traditionnel Bouches-du-Rhône','#245d55')],'c'),total:makeChart('total-chart',[line('Sous-ensemble Total identifié','#aa7835',true)],'c',true)};
charts.interco=makeChart('interco-chart',[line('Intercommunalité','#245d55'),line('Corse','#aa7835',true)],'€');

/* C3: the canvas tooltip is unreadable on narrow screens; use full-width HTML below each chart. */
const c3MobilePanels={};
Object.entries(charts).forEach(([key,chart])=>{
 const wrap=chart.canvas?.parentElement;
 if(!wrap||typeof wrap.insertAdjacentElement!=='function')return;
 const panel=document.createElement('div');
 panel.className='c3-mobile-chart-readout';
 panel.setAttribute('role','status');
 panel.setAttribute('aria-live','polite');
 wrap.insertAdjacentElement('afterend',panel);
 c3MobilePanels[key]=panel;
});
function renderMobileChartReadouts(){
 for(const [key,panel] of Object.entries(c3MobilePanels)){
  const chart=charts[key],unit=chart.options.scales.y.title.text;
  const digits=unit==='€/L TTC'?3:2;
  const items=chart.data.datasets.map(ds=>{
   const value=ds.data?.[selected];
   const display=typeof value==='number'&&Number.isFinite(value)?nf(value,digits)+' '+unit:'—';
   const color=escape(ds.borderColor||'#245d55');
   return '<div class="c3-mobile-chart-readout-row">'+
    '<span class="c3-mobile-chart-readout-label"><i aria-hidden="true" style="background:'+color+'"></i>'+escape(ds.label)+'</span>'+
    '<strong class="c3-mobile-chart-readout-value">'+escape(display)+'</strong></div>';
  }).join('');
  panel.innerHTML='<strong class="c3-mobile-chart-readout-date">'+escape(dayLabel(D.dates[selected],true))+
   '</strong>'+items;
 }
}
if(typeof window.addEventListener==='function'){
 window.addEventListener('resize',()=>{
  const enabled=!mobileChart();
  Object.values(charts).forEach(chart=>{
   if(chart.options.plugins.tooltip.enabled!==enabled){
    chart.options.plugins.tooltip.enabled=enabled;
    chart.update('none');
   }
  });
 });
}

function setDay(index){selected=Math.max(0,Math.min(D.dates.length-1,index));render();}
const referenceDate='2026-10-30';
function referenceChanges(index){
 const baseline=D.dates.indexOf(referenceDate),regions=D.fuels.Gazole.regions;
 const peers=Object.entries(regions).filter(([name])=>name!=='Corse');
 if(baseline<0||index<baseline||peers.length!==12)return null;
 const series=[regions.Corse,...peers.map(([,values])=>values)];
 if(!series.every(values=>Number.isFinite(values?.[baseline])&&Number.isFinite(values?.[index])))return null;
 const change=values=>100*(values[index]-values[baseline]);
 // Average the twelve regional changes with equal weights, excluding Corsica.
 // Round only for display, after averaging all available published regional means.
 return {corse:change(regions.Corse),regions:peers.reduce((sum,[,values])=>sum+change(values),0)/12};
}
function renderReference(){
 $('october-reference').hidden=fuel!=='Gazole';
 $('daily-metrics').classList.toggle('with-reference',fuel==='Gazole');
 const changes=fuel==='Gazole'?referenceChanges(selected):null;
 for(const [id,key] of [['reference-corse','corse'],['reference-regions','regions']]){
  const value=changes?changes[key]:null,element=$(id);
  // Avoid a coloured signed zero when the displayed change rounds to 0.0.
  const visible=value!==null&&Math.abs(value)<0.05?0:value;
  element.innerHTML=visible===null?'—':`${sign(visible,1)} <small>c€/L</small>`;
  element.className=visible===null?'flat':movement(visible);
 }
}
function intercoDelta(values,index,baseline){return baseline>=0&&index>=baseline&&Number.isFinite(values[index])&&Number.isFinite(values[baseline])?Math.round((values[index]-values[baseline])*100000)/1000:null;}
function renderInterco(){
 const node=D.fuels[fuel].intercos[interco],values=node.prices,value=values[selected],n=node.counts[selected];
 $('interco-select').value=interco;$('interco-compare').value=intercoCompare;
 const comparison=comparisonNode();
 $('interco-compare-date').textContent=dayLabel(D.dates[selected],true)+' · '+fuel+' TTC';
 $('interco-compare-price').innerHTML=Number.isFinite(comparison.prices[selected])?nf(comparison.prices[selected],3)+' <small>€/L</small>':'—';$('interco-date').textContent=dayLabel(D.dates[selected],true)+' · '+fuel+' TTC';
 $('interco-price').innerHTML=Number.isFinite(value)?nf(value,3)+' <small>€/L</small>':'—';
 const show=(id,delta)=>{const e=$(id),v=delta!==null&&Math.abs(delta)<0.05?0:delta;e.innerHTML=v===null?'—':sign(v,1)+' <small>c€/L</small>';e.className=v===null?'flat':movement(v);};
 show('interco-compare-change',selected?intercoDelta(comparison.prices,selected,selected-1):null);
 show('interco-change',selected?intercoDelta(values,selected,selected-1):null);
 $('interco-reference-block').hidden=fuel!=='Gazole';show('interco-reference',intercoDelta(values,selected,D.dates.indexOf(referenceDate)));
 $('interco-sample').textContent=n?`${n} station${n>1?'s':''} retenue${n>1?'s':''} pour le ${fuel==='Gazole'?'gazole':'SP95'}.`:'Aucun prix retenu pour ce carburant ce jour-là.';
 const changed=selected>0&&node.samples[selected]!==node.samples[selected-1],warnings=[];
 if(n>0&&n<3)warnings.push('Échantillon limité : moins de trois stations.');
 if(changed)warnings.push('Les stations retenues diffèrent de la veille : la variation peut aussi refléter ce changement.');
 $('interco-warning').hidden=!warnings.length;$('interco-warning').textContent=warnings.join(' ');
 charts.interco.data.datasets[0].label=node.name;charts.interco.data.datasets[0].data=values;charts.interco.data.datasets[1].data=comparison.prices;charts.interco.data.datasets[1].label=comparison.name;
 $('interco-legend-left').textContent=node.name;$('interco-legend-right').textContent=comparison.name;
 $('interco-table-left').textContent=node.name+' · €/L';$('interco-table-right').textContent=comparison.name+' · €/L';
 const comparisonWarnings=[];
 if(comparison.counts&&comparison.counts[selected]<3)comparisonWarnings.push(comparison.counts[selected]?'Échantillon limité : moins de trois stations.':'Aucun prix retenu ce jour-là.');
 if(comparison.samples&&selected>0&&comparison.samples[selected]!==comparison.samples[selected-1])comparisonWarnings.push('Les stations retenues diffèrent de la veille.');
 $('interco-compare-warning').hidden=!comparisonWarnings.length;$('interco-compare-warning').textContent=comparisonWarnings.join(' ');
 $('interco-chart').setAttribute('aria-label',`${fuel} · prix moyens TTC · ${node.name} et ${comparison.name}`);
 $('interco-caption').textContent=`${node.name} / ${comparison.name} · ${fuel} · prix TTC et variation quotidienne`;
 $('interco-values').innerHTML=D.dates.map((d,i)=>{const delta=i?intercoDelta(values,i,i-1):null;return `<tr class="${i===selected?'selected-row':''}"><td>${dayLabel(d)}</td><td>${Number.isFinite(values[i])?nf(values[i],3):'—'}</td><td>${delta===null?'—':sign(delta,1)}</td><td>${node.counts[i]}</td><td>${Number.isFinite(comparison.prices[i])?nf(comparison.prices[i],3):'—'}</td></tr>`;}).join('');
}
function exportInterco(){
 const node=D.fuels[fuel].intercos[interco],comparison=comparisonNode(),quote=v=>'"'+String(v).replaceAll('"','""')+'"';
 const header=['date','carburant','epci_siren','intercommunalite','prix_moyen_TTC_EUR_L','variation_veille_c_L','stations_retenues','comparaison_TTC_EUR_L','territoire_comparaison'];
 if(fuel==='Gazole')header.push('evolution_depuis_30_octobre_c_L');
 const rows=D.dates.map((d,i)=>[d,fuel,interco,node.name,node.prices[i]??'',i?intercoDelta(node.prices,i,i-1)??'':'',node.counts[i],comparison.prices[i]??'',comparison.name,...(fuel==='Gazole'?[intercoDelta(node.prices,i,D.dates.indexOf(referenceDate))??'']:[])]);
 const url=URL.createObjectURL(new Blob(['\ufeff'+[header,...rows].map(row=>row.map(quote).join(';')).join('\r\n')],{type:'text/csv;charset=utf-8'}));
 const a=document.createElement('a');a.href=url;a.download=`C3_${fuel}_interco_${interco}_vs_${intercoCompare}_${D.start}_${D.end}.csv`;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
}
function render(){
 const current=D.fuels[fuel], ds=D.dates[selected], prices=current.regions.Corse, start=prices[0], total=fuel==='Gazole'?totalSeries(current)[selected]:null;
 $('sp95-context').hidden=fuel!=='SP95';
 renderReference();
 renderInterco();
 $('date').min=D.start;$('date').max=D.end;$('day-range').max=D.dates.length-1;
 $('date').value=ds;$('day-range').value=selected;$('prev').disabled=selected===0;$('next').disabled=selected===D.dates.length-1;
 document.querySelectorAll('[data-fuel]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.fuel===fuel)));
 document.querySelectorAll('.fuel-name').forEach(e=>e.textContent=fuel==='Gazole'?'gazole':'SP95');
 $('metric-price').innerHTML=`${nf(prices[selected],3)} <small>€/L</small>`;
 $('metric-price-date').textContent=dayLabel(ds,true);
 const delta=Math.round((prices[selected]-start)*100000)/1000;
 $('metric-change').innerHTML=`${sign(delta,1)} <small>c€/L</small>`;$('metric-change').className=movement(delta);
 $('metric-gap').innerHTML=`${sign(current.gaps.reseau[selected])} <small>c€/L</small>`;
 const sorted=Object.entries(current.regions).sort((a,b)=>b[1][selected]-a[1][selected]||a[0].localeCompare(b[0],'fr'));
 $('ranking-date').textContent=dayLabel(ds,true);
 $('ranking-body').innerHTML=sorted.map(([region,series],i)=>{const r=1+sorted.filter(([,values])=>values[selected]>series[selected]).length;const d=selected?Math.round((series[selected]-series[selected-1])*100000)/1000:null;return `<tr class="${region==='Corse'?'corse-row':''}"><td>${r}</td><td><span class="region-name"><i class="region-color" style="background:${D.colors[region]}"></i>${escape(region)}</span></td><td class="${d===null?'flat':movement(d)}" title="${d===null?'Pas de journée précédente dans la période':sign(d,1)+' c€/L depuis la veille'}">${d===null?'—':(d>0?'↗ ':d<0?'↘ ':'→ ')+sign(d,1)}</td><td>${nf(series[selected],3)}</td></tr>`;}).join('');
 $('corse-values').innerHTML=D.dates.map((d,i)=>`<tr class="${i===selected?'selected-row':''}"><td>${dayLabel(d)}</td><td>${nf(prices[i],3)} €</td><td>${i?sign((prices[i]-prices[i-1])*100,1)+' c€':'—'}</td></tr>`).join('');
 $('gap-values').innerHTML=D.dates.map((d,i)=>`<tr class="${i===selected?'selected-row':''}"><td>${dayLabel(d)}</td><td>${sign(gapSeries(current,'all')[i])}</td><td>${sign(gapSeries(current,'reseau')[i])}</td></tr>`).join('');
 charts.corse.data.datasets[0].data=prices;
 charts.gaps.data.datasets[0].data=gapSeries(current,'all');charts.gaps.data.datasets[1].data=gapSeries(current,'reseau');
 setChartTax(charts.gaps,gapTax);
 $('territory-subtitle').innerHTML=`Même carburant dans les deux territoires · écart ${taxLabel(gapTax)}<br>Deux références : toutes stations et réseau traditionnel`;
 $('gap-caption').textContent='Écarts Corse moins Bouches-du-Rhône · c€/L '+taxLabel(gapTax);
 $('gap-source').textContent=gapTax==='ttc'?'Écarts des prix payés · c€/L TTC · mêmes stations retenues':'Écarts quotidiens vérifiés à partir des données sources · c€/L hors TVA · TVA neutralisée';
 $('gap-chart').setAttribute('aria-label','Écarts journaliers '+taxLabel(gapTax)+' entre la Corse et les Bouches-du-Rhône');
 document.querySelectorAll('[data-gap-tax]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.gapTax===gapTax)));
 document.querySelectorAll('[data-brand-tax]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.brandTax===brandTax)));
 $('e10-summary').textContent='Voir les écarts jour par jour · c€/L '+taxLabel(brandTax);

 const e10=fuel==='SP95', isEni=brand==='ENI', withAccess=totalScope==='all', scopeLabel=withAccess?'Access inclus':'hors Access';
 $('total-scope-controls').hidden=e10||isEni;
 $('total-access-note').hidden=e10||isEni;
 const totalStart=D.dates.findIndex(day=>day>='2026-10-15');
 charts.total.options.scales.x.min=!e10&&!isEni&&totalStart>=0?totalStart:0;
 document.querySelectorAll('[data-total-scope]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.totalScope===totalScope)));
 const kicker=$('comparison-kicker');if(kicker)kicker.textContent=e10?'04 — Comparaison SP95 / E10':'04 — À enseigne comparable';
 const scope=$('comparison-scope');if(scope)scope.textContent=e10?'Deux carburants différents · '+taxLabel(brandTax):isEni?'Réseau traditionnel · hors GMS et low-cost':withAccess?'Réseau Total · Access inclus dans les BdR':'Réseau traditionnel · hors GMS et low-cost';
 $('brand-selector').hidden=e10;
 $('vito-note').hidden=e10;
 document.querySelectorAll('[data-brand]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.brand===brand)));
 $('comparison-title').textContent=e10?'SP95 en Corse − E10 dans les Bouches-du-Rhône':`${brand==='ENI'?'Eni':'Total'} : Corse − Bouches-du-Rhône`;
 $('comparison-subtitle').textContent=e10?'Écart '+taxLabel(brandTax)+' · toutes enseignes · deux carburants différents':isEni?'Stations sous enseigne Eni · hors autoroutes':withAccess?'Corse : Total / TotalEnergies et Contact · BdR : Total Access compris · hors autoroutes et Élan':'Total / TotalEnergies et Contact · hors Access, autoroutes et Élan';
 $('comparison-panel').classList.toggle('provisional-panel',!e10);

 for(const id of ['e10-note','e10-legend','e10-details'])$(id).hidden=!e10;
 $('small-sample').hidden=e10||isEni||total.n_bdr>=5;
 $('small-sample').textContent='Échantillon restreint : peu de stations Total disposent d’un prix de gazole retenu dans les Bouches-du-Rhône ce jour-là. La comparaison doit être interprétée avec prudence.';
 $('comparison-source').textContent=e10?'Écarts issus des déclarations officielles · SP95 Corse / E10 Bouches-du-Rhône · '+taxLabel(brandTax):`Écart ${isEni?'Eni':'Total · '+scopeLabel} · c€/L ${taxLabel(brandTax)} · ${isEni?'stations retenues selon les critères de fiabilité':total.n_corse+' stations en Corse / '+total.n_bdr+' dans les BdR le '+dayLabel(ds)}`;
 $('total-chart').setAttribute('aria-label',e10?'Écarts '+taxLabel(brandTax)+' entre le SP95 en Corse et l’E10 dans les Bouches-du-Rhône':`Écart ${isEni?'Eni':'Total · '+scopeLabel} ${taxLabel(brandTax)}`);
 setChartTax(charts.total,brandTax,!e10&&!isEni);
 if(e10){
  charts.total.data.datasets=[line('SP95 Corse − E10 Bouches-du-Rhône · toutes stations','#ae6b57'),line('SP95 Corse − E10 Bouches-du-Rhône · réseau traditionnel','#245d55')];
  charts.total.data.datasets[0].data=brandValues(current,'e10_all');charts.total.data.datasets[1].data=brandValues(current,'e10_reseau');
  $('e10-values').innerHTML=D.dates.map((d,i)=>`<tr class="${i===selected?'selected-row':''}"><td>${dayLabel(d)}</td><td style="font-size:15px;font-weight:600">${sign(brandValues(current,'e10_all')[i])}</td><td style="font-size:15px;font-weight:600">${sign(brandValues(current,'e10_reseau')[i])}</td></tr>`).join('');
 }else if(isEni){charts.total.data.datasets=[line('Eni Corse − Bouches-du-Rhône','#245d55')];charts.total.data.datasets[0].data=brandValues(current,'eni');}else{charts.total.data.datasets=[line('Total Corse − Total BdR · '+scopeLabel,'#aa7835',true)];charts.total.data.datasets[0].data=brandValues(current,totalScope==='all'?'total_all':'total');}

 Object.values(charts).forEach(chart=>{chart.data.datasets.forEach(s=>{s.pointRadius=D.dates.map((_,i)=>i===selected?4:0);s.pointBackgroundColor=s.borderColor;s.pointBorderColor='#fffefa';s.pointBorderWidth=2;});chart.update('none');});
 renderMobileChartReadouts();
 if($('history-dialog').open)renderHistory();
}
function renderHistory(){const current=D.fuels[fuel];$('history-caption').textContent=`${fuel} · prix moyens régionaux TTC · du ${dayLabel(D.dates[0],true)} au ${dayLabel(D.end,true)}.`;$('history-head').innerHTML='<tr><th>Région</th>'+D.dates.map((d,i)=>`<th class="${i===selected?'selected-col':''}">${dayLabel(d)}</th>`).join('')+'</tr>';$('history-body').innerHTML=Object.entries(current.regions).sort(([a],[b])=>a==='Corse'?-1:b==='Corse'?1:a.localeCompare(b,'fr')).map(([name,series])=>`<tr class="${name==='Corse'?'history-corse':''}"><td>${escape(name)}</td>${series.map((v,i)=>`<td class="${i===selected?'selected-col':''}">${nf(v,3)}</td>`).join('')}</tr>`).join('');}
function exportCsv(){
 const current=D.fuels[fuel],regions=Object.keys(current.regions).sort((a,b)=>a.localeCompare(b,'fr'));
 const header=['date','carburant',...regions.map(r=>r+'_TTC_EUR_L'),`ecart_Corse_Bouches-du-Rhône_toutes_${gapTax==='ttc'?'TTC':'hors_TVA'}_c_L`,`ecart_Corse_Bouches-du-Rhône_traditionnel_${gapTax==='ttc'?'TTC':'hors_TVA'}_c_L`];
 const rows=D.dates.map((d,i)=>[d,fuel,...regions.map(r=>current.regions[r][i]),gapSeries(current,'all')[i],gapSeries(current,'reseau')[i]]);
 if(fuel==='SP95'){
  header.push(`ecart_SP95_Corse_E10_Bouches_du_Rhone_toutes_${brandTax==='ttc'?'TTC':'hors_TVA'}_c_L`,`ecart_SP95_Corse_E10_Bouches_du_Rhone_traditionnel_${brandTax==='ttc'?'TTC':'hors_TVA'}_c_L`);
  rows.forEach((row,i)=>row.push(brandValues(current,'e10_all')[i],brandValues(current,'e10_reseau')[i]));
 }else if(brand==='ENI'){
  header.push(`ecart_ENI_traditionnel_Corse_Bouches_du_Rhone_${brandTax==='ttc'?'TTC':'hors_TVA'}_c_L`,'ENI_Corse_effectif','ENI_Bouches_du_Rhone_effectif');
  rows.forEach((row,i)=>row.push(brandValues(current,'eni')[i],current.eni[i].n_corse,current.eni[i].n_bdr));
 }else{
  header.push(`diagnostic_Total_${totalScope==='all'?'Access_inclus':'identifie'}_${brandTax==='ttc'?'TTC':'hors_TVA'}_c_L_NON_VALIDE`,'Total_Corse_effectif_identifie','Total_Bouches-du-Rhône_effectif_identifie','identites_historiques_manquantes');
  rows.forEach((row,i)=>{const point=totalSeries(current)[i];row.push(brandValues(current,totalScope==='all'?'total_all':'total')[i],point.n_corse,point.n_bdr,point.unresolved_ids.join(','));});
  header.push('perimetre_Total_BdR');rows.forEach(row=>row.push(totalScope==='all'?'Access inclus':'Hors Access'));
 }
 const quote=v=>'"'+String(v).replaceAll('"','""')+'"';
 const csv='\ufeff'+[header,...rows].map(row=>row.map(quote).join(';')).join('\r\n');
 const url=URL.createObjectURL(new Blob([csv],{type:'text/csv;charset=utf-8'}));
 const a=document.createElement('a');a.href=url;a.download=`C3_${fuel}_${fuel==='Gazole'&&brand==='Total'?(totalScope==='all'?'Total_Access_inclus_':'Total_hors_Access_'):''}${D.start}_${D.end}.csv`;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
}
$('interco-select').innerHTML=intercoCatalog.map(([id,node])=>`<option value="${id}">${escape(node.name)}</option>`).join('');
$('interco-select').addEventListener('change',e=>{if(D.fuels[fuel].intercos[e.target.value]){interco=e.target.value;render();}});
$('interco-compare').innerHTML='<option value="Corse">Corse</option>'+$('interco-select').innerHTML;
$('interco-compare').addEventListener('change',e=>{if(e.target.value==='Corse'||D.fuels[fuel].intercos[e.target.value]){intercoCompare=e.target.value;render();}});
$('interco-export').addEventListener('click',exportInterco);
document.querySelectorAll('[data-gap-tax]').forEach(b=>b.addEventListener('click',()=>{gapTax=b.dataset.gapTax;render();}));
document.querySelectorAll('[data-brand-tax]').forEach(b=>b.addEventListener('click',()=>{brandTax=b.dataset.brandTax;render();}));
document.querySelectorAll('[data-fuel]').forEach(b=>b.addEventListener('click',()=>{fuel=b.dataset.fuel;render();}));
document.querySelectorAll('[data-brand]').forEach(b=>b.addEventListener('click',()=>{brand=b.dataset.brand;render();}));
document.querySelectorAll('[data-total-scope]').forEach(b=>b.addEventListener('click',()=>{totalScope=b.dataset.totalScope;render();}));
$('date').addEventListener('change',e=>{const index=D.dates.indexOf(e.target.value);if(index>=0)setDay(index);else e.target.value=D.dates[selected];});
$('day-range').addEventListener('input',e=>setDay(Number(e.target.value)));
$('prev').addEventListener('click',()=>setDay(selected-1));$('next').addEventListener('click',()=>setDay(selected+1));$('export').addEventListener('click',exportCsv);
$('open-history').addEventListener('click',()=>{renderHistory();$('history-dialog').showModal();});$('close-history').addEventListener('click',()=>$('history-dialog').close());
$('history-dialog').addEventListener('click',e=>{if(e.target===$('history-dialog')){const r=e.target.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)e.target.close();}});
// Only embedded copies report their public layout size to their parent page.
if(window.parent&&window.parent!==window){
 let previousLayout='',pendingLayout=false;
 let parentOrigin='*';
 try{if(document.referrer)parentOrigin=new URL(document.referrer).origin;}catch{}
 const reportLayout=()=>{
  pendingLayout=false;
  const height=Math.ceil(document.body.getBoundingClientRect().height),dialogOpen=$('history-dialog').open;
  const key=height+':'+dialogOpen;
  if(height>0&&key!==previousLayout){
   previousLayout=key;
   window.parent.postMessage({type:'a4c:c3-layout',height,dialogOpen},parentOrigin);
  }
 };
 const queueLayout=()=>{if(!pendingLayout){pendingLayout=true;requestAnimationFrame(reportLayout);}};
 if(typeof ResizeObserver!=='undefined')new ResizeObserver(queueLayout).observe(document.body);
 if(typeof MutationObserver!=='undefined')new MutationObserver(queueLayout).observe($('history-dialog'),{attributes:true,attributeFilter:['open']});
 window.addEventListener('message',event=>{
  if(event.source===window.parent&&event.data?.type==='a4c:c3-measure'){previousLayout='';queueLayout();}
 });
 window.addEventListener('load',queueLayout);
 window.addEventListener('resize',queueLayout);
 if(document.fonts)document.fonts.ready.then(queueLayout);
 queueLayout();
}
render();
})();

