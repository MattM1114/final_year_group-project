async function initialiseEstimatePage() {
    let data;
    try { data = await loadEyeWattDataFromDatabase(); }
    catch (error) { const target = document.querySelector("#estimateRows"); if (target) target.innerHTML = `<tr><td colspan="6">${String(error.message)}</td></tr>`; return; }
    const tableBody = document.querySelector("#estimateRows");
    const selectedTariff = document.querySelector("#selectedTariff");
    const tariffIntro = document.querySelector("#tariffIntro");
    const tariffExplanation = document.querySelector("#tariffExplanation");

    // Keep these values aligned with GAUTENG_TARIFFS in calculations.py.
    // Block limits are cumulative monthly kWh; fixed charges are monthly.
    const tariffs = {
        "City of Johannesburg": { short: "COJ", blocks: [{ limit: 350, rate: 3.34 }, { limit: 500, rate: 3.83 }, { limit: null, rate: 4.37 }], fixed: 241.50, structure: "Inclining block tariff" },
        "City of Ekurhuleni": { short: "COE", blocks: [{ limit: null, rate: 4.23 }], fixed: 137.62, threePhaseFixed: 255.60, structure: "Flat-rate tariff" },
        "City of Tshwane": { short: "COT", blocks: [{ limit: 100, rate: 3.24 }, { limit: 400, rate: 3.79 }, { limit: 650, rate: 4.13 }, { limit: null, rate: 4.46 }], fixed: 163.88, structure: "Inclining block tariff" },
        "Eskom Direct Supply": { short: "Eskom Direct Supply", blocks: [{ limit: null, rate: 3.44 }], fixed: 0, structure: "Configured flat rate" }
    };

    const provider = data.household?.municipality || "";
    const tariff = tariffs[provider] || null;

    function money(value) { return "R" + Number(value).toFixed(2); }

    function costForKwh(kwh) {
        if (!tariff) return { energy: kwh * 3.00, fixed: 0, total: kwh * 3.00 };
        let remaining = Math.max(0, kwh);
        let lower = 0;
        let energy = 0;
        tariff.blocks.forEach(block => {
            const upper = block.limit === null ? kwh : Math.min(kwh, block.limit);
            const blockUsage = Math.max(0, upper - lower);
            energy += blockUsage * block.rate;
            if (block.limit !== null) lower = block.limit;
        });
        const fixed = tariff.fixed;
        return { energy, fixed, total: energy + fixed };
    }

    function explainTariff() {
        if (!tariff) {
            selectedTariff.textContent = "No provider selected";
            tariffIntro.textContent = "Your Home Setup does not have a recognised provider selected. Select COJ, COE, COT or Eskom Direct Supply in Home Setup to see its tariff blocks and fixed charge.";
            tariffExplanation.innerHTML = "";
            return;
        }
        selectedTariff.textContent = "Your selected tariff: " + provider;
        tariffIntro.textContent = tariff.structure + ". We work out the cost using how much electricity your home uses in a month. Any monthly fixed charge is added once.";
        const lines = tariff.blocks.map((block, index) => {
            const start = index === 0 ? 0 : tariff.blocks[index - 1].limit + 1;
            const range = block.limit === null ? (index === 0 ? "All monthly usage" : "Above " + tariff.blocks[index - 1].limit + " kWh") : (index === 0 ? "0–" + block.limit + " kWh" : start + "–" + block.limit + " kWh");
            return `<li><strong>Block ${index + 1}: ${range}</strong> — ${money(block.rate)} for each unit (kWh) used in this range${block.limit === null ? "" : ". Only the units in this range cost this amount"}.</li>`;
        }).join("");
        const fixedText = provider === "City of Ekurhuleni"
            ? `Extra monthly charge: ${money(tariff.fixed)} for a standard single-phase connection, or ${money(tariff.threePhaseFixed)} for a three-phase connection. This estimate uses the single-phase amount.`
            : `Extra monthly charge: ${money(tariff.fixed)}. This is added once each month, on top of the electricity you use.`;
        tariffExplanation.innerHTML = `<p><strong>How the prices work</strong></p><p>Your electricity is split into ranges. The units you use in each range are charged at that range's price.</p><ul>${lines}</ul><p>${fixedText}</p><p><strong>In simple terms:</strong> you do not pay the highest price for every unit. Each range is charged at its own price. The extra monthly charge is separate from the cost of the electricity you use.</p>`;
    }

    function render() {
        const totalKwh = calculateTotalKwh(data.appliances);
        const costs = costForKwh(totalKwh);
        document.querySelector("#totalCost").textContent = money(costs.total) + " estimated per month";
        document.querySelector("#totalKwh").textContent = totalKwh.toFixed(1) + " kWh estimated per month";
        tableBody.innerHTML = data.appliances.map((a, index) => {
            const kwh = calculateMonthlyKwh(a);
            // Individual appliance costs are indicative blended estimates; the
            // actual block tariff and fixed charge are calculated on household total.
            const blendedRate = totalKwh > 0 ? costs.total / totalKwh : 0;
            return `<tr data-index="${index}"><td>${a.name}</td><td><input type="number" min="1" data-field="watts" value="${a.watts}"></td><td><input type="number" min="0" max="24" step="0.25" data-field="hours" value="${a.hours}"></td><td><input type="number" min="0" max="7" data-field="days" value="${a.days}"></td><td align="right">${kwh.toFixed(1)}</td><td align="right">${money(kwh * blendedRate)}</td></tr>`;
        }).join("");
    }

    tableBody.addEventListener("change", async function (event) {
        const field = event.target.dataset.field;
        if (!field) return;
        const row = event.target.closest("tr");
        const appliance = data.appliances[row.dataset.index];
        const previous = appliance[field];
        appliance[field] = Number(event.target.value);
        try {
            await apiRequest(`/api/appliances/${appliance.dbId}`, "PUT", {
                name: appliance.name, category: appliance.category,
                wattage: appliance.watts, hours: appliance.hours, days: appliance.days
            });
            saveEyeWattData(data);
            render();
        } catch (error) {
            appliance[field] = previous;
            showToast(error.message);
            render();
        }
    });

    explainTariff();
    render();
}

initialiseEstimatePage();
