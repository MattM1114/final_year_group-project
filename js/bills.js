function toDateValue(date) {
    const year = date.getFullYear();
    const month = String(date.getMonth() + 1).padStart(2, "0");
    const day = String(date.getDate()).padStart(2, "0");
    return `${year}-${month}-${day}`;
}
function formatDate(dateText) {
    if (!dateText) return "—";
    return new Date(dateText + "T00:00:00").toLocaleDateString("en-ZA", { day: "2-digit", month: "short", year: "numeric" });
}
function escapeBillText(value) {
    const el = document.createElement("span"); el.textContent = String(value ?? ""); return el.innerHTML;
}

async function initialiseBillsPage() {
    const content = document.querySelector("#billsContent");
    if (!content) return;
    let data;
    try { data = await loadEyeWattDataFromDatabase(); }
    catch (error) { content.innerHTML = `<p class="form-error">${escapeBillText(error.message)}</p>`; return; }

    const today = new Date();
    const monthAgo = new Date(); monthAgo.setDate(today.getDate() - 30);
    content.innerHTML = `
        <form class="card panel" id="billForm">
            <div class="form-grid-3">
                <label for="periodStart">Period start<input type="date" id="periodStart" required></label>
                <label for="periodEnd">Period end<input type="date" id="periodEnd" required></label>
                <label for="actualKwh">Actual usage (kWh)<input type="number" id="actualKwh" min="0" step="0.1" placeholder="From your meter or bill"></label>
                <label for="actualCost">Amount paid (R)<input type="number" id="actualCost" min="0" step="0.01" placeholder="For example: 950"></label>
                <label for="topUp">Prepaid top-up (R)<input type="number" id="topUp" min="0" step="0.01" placeholder="Prepaid households only"></label>
            </div>
            <p class="form-error" id="billError" aria-live="polite"></p>
            <button type="submit" class="btn btn-primary">Save Bill</button>
        </form>
        <div class="card panel"><h2>Your bills</h2><p class="panel-note" id="estimateNote"></p><div id="billList"></div></div>`;

    const billError = document.querySelector("#billError");
    const billList = document.querySelector("#billList");
    document.querySelector("#periodStart").value = toDateValue(monthAgo);
    document.querySelector("#periodEnd").value = toDateValue(today);

    function renderBills() {
        const estimateKwh = calculateTotalKwh(data.appliances);
        document.querySelector("#estimateNote").textContent = `Your monthly appliance estimate is ${estimateKwh.toFixed(1)} kWh.`;
        if (!data.bills.length) { billList.innerHTML = '<p class="panel-note">No bills recorded yet.</p>'; return; }
        const sorted = [...data.bills].sort((a,b) => (b.periodEnd || "").localeCompare(a.periodEnd || ""));
        billList.innerHTML = `<div class="table-wrap"><table><thead><tr><th>Period</th><th class="num">Actual kWh</th><th class="num">Paid</th><th class="num">Top-up</th><th>vs estimate</th><th></th></tr></thead><tbody>
            ${sorted.map(bill => {
                let comparison = "–";
                if (bill.actualKwh > 0 && estimateKwh > 0) {
                    const diff = ((bill.actualKwh - estimateKwh) / estimateKwh) * 100;
                    comparison = `<span class="badge ${diff > 10 ? "over" : ""}">${diff > 0 ? "+" : ""}${Math.round(diff)}%</span>`;
                }
                return `<tr><td>${formatDate(bill.periodStart)} – ${formatDate(bill.periodEnd)}</td><td class="num">${bill.actualKwh > 0 ? Number(bill.actualKwh).toFixed(1) : "–"}</td><td class="num">${bill.actualCost > 0 ? "R" + Number(bill.actualCost).toFixed(2) : "–"}</td><td class="num">${bill.topUp > 0 ? "R" + Number(bill.topUp).toFixed(2) : "–"}</td><td>${comparison}</td><td><button type="button" class="icon-button" data-remove="${bill.id}">Delete</button></td></tr>`;
            }).join("")}
        </tbody></table></div>`;
    }

    document.querySelector("#billForm").addEventListener("submit", async event => {
        event.preventDefault(); billError.textContent = "";
        const periodStart = document.querySelector("#periodStart").value;
        const periodEnd = document.querySelector("#periodEnd").value;
        const kwhText = document.querySelector("#actualKwh").value;
        const costText = document.querySelector("#actualCost").value;
        const topUpText = document.querySelector("#topUp").value;
        if (periodEnd < periodStart) { billError.textContent = "The end date must be after the start date."; return; }
        if (![kwhText,costText,topUpText].some(v => v !== "" && Number(v) > 0)) { billError.textContent = "Enter the kWh used, the amount paid or a top-up."; return; }
        const button = event.submitter; if (button) button.disabled = true;
        try {
            const result = await apiRequest("/api/bills", "POST", {
                period_start: periodStart, period_end: periodEnd,
                actual_kwh: kwhText === "" ? null : Number(kwhText),
                actual_cost: costText === "" ? null : Number(costText),
                top_up: topUpText === "" ? null : Number(topUpText)
            });
            const bill = result.bill;
            data.bills.push({ id: bill.id, periodStart: bill.period_start, periodEnd: bill.period_end,
                actualKwh: Number(bill.actual_kwh) || 0, actualCost: Number(bill.actual_cost) || 0, topUp: Number(bill.top_up) || 0 });
            saveEyeWattData(data);
            document.querySelector("#actualKwh").value = "";
            document.querySelector("#actualCost").value = "";
            document.querySelector("#topUp").value = "";
            renderBills(); showToast("Bill saved to your account.");
        } catch (error) { billError.textContent = error.message; }
        finally { if (button) button.disabled = false; }
    });

    billList.addEventListener("click", async event => {
        const button = event.target.closest("[data-remove]"); if (!button) return;
        try {
            await apiRequest(`/api/bills/${button.dataset.remove}`, "DELETE");
            data.bills = data.bills.filter(bill => Number(bill.id) !== Number(button.dataset.remove));
            saveEyeWattData(data); renderBills(); showToast("Bill deleted.");
        } catch (error) { showToast(error.message); }
    });
    renderBills();
}
initialiseBillsPage();
