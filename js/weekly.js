// Escape typed text so it cannot break the page
function escapeHtml(text) {
    const div = document.createElement("div");
    div.textContent = String(text);
    return div.innerHTML;
}

// Turn a Date into YYYY-MM-DD
function toDateValue(date) {
    const year = date.getFullYear();
    const month = String(date.getMonth() + 1).padStart(2, "0");
    const day = String(date.getDate()).padStart(2, "0");
    return year + "-" + month + "-" + day;
}

// Get the Monday of the week for a YYYY-MM-DD date
function getMonday(dateText) {
    const date = new Date(dateText + "T00:00:00");
    const weekday = date.getDay() || 7;
    date.setDate(date.getDate() - weekday + 1);
    return toDateValue(date);
}

// Show a date like 05 Oct 2026
function formatDate(dateText) {
    return new Date(dateText + "T00:00:00").toLocaleDateString("en-ZA", {
        day: "2-digit",
        month: "short",
        year: "numeric"
    });
}


function initialiseWeeklyPage() {
    const data = getEyeWattData();
    const content = document.querySelector("#weeklyContent");

    // No appliances yet
    if (data.appliances.length === 0) {
        content.innerHTML = `
            <div class="card panel empty-state">
                <h2>No appliances selected</h2>
                <p>Choose your appliances before logging a week.</p>
                <a href="appliances.html" class="btn btn-primary">Choose Appliances</a>
            </div>
        `;
        return;
    }

    // One row per appliance, starting with its usual usage
    const rows = data.appliances.map((a, index) => `
        <tr>
            <td><strong>${escapeHtml(a.name)}</strong></td>
            <td>
                <input type="number" min="0" max="24" step="0.25"
                       data-index="${index}" data-field="hours" value="${a.hours}">
            </td>
            <td>
                <input type="number" min="0" max="7" step="1"
                       data-index="${index}" data-field="days" value="${a.days}">
            </td>
        </tr>
    `).join("");

    content.innerHTML = `
        <form class="card panel" id="weekForm">

            <label for="weekStart">Week starting</label>
            <input type="date" id="weekStart" class="date-field" required>

            <div class="checkbox-card">
                <input type="checkbox" id="unusualWeek">
                <label for="unusualWeek">
                    This was an unusual week
                    <small>
                        For example a holiday, visitors or being away.
                        Unusual weeks are left out of predictions.
                    </small>
                </label>
            </div>

            <div class="table-wrap">
                <table>
                    <thead>
                        <tr>
                            <th>Appliance</th>
                            <th>Hours per day</th>
                            <th>Days used</th>
                        </tr>
                    </thead>
                    <tbody>${rows}</tbody>
                </table>
            </div>

            <p class="form-error" id="weekError"></p>

            <button type="submit" class="btn btn-primary">Save This Week</button>
        </form>

        <div class="card panel">
            <h2>Logged weeks</h2>
            <div id="weekList"></div>
        </div>
    `;

    const weekStart = document.querySelector("#weekStart");
    const weekError = document.querySelector("#weekError");
    const weekList = document.querySelector("#weekList");

    // Start on this week's Monday
    weekStart.value = getMonday(toDateValue(new Date()));

    // Show the weeks that were already saved
    function renderWeeks() {
        if (data.weeks.length === 0) {
            weekList.innerHTML = '<p class="panel-note">No weeks logged yet.</p>';
            return;
        }

        const sorted = [...data.weeks].sort(
            (a, b) => b.weekStart.localeCompare(a.weekStart)
        );

        weekList.innerHTML = `
            <div class="table-wrap">
                <table>
                    <thead>
                        <tr>
                            <th>Week starting</th>
                            <th class="num">Usage</th>
                            <th>Type</th>
                            <th></th>
                        </tr>
                    </thead>
                    <tbody>
                        ${sorted.map(week => `
                            <tr>
                                <td>${formatDate(week.weekStart)}</td>
                                <td class="num">${week.kwh.toFixed(1)} kWh</td>
                                <td>
                                    <span class="badge ${week.unusual ? "unusual" : ""}">
                                        ${week.unusual ? "Unusual" : "Normal"}
                                    </span>
                                </td>
                                <td>
                                    <button type="button" class="icon-button"
                                            data-remove="${week.id}">Delete</button>
                                </td>
                            </tr>
                        `).join("")}
                    </tbody>
                </table>
            </div>
        `;
    }

    // Save the week
    document.querySelector("#weekForm").addEventListener("submit", function (event) {
        event.preventDefault();
        weekError.textContent = "";

        const monday = getMonday(weekStart.value);

        // One log per week
        if (data.weeks.some(week => week.weekStart === monday)) {
            weekError.textContent =
                "That week is already logged. Delete it first to log it again.";
            return;
        }

        // Add up the electricity used this week
        let totalKwh = 0;

        data.appliances.forEach((a, index) => {
            const hours = Number(document.querySelector(
                '[data-index="' + index + '"][data-field="hours"]').value) || 0;
            const days = Number(document.querySelector(
                '[data-index="' + index + '"][data-field="days"]').value) || 0;

            totalKwh += (a.watts / 1000) * hours * days;
        });

        data.weeks.push({
            id: "week-" + Date.now(),
            weekStart: monday,
            unusual: document.querySelector("#unusualWeek").checked,
            kwh: totalKwh
        });

        saveEyeWattData(data);
        document.querySelector("#unusualWeek").checked = false;
        renderWeeks();
        showToast("Week saved: " + totalKwh.toFixed(1) + " kWh");
    });

    // Delete a week
    weekList.addEventListener("click", function (event) {
        const id = event.target.dataset.remove;
        if (!id) return;

        data.weeks = data.weeks.filter(week => week.id !== id);
        saveEyeWattData(data);
        renderWeeks();
    });

    renderWeeks();
}

initialiseWeeklyPage();