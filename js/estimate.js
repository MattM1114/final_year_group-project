function initialiseEstimatePage() {
    const data = getEyeWattData();
    const tableBody = document.querySelector("#estimateRows");
    const tariffInput = document.querySelector("#tariffInput");

    // Show the totals and the table
    function render() {
        const tariff = Number(tariffInput.value) || 0;
        const totalKwh = calculateTotalKwh(data.appliances);

        document.querySelector("#totalCost").textContent =
            "R" + (totalKwh * tariff).toFixed(2) + " per month";
        document.querySelector("#totalKwh").textContent =
            totalKwh.toFixed(1) + " kWh";

        tableBody.innerHTML = data.appliances.map((a, index) => {
            const kwh = calculateMonthlyKwh(a);
            return `
                <tr data-index="${index}">
                    <td>${a.name}</td>
                    <td><input type="number" min="1" data-field="watts" value="${a.watts}"></td>
                    <td><input type="number" min="0" max="24" step="0.25" data-field="hours" value="${a.hours}"></td>
                    <td><input type="number" min="0" max="7" data-field="days" value="${a.days}"></td>
                    <td align="right">${kwh.toFixed(1)}</td>
                    <td align="right">R${(kwh * tariff).toFixed(2)}</td>
                </tr>
            `;
        }).join("");
    }

    // Recalculate when the rate changes
    tariffInput.addEventListener("input", render);

    // Save when an appliance value changes
    tableBody.addEventListener("change", function (event) {
        const field = event.target.dataset.field;
        if (!field) return;

        const row = event.target.closest("tr");
        const appliance = data.appliances[row.dataset.index];

        appliance[field] = Number(event.target.value);
        saveEyeWattData(data);
        render();
    });

    render();
}

initialiseEstimatePage();