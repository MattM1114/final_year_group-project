const mlEl = id => document.getElementById(id);
let reportRows = [];
let reportData = null;
const money = value => Number(value || 0).toLocaleString('en-ZA', { style: 'currency', currency: 'ZAR', maximumFractionDigits: 0 });
const number = value => Number(value || 0).toLocaleString('en-ZA', { maximumFractionDigits: 1 });
const monthLabel = value => { if (!value) return 'Undated'; const d = new Date(value + 'T00:00:00'); return Number.isNaN(d.getTime()) ? value : d.toLocaleDateString('en-ZA', { month: 'short', year: '2-digit' }); };
function fitLine(values) {
  if (values.length < 3) return null;
  const meanX = (values.length - 1) / 2, meanY = values.reduce((s, v) => s + v, 0) / values.length;
  let numerator = 0, denominator = 0;
  values.forEach((v, i) => { numerator += (i - meanX) * (v - meanY); denominator += (i - meanX) ** 2; });
  const slope = denominator ? numerator / denominator : 0, intercept = meanY - slope * meanX;
  return { fitted: values.map((_, i) => Math.max(0, intercept + slope * i)), next: Math.max(0, intercept + slope * values.length) };
}
function svgGroupedChart(rows, actualKey, predictedKey, labelKey) {
  if (!rows.length) return '<p class="empty-state">No bill costs recorded yet. Add bills with actual amounts to build this chart.</p>';
  const valid = rows.filter(r => r[actualKey] > 0 || r[predictedKey] > 0);
  if (!valid.length) return '<p class="empty-state">Enter actual bill amounts to compare monthly costs.</p>';
  const width=720,height=260,left=45,right=12,top=16,bottom=42,plotH=height-top-bottom,plotW=width-left-right;
  const max=Math.max(1,...valid.flatMap(r=>[r[actualKey]||0,r[predictedKey]||0]))*1.12;
  const slot=plotW/valid.length, barW=Math.min(18,slot*.3);
  const grid=[0,.25,.5,.75,1].map(p=>{const y=top+plotH*(1-p);return `<line class="grid-line" x1="${left}" x2="${width-right}" y1="${y}" y2="${y}"/><text x="${left-7}" y="${y+4}" text-anchor="end">${Math.round(max*p)}</text>`}).join('');
  const bars=valid.map((r,i)=>{const center=left+slot*(i+.5), a=Math.max(0,r[actualKey]||0),p=Math.max(0,r[predictedKey]||0), ah=a/max*plotH,ph=p/max*plotH;return `<rect class="chart-bar" tabindex="0" aria-label="${r[labelKey]} actual ${a}, estimate ${p}" x="${center-barW-1}" y="${top+plotH-ah}" width="${barW}" height="${ah}" rx="3" style="fill:#21875c"><title>${r[labelKey]} actual: ${money(a)}</title></rect><rect class="chart-bar" tabindex="0" aria-label="${r[labelKey]} model estimate ${p}" x="${center+1}" y="${top+plotH-ph}" width="${barW}" height="${ph}" rx="3" style="fill:#4f8edc"><title>${r[labelKey]} model estimate: ${p ? money(p) : 'Not available'}</title></rect><text x="${center}" y="${height-14}" text-anchor="middle">${r[labelKey].replace(/\s+\d+$/,'')}</text>`}).join('');
  return `<div class="chart-wrap"><svg class="chart" viewBox="0 0 ${width} ${height}" role="img" aria-label="Actual and estimated monthly electricity costs">${grid}${bars}</svg></div><p class="interactive-chart-note">Hover over or focus a bar to view its value.</p>`;
}
function renderCategoryChart(data) {
  const cats={};
  (data.appliances||[]).forEach(a=>{const kwh=typeof calculateMonthlyKwh==='function'?calculateMonthlyKwh(a):0;const cat=a.category||'Other';cats[cat]=(cats[cat]||0)+Math.max(0,kwh)});
  const rows=Object.entries(cats).map(([name,kwh])=>({name,kwh,cost:kwh*getEffectiveRate(data.household?.municipality)})).sort((a,b)=>b.cost-a.cost);
  if(!rows.length)return '<p class="empty-state">Add appliances in your setup to see estimated category spending.</p>';
  const max=Math.max(...rows.map(r=>r.cost),1);
  return rows.map(r=>`<div class="bar-row"><div class="bar-label"><span>${escapeReport(r.name)}</span><span>${money(r.cost)}/mo</span></div><div class="bar-track"><div class="bar-fill" style="width:${Math.max(0,Math.min(100,r.cost/max*100))}%"></div></div><p class="panel-note">${number(r.kwh)} kWh estimated per month</p></div>`).join('');
}
function getEffectiveRate(provider) {
  const rates={'City of Johannesburg':3.34,'City of Ekurhuleni':4.23,'City of Tshwane':3.24,'Eskom Direct Supply':3.44};
  return rates[provider]||3;
}
function escapeReport(v){const e=document.createElement('span');e.textContent=String(v??'');return e.innerHTML;}
function csvCell(v){return '"'+String(v??'').replace(/"/g,'""')+'"';}
function exportReportCsv(){
  const header=['Month','Actual bill cost (ZAR)','Model fitted cost estimate (ZAR)','Actual usage (kWh)','Model fitted usage estimate (kWh)','Cost accuracy (in-sample %)'];
  const lines=[header,...reportRows.map(r=>[r.month,r.actualCost||'',r.predictedCost||'',r.actualKwh||'',r.predictedKwh||'',r.accuracy??''])].map(row=>row.map(csvCell).join(',')).join('\r\n');
  const blob=new Blob(['\ufeff'+lines],{type:'text/csv;charset=utf-8;'}),url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download='eyewatt_billing_history.csv';document.body.appendChild(a);a.click();a.remove();URL.revokeObjectURL(url);
}
function renderBillingTable(){
  const range=mlEl('historyRange')?.value||'12';let rows=[...reportRows];if(range!=='all')rows=rows.slice(-Number(range));
  if(!rows.length){mlEl('billingTable').innerHTML='<p class="empty-state">No bills recorded yet. <a href="bills.html">Add your first bill</a>.</p>';return;}
  mlEl('billingTable').innerHTML=`<table class="report-table"><thead><tr><th>Month</th><th>Actual</th><th>Model estimate</th><th>Units</th><th>Accuracy</th></tr></thead><tbody>${rows.map(r=>`<tr><td>${escapeReport(r.month)}</td><td>${r.actualCost>0?money(r.actualCost):'—'}</td><td>${r.predictedCost>0?money(r.predictedCost):'—'}</td><td>${r.actualKwh>0?number(r.actualKwh)+' kWh':'—'}</td><td>${r.accuracy==null?'—':number(r.accuracy)+'%*'}</td></tr>`).join('')}</tbody></table><p class="panel-note">*Accuracy is an in-sample fit indicator, not a validated forecast accuracy score.</p>`;
}
async function loadPersonalMlDashboard(){
  const status=mlEl('mlStatus'); let data; try { data=await loadEyeWattDataFromDatabase(); } catch(error) { status.textContent=error.message; status.classList.add('warning'); return; } reportData=data;
  const bills=(data.bills||[]).filter(b=>b.periodEnd).sort((a,b)=>a.periodEnd.localeCompare(b.periodEnd));
  const last12=bills.slice(-12);const actualCosts=last12.map(b=>Number(b.actualCost)||0);const costLine=fitLine(actualCosts.filter(v=>v>0));
  // Align cost fit only to bills that actually contain a cost; no fake zero-cost bills are introduced.
  const costBills=last12.filter(b=>Number(b.actualCost)>0);const costFit=fitLine(costBills.map(b=>Number(b.actualCost)));
  const kwhBills=last12.filter(b=>Number(b.actualKwh)>0);const kwhFit=fitLine(kwhBills.map(b=>Number(b.actualKwh)));
  const fittedCostById=new Map();if(costFit)costBills.forEach((b,i)=>fittedCostById.set(b.id||b.periodEnd,costFit.fitted[i]));
  const fittedKwhById=new Map();if(kwhFit)kwhBills.forEach((b,i)=>fittedKwhById.set(b.id||b.periodEnd,kwhFit.fitted[i]));
  reportRows=last12.map(b=>{const key=b.id||b.periodEnd,actualCost=Number(b.actualCost)||0,actualKwh=Number(b.actualKwh)||0,predictedCost=fittedCostById.get(key)||0,predictedKwh=fittedKwhById.get(key)||0;const accuracy=actualCost>0&&predictedCost>0?Math.max(0,100-Math.abs(actualCost-predictedCost)/actualCost*100):null;return {month:monthLabel(b.periodEnd),actualCost,predictedCost,actualKwh,predictedKwh,accuracy};});
  const sumCost=last12.reduce((s,b)=>s+(Number(b.actualCost)||0),0),sumKwh=last12.reduce((s,b)=>s+(Number(b.actualKwh)||0),0);
  mlEl('totalCost').textContent=sumCost?money(sumCost):'—';mlEl('totalUnits').textContent=sumKwh?number(sumKwh)+' kWh':'—';
  const previous= bills.slice(-24,-12);const previousCost=previous.reduce((s,b)=>s+(Number(b.actualCost)||0),0);mlEl('costComparison').textContent=previousCost?`${money(previousCost)} in previous 12 records`:'Actual recorded bill costs';
  const previousKwh=previous.reduce((s,b)=>s+(Number(b.actualKwh)||0),0);mlEl('unitsComparison').textContent=previousKwh?`${number((sumKwh-previousKwh)/previousKwh*100)}% vs previous 12 records`:'Actual recorded kWh';
  const highest=last12.filter(b=>Number(b.actualCost)>0).sort((a,b)=>Number(b.actualCost)-Number(a.actualCost))[0];mlEl('highestBill').textContent=highest?money(highest.actualCost):'—';mlEl('highestBillMonth').textContent=highest?monthLabel(highest.periodEnd):'No bill amounts recorded';
  const accuracies=reportRows.filter(r=>r.accuracy!=null).map(r=>r.accuracy);mlEl('modelAccuracy').textContent=accuracies.length?number(accuracies.reduce((s,v)=>s+v,0)/accuracies.length)+'%':'Not available';mlEl('accuracyNote').textContent=accuracies.length?'In-sample cost fit; not independent validation':'Need at least 3 bills with actual costs';
  mlEl('actualPredictedChart').innerHTML=svgGroupedChart(reportRows,'actualCost','predictedCost','month');mlEl('categoryChart').innerHTML=renderCategoryChart(data);renderBillingTable();
  mlEl('modelDetails').textContent=`${kwhBills.length} bill record(s) include actual kWh. ${kwhFit?'A Linear Regression trend can be fitted to this household history.':'At least three bills with actual kWh are needed for a personal next-month forecast.'} Category spend is estimated from the appliances currently saved in setup.`;
  if(kwhBills.length>=3){try{const response=await fetch('/api/ml/personal-forecast',{method:'POST',headers:{'Content-Type':'application/json'},credentials:'same-origin',body:JSON.stringify({})});const result=await response.json();if(response.ok&&result.ready){status.textContent=`Personal forecast ready: ${number(result.prediction_kwh)} kWh for the next period beginning ${result.next_period_from}. ${result.readings_used} actual bill readings used.`;}else{status.textContent=result.message||'Your personal forecast is not ready yet.';status.classList.add('warning');}}catch(_){status.textContent='The report uses your saved records. Sign in through the Flask app to request the personal forecast.';status.classList.add('warning');}}
  else{status.textContent='Add at least three different bills with actual kWh readings to enable your personal ML forecast.';status.classList.add('warning');}
}
mlEl('exportCsv')?.addEventListener('click',exportReportCsv);mlEl('historyRange')?.addEventListener('change',renderBillingTable);loadPersonalMlDashboard();
