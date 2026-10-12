const TARIFF = 3.00; // placeholder R per kWh

// Tips for the appliances that use the most electricity
const tips = {
    fridge: "Keep the fridge door closed and set it to 3–5 °C.",
    microwave: "Use the microwave to reheat small portions instead of the stove.",
    kettle: "Only boil the water you need.",
    stove: "Use lids on pots and match the pot size to the plate.",
    tv: "Switch the TV off at the wall instead of leaving it on standby.",
    router: "Switch the router off at night.",
    laptop: "Unplug the charger once the battery is full.",
    heater: "Heat only the room you are in and close the doors.",
    fan: "Switch fans off when nobody is in the room.",
    washer: "Wash full loads in cold water.",
    iron: "Iron in one batch instead of a little every day.",
    lights: "Switch lights off in empty rooms."
};


// Stop typed text from being treated as HTML
function escapeHtml(text) {
    const div = document.createElement("div");
    div.textContent = String(text);
    return div.innerHTML;
}


function initialiseDashboard() {
    const data = getEyeWattData();
    const household = data.household;
    const appliances = data.appliances;
    const content = document.querySelector("#dashboardContent");

    // Heading
    const firstName = (data.user.name || "Guest").split(" ")[0];
    document.querySelector("#welcomeHeading").textContent = "Hello, " + firstName;
    document.querySelector("#householdSummary").textContent =
        household.name + " · " + household.occupants + " people · " +
        (household.municipality || "No municipality selected");

    // No appliances yet
    if (appliances.length === 0) {
        content.innerHTML = `
            <div class="card panel empty-state">
                <h2>No appliances yet</h2>
                <p>Choose your appliances to see your estimate.</p>
                <a href="appliances.html" class="btn btn-primary">Choose Appliances</a>
            </div>
        `;
        return;
    }

    // Totals
    const totalKwh = calculateTotalKwh(appliances);
    const totalCost = totalKwh * TARIFF;
    const budget = Number(household.budget) || 0;
    const percent = budget > 0 ? (totalCost / budget) * 100 : 0;

    // Budget colour and message
    let budgetClass = "";
    let budgetMessage = "No budget set";

    if (budget > 0 && percent > 100) {
        budgetClass = "danger";
        budgetMessage = "R" + (totalCost - budget).toFixed(2) + " over budget";
    } else if (budget > 0 && percent > 80) {
        budgetClass = "warning";
        budgetMessage = "R" + (budget - totalCost).toFixed(2) + " left. Close to budget";
    } else if (budget > 0) {
        budgetMessage = "R" + (budget - totalCost).toFixed(2) + " left";
    }

    // Biggest appliances first
    const sorted = [...appliances].sort(
        (a, b) => calculateMonthlyKwh(b) - calculateMonthlyKwh(a)
    );
    const topThree = sorted.slice(0, 3);
    const biggest = calculateMonthlyKwh(sorted[0]) || 1;

    const topRows = topThree.map(a => {
        const kwh = calculateMonthlyKwh(a);
        return `
            <div class="bar-row">
                <div class="bar-label">
                    <span>${escapeHtml(a.name)}</span>
                    <span>${kwh.toFixed(1)} kWh · R${(kwh * TARIFF).toFixed(2)}</span>
                </div>
                <div class="bar-track">
                    <div class="bar-fill" style="width:${(kwh / biggest) * 100}%"></div>
                </div>
            </div>
        `;
    }).join("");

    // Usage per category
    const categoryTotals = {};
    appliances.forEach(a => {
        const category = a.category || "Other";
        categoryTotals[category] = (categoryTotals[category] || 0) + calculateMonthlyKwh(a);
    });

    const categoryList = Object.entries(categoryTotals).sort((a, b) => b[1] - a[1]);
    const biggestCategory = categoryList[0][1] || 1;

    const categoryRows = categoryList.map(row => `
        <div class="bar-row">
            <div class="bar-label">
                <span>${escapeHtml(row[0])}</span>
                <span>${row[1].toFixed(1)} kWh</span>
            </div>
            <div class="bar-track">
                <div class="bar-fill" style="width:${(row[1] / biggestCategory) * 100}%"></div>
            </div>
        </div>
    `).join("");

    // Saving tips
    const tipRows = topThree.map(a => `
        <li>
            <strong>${escapeHtml(a.name)}:</strong>
            ${tips[a.id] || "Check that it is not left on when not needed."}
        </li>
    `).join("");

    // Put everything on the page
    content.innerHTML = `
        <section class="stat-grid">
            <div class="card stat-card highlight">
                <small>Estimated monthly cost</small>
                <strong>R${totalCost.toFixed(2)}</strong>
                <span>at R${TARIFF.toFixed(2)} per kWh</span>
            </div>
            <div class="card stat-card">
                <small>Estimated monthly usage</small>
                <strong>${totalKwh.toFixed(1)} kWh</strong>
                <span>${appliances.length} appliance${appliances.length === 1 ? "" : "s"}</span>
            </div>
            <div class="card stat-card">
                <small>Monthly budget</small>
                <strong>${budget > 0 ? "R" + budget.toFixed(2) : "Not set"}</strong>
                <span>${budgetMessage}</span>
            </div>
        </section>

        <section class="card panel">
            <h2>Budget used</h2>
            <div class="bar-label">
                <span>${Math.round(percent)}% of budget</span>
                <span>R${totalCost.toFixed(2)} of R${budget.toFixed(2)}</span>
            </div>
            <div class="bar-track">
                <div class="bar-fill ${budgetClass}" style="width:${Math.min(percent, 100)}%"></div>
            </div>
        </section>

        <section class="panel-grid">
            <div class="card panel">
                <h2>Biggest electricity users</h2>
                <p class="panel-note">The three appliances that use the most each month.</p>
                ${topRows}
            </div>
            <div class="card panel">
                <h2>Usage by category</h2>
                <p class="panel-note">Where your electricity goes.</p>
                ${categoryRows}
            </div>
        </section>

        <section class="card panel">
            <h2>Ways to save</h2>
            <p class="panel-note">Simple tips for your biggest users.</p>
            <ul class="tip-list">${tipRows}</ul>
        </section>
    `;
}

initialiseDashboard();