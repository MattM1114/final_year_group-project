// Dashboard additions use the household's saved data and keep EyeWatt's existing navigation.
const TARIFFS = {
  "City of Johannesburg": { blocks: [[350, 3.34], [500, 3.83], [Infinity, 4.37]], fixed: 241.50, type: "Inclining block" },
  "City of Ekurhuleni": { blocks: [[Infinity, 4.23]], fixed: 137.62, type: "Flat rate" },
  "City of Tshwane": { blocks: [[100, 3.24], [400, 3.79], [650, 4.13], [Infinity, 4.46]], fixed: 163.88, type: "Inclining block" },
  "Eskom Direct Supply": { blocks: [[Infinity, 3.44]], fixed: 0, type: "Flat rate (connection dependent)" }
};
const tips = {
  fridge: "Keep the fridge door closed and set it to 3–5 °C.", microwave: "Use the microwave to reheat small portions.", kettle: "Only boil the water you need.",
  stove: "Use pot lids and match the pot size to the plate.", tv: "Switch the TV off at the wall instead of leaving it on standby.", router: "Switch the router off when it is not needed.",
  laptop: "Unplug the charger once the battery is full.", heater: "Heat only the room you are in and close the doors.", fan: "Switch fans off when nobody is in the room.",
  washer: "Wash full loads in cold water.", iron: "Iron in one batch instead of a little every day.", lights: "Switch lights off in empty rooms."
};
function safeText(value) { const el = document.createElement('span'); el.textContent = String(value ?? ''); return el.innerHTML; }
function costFor(kwh, provider) {
  const tariff = TARIFFS[provider];
  if (!tariff) return { total: kwh * 3, fixed: 0, rate: 3, type: 'Default estimate' };
  let left = Math.max(0, kwh), previous = 0, energy = 0;
  tariff.blocks.forEach(([limit, rate]) => {
    const blockSize = limit === Infinity ? left : Math.max(0, Math.min(left, limit - previous));
    energy += blockSize * rate; left -= blockSize; previous = limit;
  });
  return { total: energy + tariff.fixed, fixed: tariff.fixed, energy, rate: tariff.blocks[0][1], type: tariff.type };
}
function chartSvg(items, valueKey, labelKey, colorClass = 'chart-bar') {
  if (!items.length) return '<p class="panel-note">Log usage or bills to see your trend here.</p>';
  const max = Math.max(...items.map(x => Number(x[valueKey]) || 0), 1), width = 640, height = 220, top = 15, bottom = 36, left = 40;
  const slot = (width - left - 12) / items.length, barWidth = Math.min(44, slot * .58), chartHeight = height - top - bottom;
  const grid = [0, .25, .5, .75, 1].map(p => { const y = top + chartHeight * (1-p); return `<line class="grid-line" x1="${left}" x2="${width}" y1="${y}" y2="${y}"/><text x="${left-7}" y="${y+4}" text-anchor="end">${Math.round(max*p)}</text>`; }).join('');
  const bars = items.map((item,i) => { const val = Math.max(0, Number(item[valueKey]) || 0), h = val/max*chartHeight, x=left+i*slot+(slot-barWidth)/2, y=top+chartHeight-h; return `<rect class="${colorClass}" x="${x}" y="${y}" width="${barWidth}" height="${h}" rx="4"><title>${safeText(item[labelKey])}: ${val.toFixed(1)}</title></rect><text x="${x+barWidth/2}" y="${height-12}" text-anchor="middle">${safeText(item[labelKey])}</text>`; }).join('');
  return `<div class="chart-wrap"><svg class="chart" viewBox="0 0 ${width} ${height}" role="img" aria-label="Usage trend chart">${grid}${bars}</svg></div><p class="interactive-chart-note">Select a period above to change the report window. Hover or tap a bar to inspect its value.</p>`;
}
let DASHBOARD_PERIOD = 4;
async function initialiseDashboard() {
  let data;
  try {
    data = await loadEyeWattDataFromDatabase();
  } catch (error) {
    const content = document.querySelector('#dashboardContent');
    if (content) content.innerHTML = `<div class="card panel"><p class="form-error">${safeText(error.message)}</p></div>`;
    return;
  }
  const household = data.household, appliances = data.appliances || [], content = document.querySelector('#dashboardContent');
  const firstName = (data.user.name || 'Guest').split(' ')[0];
  document.querySelector('#welcomeHeading').textContent = `Hello, ${firstName}`;
  document.querySelector('#householdSummary').textContent = `${household.name} · ${household.occupants} people · ${household.municipality || 'No provider selected'}`;
  const totalKwh = calculateTotalKwh(appliances), tariff = costFor(totalKwh, household.municipality), totalCost = tariff.total;
  const budget = Number(household.budget) || 0, percent = budget > 0 ? totalCost / budget * 100 : 0;
  const sorted = [...appliances].sort((a,b) => calculateMonthlyKwh(b)-calculateMonthlyKwh(a));
  const categoryTotals = {};
  appliances.forEach(a => { const c=a.category || 'Other'; categoryTotals[c]=(categoryTotals[c]||0)+calculateMonthlyKwh(a); });
  const categoryRows = Object.entries(categoryTotals).sort((a,b)=>b[1]-a[1]);
  const biggest = Math.max(...sorted.map(a=>calculateMonthlyKwh(a)),1);
  const topRows = sorted.slice(0,5).map(a => { const kwh=calculateMonthlyKwh(a); return `<div class="bar-row"><div class="bar-label"><span>${safeText(a.name)}</span><span>${kwh.toFixed(1)} kWh · R${costFor(kwh, household.municipality).total.toFixed(2)}/mo</span></div><div class="bar-track"><div class="bar-fill" style="width:${Math.min(100,kwh/biggest*100)}%"></div></div></div>`; }).join('');
  const categoryColors = ['#238b68','#5a9de0','#f0b44d','#9b7bd3','#e47d67','#65b8bd','#a3b85b'];
  const categoryTotal = categoryRows.reduce((sum, row) => sum + row[1], 0);
  let pieAngle = 0;
  const pieStops = categoryRows.map(([name, kwh], i) => { const start = pieAngle; pieAngle += categoryTotal ? kwh / categoryTotal * 360 : 0; return `${categoryColors[i % categoryColors.length]} ${start}deg ${pieAngle}deg`; });
  const pieHtml = categoryRows.length ? `<div class="category-visual"><button type="button" class="category-pie" id="categoryPie" style="background:conic-gradient(${pieStops.join(',')})" aria-label="Appliance category pie chart"><span><strong>${categoryTotal.toFixed(0)}</strong><small>kWh / month</small></span></button><div class="pie-legend">${categoryRows.map(([name,kwh],i)=>`<button type="button" class="pie-legend-item" data-category="${safeText(name)}"><i style="background:${categoryColors[i % categoryColors.length]}"></i><span>${safeText(name)}</span><strong>${categoryTotal ? Math.round(kwh/categoryTotal*100) : 0}%</strong></button>`).join('')}</div></div>` : '<p class="panel-note">Add appliances to see your category breakdown.</p>';
  const categoryRowsHtml = categoryRows.map(([name,kwh],i)=>`<button type="button" class="bar-row category-bar-row" data-category="${safeText(name)}"><span class="bar-label"><span>${safeText(name)}</span><span>${kwh.toFixed(1)} kWh</span></span><span class="bar-track"><span class="bar-fill" style="width:${kwh/Math.max(...categoryRows.map(x=>x[1]),1)*100}%;background:${categoryColors[i % categoryColors.length]}"></span></span></button>`).join('');
  const weeks = (data.weeks||[]).filter(w=>!w.unusual).sort((a,b)=>(a.weekStart||'').localeCompare(b.weekStart||'')).slice(-DASHBOARD_PERIOD).map(w=>({label:(w.weekStart||'').slice(5),kwh:Number(w.kwh)||0}));
  const bills = (data.bills||[]).filter(b=>Number(b.actualKwh)>0).sort((a,b)=>(a.periodEnd||'').localeCompare(b.periodEnd||'')).slice(-DASHBOARD_PERIOD).map(b=>({label:(b.periodEnd||'').slice(5),kwh:Number(b.actualKwh)||0}));
  const alerts=[];
  if (budget>0 && totalCost>budget) alerts.push(`<li class="alert-item danger"><strong>Budget exceeded</strong><span>Your current estimate is R${(totalCost-budget).toFixed(2)} above your R${budget.toFixed(2)} budget.</span></li>`);
  else if (budget>0 && percent>=80) alerts.push(`<li class="alert-item warning"><strong>Approaching your budget</strong><span>You have used about ${Math.round(percent)}% of your monthly budget based on the estimate.</span></li>`);
  if (weeks.length>=2) { const last=weeks[weeks.length-1].kwh, prev=weeks[weeks.length-2].kwh; if(prev>0 && last>prev*1.25) alerts.push(`<li class="alert-item warning"><strong>Usage increased</strong><span>Your latest normal week is ${Math.round((last/prev-1)*100)}% higher than the previous logged week.</span></li>`); }
  if (!alerts.length) alerts.push('<li class="alert-item"><strong>No current alerts</strong><span>Keep logging weekly usage and bills so EyeWatt can spot changes over time.</span></li>');
  const tipsHtml=sorted.slice(0,3).map(a=>`<li><strong>${safeText(a.name)}:</strong> ${tips[a.id]||'Check that it is not left on when not needed.'}</li>`).join('');
  const costLabel = household.municipality ? `${safeText(household.municipality)} · ${tariff.type}` : 'Select a provider in Home Setup for a tariff-based estimate.';
  content.innerHTML = `
    <section class="stat-grid overview-grid">
      <div class="card stat-card highlight"><small>Estimated monthly cost</small><strong>R${totalCost.toFixed(2)}</strong><span>${costLabel}</span></div>
      <div class="card stat-card"><small>Estimated monthly usage</small><strong>${totalKwh.toFixed(1)} kWh</strong><span>${appliances.length} appliance${appliances.length===1?'':'s'} included</span></div>
      <div class="card stat-card"><small>Predicted month-end</small><strong id="dashboardPrediction">—</strong><span id="dashboardPredictionNote">Based on your own actual bill readings</span><a href="ml.html">View ML details →</a></div>
      <div class="card stat-card"><small>Daily average (estimate)</small><strong>${(totalKwh/30).toFixed(1)} kWh</strong><span>Based on your selected appliances</span></div>
    </section>
    <section class="panel-grid">
      <div class="card panel"><h2>Visual reports</h2><p class="panel-note">Recent normal weekly usage (kWh). Unusual weeks are excluded from this trend.</p>${chartSvg(weeks,'kwh','label')}</div>
      <div class="card panel"><h2>Usage by category</h2><p class="panel-note">Estimated monthly consumption by appliance category. Select a slice or category to highlight it.</p>${pieHtml}<div class="category-bars-heading">Category comparison</div>${categoryRowsHtml}</div>
    </section>
    <section class="panel-grid">
      <div class="card panel"><h2>Appliance insights</h2><p class="panel-note">Your highest estimated electricity consumers.</p>${topRows || '<p class="panel-note">Add appliances to identify your biggest electricity users.</p>'}<p class="panel-note"><a href="appliances.html">Manage appliances →</a></p></div>
      <div class="card panel"><h2>Alerts</h2><p class="panel-note">Based on your budget and recorded normal weeks.</p><ul class="alert-list">${alerts.join('')}</ul><h2 class="subheading">Ways to save</h2><ul class="tip-list">${tipsHtml || '<li>Add appliances to get relevant saving tips.</li>'}</ul></div>
    </section>
    <section class="panel-grid">
      <div class="card panel"><h2>Actual bill usage</h2><p class="panel-note">Recorded kWh from bills. These values are actual readings, not appliance estimates.</p>${chartSvg(bills,'kwh','label','chart-bar actual-bar')}<a href="bills.html" class="btn btn-secondary small">Log a bill</a></div>
      <div class="card panel"><h2>Tariff and budget</h2><p class="panel-note">${costLabel}</p><div class="bar-label"><span>Estimated budget used</span><span>${budget>0?Math.round(percent)+'%':'No budget set'}</span></div><div class="bar-track"><div class="bar-fill ${percent>100?'danger':percent>=80?'warning':''}" style="width:${budget>0?Math.min(percent,100):0}%"></div></div><p class="panel-note">Energy charge estimate: R${(tariff.energy ?? totalCost).toFixed(2)}${tariff.fixed?` · Fixed monthly charge: R${tariff.fixed.toFixed(2)}`:''}</p><a href="household.html" class="btn btn-secondary small">Review setup and tariff</a> <a href="ml.html" class="btn btn-primary small">My ML prediction</a></div>
    </section>`;
  content.querySelectorAll('[data-category]').forEach(button => button.addEventListener('click', () => { const selected = button.dataset.category; content.querySelectorAll('[data-category]').forEach(item => item.classList.toggle('selected', item.dataset.category === selected)); const target = content.querySelector('#categoryPie'); if (target) target.setAttribute('aria-label', `Selected category: ${selected}`); }));
}

