// Weekly usage records are stored in the authenticated user's SQLite records.
function escapeHtml(text) {
    const div = document.createElement("div");
    div.textContent = String(text ?? "");
    return div.innerHTML;
}
function toDateValue(date) {
    const year = date.getFullYear();
    const month = String(date.getMonth() + 1).padStart(2, "0");
    const day = String(date.getDate()).padStart(2, "0");
    return `${year}-${month}-${day}`;
}
function getMonday(dateText) {
    const date = new Date(dateText + "T00:00:00");
    const weekday = date.getDay() || 7;
    date.setDate(date.getDate() - weekday + 1);
    return toDateValue(date);
}
function formatDate(dateText) {
    return new Date(dateText + "T00:00:00").toLocaleDateString("en-ZA", {
        day: "2-digit", month: "short", year: "numeric"
    });
}

async function initialiseWeeklyPage() {
    const content = document.querySelector("#weeklyContent");
    if (!content) return;

    let data;
    try {
        data = await loadEyeWattDataFromDatabase();
    } catch (error) {
        content.innerHTML = `<div class="card panel"><p class="form-error">${escapeHtml(error.message)}</p></div>`;
        return;
    }

    if (!data.appliances.length) {
        content.innerHTML = `
            <div class="card panel empty-state">
                <h2>No appliances selected</h2>
                <p>Choose your appliances before logging a week.</p>
                <a href="appliances.html" class="btn btn-primary">Choose Appliances</a>
            </div>`;
        return;
    }

    const rows = data.appliances.map((a, index) => `
        <tr><td><strong>${escapeHtml(a.name)}</strong></td>
        <td><input type="number" min="0" max="24" step="0.25" data-index="${index}" data-field="hours" value="${a.hours}"></td>
        <td><input type="number" min="0" max="7" step="1" data-index="${index}" data-field="days" value="${a.days}"></td></tr>
    `).join("");

    content.innerHTML = `
        <form class="card panel" id="weekForm">
            <label for="weekStart">Week starting</label>
            <input type="date" id="weekStart" class="date-field" required>
            <div class="checkbox-card"><input type="checkbox" id="unusualWeek">
                <label for="unusualWeek">This was an unusual week<small>For example a holiday, visitors or being away. Unusual weeks are left out of predictions.</small></label>
            </div>
            <div class="table-wrap"><table><thead><tr><th>Appliance</th><th>Hours per day</th><th>Days used</th></tr></thead><tbody>${rows}</tbody></table></div>
            <p class="form-error" id="weekError" aria-live="polite"></p>
            <button type="submit" class="btn btn-primary">Save This Week</button>
        </form>
        <div class="card panel"><h2>Logged weeks</h2><div id="weekList"></div></div>`;

    const weekStart = document.querySelector("#weekStart");
    const weekError = document.querySelector("#weekError");
    const weekList = document.querySelector("#weekList");
    weekStart.value = getMonday(toDateValue(new Date()));

    function renderWeeks() {
        if (!data.weeks.length) {
            weekList.innerHTML = '<p class="panel-note">No weeks logged yet.</p>';
            return;
        }
        const sorted = [...data.weeks].sort((a, b) => b.weekStart.localeCompare(a.weekStart));
        weekList.innerHTML = `<div class="table-wrap"><table><thead><tr><th>Week starting</th><th class="num">Usage</th><th>Type</th><th></th></tr></thead><tbody>
            ${sorted.map(week => `<tr><td>${formatDate(week.weekStart)}</td><td class="num">${Number(week.kwh).toFixed(1)} kWh</td><td><span class="badge ${week.unusual ? "unusual" : ""}">${week.unusual ? "Unusual" : "Normal"}</span></td><td><button type="button" class="icon-button" data-remove="${week.id}">Delete</button></td></tr>`).join("")}
        </tbody></table></div>`;
    }

    document.querySelector("#weekForm").addEventListener("submit", async event => {
        event.preventDefault();
        weekError.textContent = "";
        const monday = getMonday(weekStart.value);
        if (data.weeks.some(week => week.weekStart === monday)) {
            weekError.textContent = "That week is already logged. Delete it first to log it again.";
            return;
        }
        let totalKwh = 0;
        let usageValid = true;
        data.appliances.forEach((appliance, index) => {
            const hours = Number(document.querySelector(`[data-index="${index}"][data-field="hours"]`).value);
            const days = Number(document.querySelector(`[data-index="${index}"][data-field="days"]`).value);
            if (hours < 0 || hours > 24 || days < 0 || days > 7) {
                weekError.textContent = "Usage hours must be 0–24 and days must be 0–7.";
                usageValid = false;
                return;
            }
            totalKwh += (appliance.watts / 1000) * hours * days;
        });
        if (!usageValid) return;
        const button = event.submitter;
        if (button) button.disabled = true;
        try {
            const result = await apiRequest("/api/weekly-logs", "POST", {
                week_start_date: monday,
                total_kwh: Number(totalKwh.toFixed(3)),
                is_unusual_week: document.querySelector("#unusualWeek").checked
            });
            const log = result.log;
            data.weeks.push({ id: log.id, weekStart: log.week_start_date, kwh: log.total_kwh, unusual: log.is_unusual_week });
            saveEyeWattData(data);
            document.querySelector("#unusualWeek").checked = false;
            renderWeeks();
            showToast("Weekly record saved to your account.");
        } catch (error) {
            weekError.textContent = error.message;
        } finally {
            if (button) button.disabled = false;
        }
    });

    weekList.addEventListener("click", async event => {
        const button = event.target.closest("[data-remove]");
        if (!button) return;
        try {
            await apiRequest(`/api/weekly-logs/${button.dataset.remove}`, "DELETE");
            data.weeks = data.weeks.filter(week => Number(week.id) !== Number(button.dataset.remove));
            saveEyeWattData(data);
            renderWeeks();
            showToast("Weekly record deleted.");
        } catch (error) { showToast(error.message); }
    });
    renderWeeks();
}
initialiseWeeklyPage();
