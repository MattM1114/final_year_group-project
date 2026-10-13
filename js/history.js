// Show a date like 05 Oct
function shortDate(dateText) {
    return new Date(dateText + "T00:00:00").toLocaleDateString("en-ZA", {
        day: "2-digit",
        month: "short"
    });
}


// Draw a bar chart as SVG. Each bar is {label, value, className}
function drawBarChart(bars) {
    const width = 640;
    const height = 240;
    const left = 44;
    const top = 14;
    const bottom = 34;

    const maxValue = Math.max(...bars.map(bar => bar.value), 1);
    const chartHeight = height - top - bottom;
    const slot = (width - left - 10) / bars.length;
    const barWidth = Math.min(36, slot * 0.6);

    // Horizontal grid lines with numbers
    let grid = "";

    for (let step = 0; step <= 4; step++) {
        const value = (maxValue / 4) * step;
        const y = top + chartHeight - (value / maxValue) * chartHeight;

        grid += `
            <line class="grid-line" x1="${left}" x2="${width}" y1="${y}" y2="${y}"></line>
            <text x="${left - 6}" y="${y + 4}" text-anchor="end">${Math.round(value)}</text>
        `;
    }

    // The bars
    const shapes = bars.map((bar, index) => {
        const barHeight = (bar.value / maxValue) * chartHeight;
        const x = left + slot * index + (slot - barWidth) / 2;
        const y = top + chartHeight - barHeight;

        return `
            <rect class="${bar.className}" x="${x}" y="${y}"
                  width="${barWidth}" height="${barHeight}" rx="4">
                <title>${bar.label}: ${bar.value.toFixed(1)} kWh</title>
            </rect>
            <text x="${x + barWidth / 2}" y="${height - 12}" text-anchor="middle">
                ${bar.label}
            </text>
        `;
    }).join("");

    return `
        <svg class="chart" viewBox="0 0 ${width} ${height}">
            ${grid}
            ${shapes}
        </svg>
    `;
}


function initialiseHistoryPage() {
    const data = getEyeWattData();
    const content = document.querySelector("#historyContent");

    const weeks = [...data.weeks].sort(
        (a, b) => a.weekStart.localeCompare(b.weekStart)
    );

    const estimateKwh = calculateTotalKwh(data.appliances);

    // Average of normal weeks
    const normalWeeks = weeks.filter(week => !week.unusual);
    let averageText = "–";

    if (normalWeeks.length > 0) {
        const total = normalWeeks.reduce((sum, week) => sum + week.kwh, 0);
        averageText = (total / normalWeeks.length).toFixed(1) + " kWh";
    }

    // Weekly chart (latest 12 weeks)
    let weeklyHtml = `
        <p class="panel-note">No weeks logged yet.</p>
        <a href="weekly.html" class="btn btn-primary small">Log a Week</a>
    `;

    if (weeks.length > 0) {
        const bars = weeks.slice(-12).map(week => ({
            label: shortDate(week.weekStart),
            value: week.kwh,
            className: week.unusual ? "bar-unusual" : "bar-normal"
        }));

        weeklyHtml = `
            <p class="panel-note">Electricity used each week.</p>
            ${drawBarChart(bars)}
            <div class="legend">
                <span><i style="background:#27a874"></i>Normal week</span>
                <span><i style="background:#e0a100"></i>Unusual week</span>
            </div>
        `;
    }

    // Estimate versus actual chart (latest 4 bills with kWh)
    const billsWithKwh = [...data.bills]
        .filter(bill => bill.actualKwh > 0)
        .sort((a, b) => a.periodEnd.localeCompare(b.periodEnd))
        .slice(-4);

    let billsHtml = `
        <p class="panel-note">Add a bill with the kWh used to compare it.</p>
        <a href="bills.html" class="btn btn-primary small">Add a Bill</a>
    `;

    if (billsWithKwh.length > 0) {
        const bars = [];

        billsWithKwh.forEach(bill => {
            const month = shortDate(bill.periodEnd);

            bars.push({
                label: month + " est.",
                value: estimateKwh,
                className: "bar-estimate"
            });

            bars.push({
                label: month + " act.",
                value: bill.actualKwh,
                className: "bar-actual"
            });
        });

        billsHtml = `
            <p class="panel-note">Your estimate compared with what you used.</p>
            ${drawBarChart(bars)}
            <div class="legend">
                <span><i style="background:#d2ef7d"></i>Estimate</span>
                <span><i style="background:#145b43"></i>Actual</span>
            </div>
        `;
    }

    content.innerHTML = `
        <section class="stat-grid">
            <div class="card stat-card">
                <small>Weeks logged</small>
                <strong>${weeks.length}</strong>
                <span>${weeks.length - normalWeeks.length} marked unusual</span>
            </div>
            <div class="card stat-card">
                <small>Bills recorded</small>
                <strong>${data.bills.length}</strong>
                <span>${billsWithKwh.length} with usage in kWh</span>
            </div>
            <div class="card stat-card">
                <small>Average normal week</small>
                <strong>${averageText}</strong>
                <span>Unusual weeks left out</span>
            </div>
        </section>

        <section class="panel-grid section-gap">
            <div class="card panel">
                <h2>Weekly usage</h2>
                ${weeklyHtml}
            </div>
            <div class="card panel">
                <h2>Estimate vs actual</h2>
                ${billsHtml}
            </div>
        </section>

        <div class="card panel">
            <h2>Your data</h2>
            <p class="panel-note">
                Everything is saved in this browser only.
            </p>
            <button type="button" class="btn btn-secondary small" id="clearData"
                    style="color: var(--danger)">
                Clear All Data
            </button>
        </div>
    `;

    // Clear everything and go back to the welcome page
    document.querySelector("#clearData").addEventListener("click", function () {
        if (confirm("Delete all EyeWatt data in this browser?")) {
            localStorage.removeItem(EYEWATT_KEY);
            window.location.href = "index.html";
        }
    });
}

initialiseHistoryPage();