// Turn a Date into YYYY-MM-DD
function toDateValue(date) {
    const year = date.getFullYear();
    const month = String(date.getMonth() + 1).padStart(2, "0");
    const day = String(date.getDate()).padStart(2, "0");
    return year + "-" + month + "-" + day;
}

// Show a date like 05 Oct 2026
function formatDate(dateText) {
    return new Date(dateText + "T00:00:00").toLocaleDateString("en-ZA", {
        day: "2-digit",
        month: "short",
        year: "numeric"
    });
}


function initialiseBillsPage() {
    const data = getEyeWattData();
    const content = document.querySelector("#billsContent");

    const today = new Date();
    const monthAgo = new Date();
    monthAgo.setDate(today.getDate() - 30);

    content.innerHTML = `
        <form class="card panel" id="billForm">

            <div class="form-grid-3">
                <label for="periodStart">
                    Period start
                    <input type="date" id="periodStart" required>
                </label>

                <label for="periodEnd">
                    Period end
                    <input type="date" id="periodEnd" required>
                </label>

                <label for="actualKwh">
                    Actual usage (kWh)
                    <input type="number" id="actualKwh" min="0" step="0.1"
                           placeholder="From your meter or bill">
                </label>

                <label for="actualCost">
                    Amount paid (R)
                    <input type="number" id="actualCost" min="0" step="0.01"
                           placeholder="For example: 950">
                </label>

                <label for="topUp">
                    Prepaid top-up (R)
                    <input type="number" id="topUp" min="0" step="0.01"
                           placeholder="Prepaid households only">
                </label>
            </div>

            <p class="form-error" id="billError"></p>

            <button type="submit" class="btn btn-primary">Save Bill</button>
        </form>

        <div class="card panel">
            <h2>Your bills</h2>
            <p class="panel-note" id="estimateNote"></p>
            <div id="billList"></div>
        </div>
    `;

    const billError = document.querySelector("#billError");
    const billList = document.querySelector("#billList");

    document.querySelector("#periodStart").value = toDateValue(monthAgo);
    document.querySelector("#periodEnd").value = toDateValue(today);

    // Show the saved bills
    function renderBills() {
        const estimateKwh = calculateTotalKwh(data.appliances);

        document.querySelector("#estimateNote").textContent =
            "Your monthly estimate is " + estimateKwh.toFixed(1) + " kWh.";

        if (data.bills.length === 0) {
            billList.innerHTML = '<p class="panel-note">No bills recorded yet.</p>';
            return;
        }

        const sorted = [...data.bills].sort(
            (a, b) => b.periodEnd.localeCompare(a.periodEnd)
        );

        billList.innerHTML = `
            <div class="table-wrap">
                <table>
                    <thead>
                        <tr>
                            <th>Period</th>
                            <th class="num">Actual kWh</th>
                            <th class="num">Paid</th>
                            <th class="num">Top-up</th>
                            <th>vs estimate</th>
                            <th></th>
                        </tr>
                    </thead>
                    <tbody>
                        ${sorted.map(bill => {
                            let comparison = "–";

                            if (bill.actualKwh > 0 && estimateKwh > 0) {
                                const diff =
                                    ((bill.actualKwh - estimateKwh) / estimateKwh) * 100;
                                comparison = `
                                    <span class="badge ${diff > 10 ? "over" : ""}">
                                        ${diff > 0 ? "+" : ""}${Math.round(diff)}%
                                    </span>
                                `;
                            }

                            return `
                                <tr>
                                    <td>${formatDate(bill.periodStart)} – ${formatDate(bill.periodEnd)}</td>
                                    <td class="num">${bill.actualKwh > 0 ? bill.actualKwh.toFixed(1) : "–"}</td>
                                    <td class="num">${bill.actualCost > 0 ? "R" + bill.actualCost.toFixed(2) : "–"}</td>
                                    <td class="num">${bill.topUp > 0 ? "R" + bill.topUp.toFixed(2) : "–"}</td>
                                    <td>${comparison}</td>
                                    <td>
                                        <button type="button" class="icon-button"
                                                data-remove="${bill.id}">Delete</button>
                                    </td>
                                </tr>
                            `;
                        }).join("")}
                    </tbody>
                </table>
            </div>
        `;
    }

    // Save a bill
    document.querySelector("#billForm").addEventListener("submit", function (event) {
        event.preventDefault();
        billError.textContent = "";

        const periodStart = document.querySelector("#periodStart").value;
        const periodEnd = document.querySelector("#periodEnd").value;
        const actualKwh = Number(document.querySelector("#actualKwh").value) || 0;
        const actualCost = Number(document.querySelector("#actualCost").value) || 0;
        const topUp = Number(document.querySelector("#topUp").value) || 0;

        if (periodEnd < periodStart) {
            billError.textContent = "The end date must be after the start date.";
            return;
        }

        if (actualKwh <= 0 && actualCost <= 0 && topUp <= 0) {
            billError.textContent =
                "Enter the kWh used, the amount paid or a top-up.";
            return;
        }

        data.bills.push({
            id: "bill-" + Date.now(),
            periodStart: periodStart,
            periodEnd: periodEnd,
            actualKwh: actualKwh,
            actualCost: actualCost,
            topUp: topUp
        });

        saveEyeWattData(data);

        document.querySelector("#actualKwh").value = "";
        document.querySelector("#actualCost").value = "";
        document.querySelector("#topUp").value = "";

        renderBills();
        showToast("Bill saved.");
    });

    // Delete a bill
    billList.addEventListener("click", function (event) {
        const id = event.target.dataset.remove;
        if (!id) return;

        data.bills = data.bills.filter(bill => bill.id !== id);
        saveEyeWattData(data);
        renderBills();
    });

    renderBills();
}

initialiseBillsPage();