document.querySelectorAll('[data-period]').forEach(button => button.addEventListener('click', () => { DASHBOARD_PERIOD = Number(button.dataset.period) || 4; document.querySelectorAll('[data-period]').forEach(b => b.classList.toggle('active', b === button)); initialiseDashboard(); }));
document.getElementById('refreshDashboard')?.addEventListener('click', () => { initialiseDashboard(); if (typeof loadDashboardForecast === 'function') loadDashboardForecast(); });
initialiseDashboard();

// Load the user's personal forecast separately; do not fabricate one if history is insufficient.
(async function loadDashboardForecast() {
  const value = document.getElementById('dashboardPrediction');
  const note = document.getElementById('dashboardPredictionNote');
  if (!value || !note) return;
  try {
    const saved = await loadEyeWattDataFromDatabase();
    const response = await fetch('/api/ml/personal-forecast', { method: 'POST', headers: { 'Content-Type': 'application/json' }, credentials: 'same-origin', body: JSON.stringify({}) });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || 'Prediction unavailable');
    if (result.ready) {
      const predictedKwh = Number(result.prediction_kwh);
      const predictedCost = costFor(predictedKwh, saved.household?.municipality).total;
      value.textContent = `${predictedKwh.toFixed(1)} kWh`;
      note.textContent = `Estimated cost R${predictedCost.toFixed(2)} · ${Number(result.readings_used)} actual bill readings`;
    } else { value.textContent = 'Not ready'; note.textContent = 'Add at least 3 bill readings with actual kWh'; }
  } catch (_) { value.textContent = 'Sign in to view'; note.textContent = 'Personal forecast needs saved bill history'; }
})();
