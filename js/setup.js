// List of appliances and their estimated electricity usage
const applianceCatalog = [
    {
        id: "fridge",
        name: "Fridge",
        icon: "❄",
        category: "Kitchen",
        watts: 150,
        hours: 24,
        days: 7
    },
    {
        id: "microwave",
        name: "Microwave",
        icon: "▣",
        category: "Kitchen",
        watts: 1200,
        hours: 0.3,
        days: 7
    },
    {
        id: "kettle",
        name: "Kettle",
        icon: "♨",
        category: "Kitchen",
        watts: 2000,
        hours: 0.25,
        days: 7
    },
    {
        id: "stove",
        name: "Electric Stove",
        icon: "◫",
        category: "Kitchen",
        watts: 2000,
        hours: 1.5,
        days: 6
    },
    {
        id: "tv",
        name: "Television",
        icon: "▰",
        category: "Entertainment",
        watts: 100,
        hours: 5,
        days: 7
    },
    {
        id: "router",
        name: "Wi-Fi Router",
        icon: "⌁",
        category: "Entertainment",
        watts: 12,
        hours: 24,
        days: 7
    },
    {
        id: "laptop",
        name: "Laptop",
        icon: "▱",
        category: "Entertainment",
        watts: 65,
        hours: 5,
        days: 6
    },
    {
        id: "heater",
        name: "Room Heater",
        icon: "☀",
        category: "Heating & Cooling",
        watts: 2000,
        hours: 3,
        days: 4
    },
    {
        id: "fan",
        name: "Fan",
        icon: "✣",
        category: "Heating & Cooling",
        watts: 60,
        hours: 6,
        days: 5
    },
    {
        id: "washer",
        name: "Washing Machine",
        icon: "◉",
        category: "Laundry",
        watts: 500,
        hours: 1,
        days: 3
    },
    {
        id: "iron",
        name: "Iron",
        icon: "△",
        category: "Laundry",
        watts: 1200,
        hours: 0.6,
        days: 3
    },
    {
        id: "lights",
        name: "LED Lights",
        icon: "✦",
        category: "Lighting",
        watts: 10,
        hours: 6,
        days: 7
    }
];


// Set up the welcome, registration and login pages
function initialiseEntryPages() {

    const guestButton = document.querySelector("#guestButton");
    const registerForm = document.querySelector("#registerForm");
    const loginForm = document.querySelector("#loginForm");
    const forgotButton = document.querySelector("#forgotButton");

    // Show API errors in the existing form. The login page did not originally
    // contain an error element, so create one when it is needed.
    function showFormError(form, preferredId, message) {
        let error = preferredId ? document.querySelector("#" + preferredId) : null;
        if (!error) {
            error = form.querySelector(".form-error");
        }
        if (!error) {
            error = document.createElement("p");
            error.className = "form-error";
            error.setAttribute("aria-live", "polite");
            form.appendChild(error);
        }
        error.textContent = message || "Something went wrong. Please try again.";
    }

    // The guest calculator uses browser storage only. Account-only pages are
    // protected by Flask, so guests should use the guest estimate workflow.
    if (guestButton) {
        guestButton.addEventListener("click", function () {
            const data = getEyeWattData();
            data.user = { name: "Guest", email: "", guest: true };
            saveEyeWattData(data);
            window.location.href = "estimate.html";
        });
    }

    // Register through Flask so a real account and a Flask session are created.
    if (registerForm) {
        registerForm.addEventListener("submit", async function (event) {
            event.preventDefault();

            const fullName = document.querySelector("#fullName");
            const emailInput = document.querySelector("#registerEmail");
            const passwordInput = document.querySelector("#registerPassword");
            const confirmPassword = document.querySelector("#confirmPassword");
            const submitButton = registerForm.querySelector('button[type="submit"]');
            const error = document.querySelector("#registerError");
            if (error) error.textContent = "";

            if (passwordInput.value !== confirmPassword.value) {
                showFormError(registerForm, "registerError", "The passwords do not match.");
                return;
            }

            const email = emailInput.value.trim().toLowerCase();
            if (passwordInput.value.length < 6) {
                showFormError(registerForm, "registerError", "Password must be at least 6 characters.");
                return;
            }

            if (submitButton) submitButton.disabled = true;

            try {
                const response = await fetch("/api/auth/register", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    credentials: "same-origin",
                    body: JSON.stringify({
                        full_name: fullName.value.trim(),
                        email: email,
                        password: passwordInput.value
                    })
                });

                const result = await response.json();
                if (!response.ok) {
                    showFormError(registerForm, "registerError", result.error || "Registration failed.");
                    return;
                }

                // Keep the current frontend's display profile in localStorage,
                // but Flask's session cookie is what protects account pages.
                const data = getEyeWattData();
                data.user = {
                    name: fullName.value.trim() || result.user.username,
                    email: email,
                    guest: false,
                    username: result.user.username
                };
                saveEyeWattData(data);
                window.location.href = "household.html";
            } catch (error) {
                showFormError(registerForm, "registerError", "Could not contact EyeWatt. Make sure Flask is running and open this page through http://127.0.0.1:5000.");
                console.error("Registration request failed:", error);
            } finally {
                if (submitButton) submitButton.disabled = false;
            }
        });
    }

    // Login through the backend. This creates the session cookie that Flask
    // checks before serving household.html and appliances.html.
    if (loginForm) {
        loginForm.addEventListener("submit", async function (event) {
            event.preventDefault();

            const emailInput = document.querySelector("#loginEmail");
            const passwordInput = document.querySelector("#loginPassword");
            const submitButton = loginForm.querySelector('button[type="submit"]');
            const email = emailInput.value.trim().toLowerCase();

            if (submitButton) submitButton.disabled = true;

            try {
                const response = await fetch("/api/auth/login", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    credentials: "same-origin",
                    body: JSON.stringify({
                        email: email,
                        password: passwordInput.value
                    })
                });

                const result = await response.json();
                if (!response.ok) {
                    showFormError(loginForm, "loginError", result.error || "Login failed.");
                    return;
                }

                const data = getEyeWattData();
                data.user = {
                    name: result.user.username,
                    email: result.user.email,
                    username: result.user.username,
                    guest: false
                };
                saveEyeWattData(data);
                window.location.href = "dashboard.html";
            } catch (error) {
                showFormError(loginForm, "loginError", "Could not contact EyeWatt. Make sure Flask is running and open this page through http://127.0.0.1:5000.");
                console.error("Login request failed:", error);
            } finally {
                if (submitButton) submitButton.disabled = false;
            }
        });
    }

    // Password reset has not yet been connected to an email service.
    if (forgotButton) {
        forgotButton.addEventListener("click", function () {
            showToast("Password reset will be connected to the backend later.");
        });
    }
}


// Set up the household page
async function initialiseHouseholdPage() {
    const form = document.querySelector("#householdForm");
    if (!form) return;

    const householdName = document.querySelector("#householdName");
    const occupants = document.querySelector("#occupants");
    const propertyType = document.querySelector("#propertyType");
    const rooms = document.querySelector("#rooms");
    const electricityType = document.querySelector("#electricityType");
    const municipality = document.querySelector("#municipality");
    const budget = document.querySelector("#budget");

    try {
        const result = await apiRequest("/api/household");
        const h = result.household || {};
        householdName.value = h.name || "Main Residence";
        occupants.value = h.occupants ?? 3;
        propertyType.value = h.property_type || "House";
        rooms.value = h.rooms ?? 4;
        electricityType.value = h.electricity_type || "Prepaid";
        municipality.value = h.municipality || "";
        budget.value = h.budget ?? 1200;
    } catch (error) {
        showToast("Could not load household information: " + error.message);
        return;
    }

    form.addEventListener("submit", async function (event) {
        event.preventDefault();
        const submit = form.querySelector('button[type="submit"]');
        if (submit) submit.disabled = true;
        try {
            const result = await apiRequest("/api/household", "POST", {
                name: householdName.value.trim(),
                occupants: Number(occupants.value),
                property_type: propertyType.value,
                rooms: Number(rooms.value),
                electricity_type: electricityType.value,
                municipality: municipality.value,
                budget: Number(budget.value)
            });
            const data = getEyeWattData();
            data.household = { ...data.household, ...result.household,
                propertyType: result.household.property_type,
                electricityType: result.household.electricity_type };
            saveEyeWattData(data);
            showToast(result.message || "Household saved.");
            window.location.href = "appliances.html";
        } catch (error) {
            showToast(error.message);
        } finally {
            if (submit) submit.disabled = false;
        }
    });
}

// Set up the appliance page
async function initialiseAppliancePage() {

    const grid = document.querySelector("#applianceGrid");

    // Stop if this is not the appliance page
    if (!grid) {
        return;
    }

    const categoryTabs = document.querySelector("#categoryTabs");
    const selectedCount = document.querySelector("#selectedCount");
    const estimatedUse = document.querySelector("#estimatedUse");

    const customButton = document.querySelector("#customButton");
    const customDialog = document.querySelector("#customDialog");
    const customForm = document.querySelector("#customForm");

    const customName = document.querySelector("#customName");
    const customCategory = document.querySelector("#customCategory");
    const customWatts = document.querySelector("#customWatts");

    const data = getEyeWattData();
    try {
        const result = await apiRequest("/api/appliances");
        data.appliances = (result.appliances || []).map(a => {
            let catalog = applianceCatalog.find(item => item.name.toLowerCase() === a.name.toLowerCase());
            if (!catalog) {
                catalog = { id: "custom-" + a.id, name: a.name, icon: "⚡", category: a.category || "Other",
                    watts: Number(a.wattage), hours: Number(a.hours_per_day), days: Number(a.days_per_week) };
                applianceCatalog.push(catalog);
            }
            return {
                ...catalog, id: catalog.id, dbId: a.id, name: a.name,
                category: a.category || catalog.category || "Other",
                watts: Number(a.wattage), hours: Number(a.hours_per_day), days: Number(a.days_per_week)
            };
        });
    } catch (error) {
        showToast("Could not load appliances: " + error.message);
        return;
    }

    let activeCategory = "All";

    const categories = [
        "All",
        ...new Set(
            applianceCatalog.map(function (appliance) {
                return appliance.category;
            })
        )
    ];


    // Find an appliance that has already been selected
    function findSelectedAppliance(id) {

        return data.appliances.find(function (appliance) {
            return appliance.id === id;
        });

    }


    // Display the category buttons
    function renderTabs() {

        categoryTabs.innerHTML = "";

        categories.forEach(function (category) {

            const button = document.createElement("button");

            button.type = "button";
            button.textContent = category;
            button.dataset.category = category;

            if (category === activeCategory) {
                button.classList.add("active");
            }

            button.addEventListener("click", function () {

                activeCategory = category;

                renderTabs();
                renderCards();

            });

            categoryTabs.appendChild(button);

        });

    }


    // Display the appliance cards
    function renderCards() {

        let visibleAppliances;

        if (activeCategory === "All") {
            visibleAppliances = applianceCatalog;
        } else {
            visibleAppliances = applianceCatalog.filter(
                function (appliance) {
                    return appliance.category === activeCategory;
                }
            );
        }

        grid.innerHTML = "";

        visibleAppliances.forEach(function (appliance) {

            const savedAppliance = findSelectedAppliance(appliance.id);
            const applianceData = savedAppliance || appliance;

            const card = document.createElement("article");

            card.className = "card appliance-card";
            card.dataset.id = appliance.id;

            if (savedAppliance) {
                card.classList.add("selected");
            }

            card.innerHTML = `
                <div class="appliance-top">
                    <span class="appliance-icon">
                        ${appliance.icon}
                    </span>

                    <button
                        type="button"
                        class="select-switch"
                        aria-label="Select ${appliance.name}">
                    </button>
                </div>

                <h3>${appliance.name}</h3>
                <p>${appliance.category}</p>
            `;


            // Only show the usage fields when the appliance is selected
            if (savedAppliance) {

                const fields = document.createElement("div");

                fields.className = "appliance-fields";

                fields.innerHTML = `
                    <label>
                        Estimated Watts

                        <input
                            type="number"
                            data-field="watts"
                            min="1"
                            value="${applianceData.watts}">
                    </label>

                    <label>
                        Approximate Hours Per Day

                        <select data-field="hours">
                            ${createHourOptions(applianceData.hours)}
                        </select>
                    </label>

                    <label>
                        Approximate Days Per Week

                        <select data-field="days">
                            ${createDayOptions(applianceData.days)}
                        </select>
                    </label>

                    <label>
                        Estimated Monthly Usage

                        <input
                            type="text"
                            disabled
                            value="${calculateMonthlyKwh(applianceData).toFixed(1)} kWh">
                    </label>
                `;

                card.appendChild(fields);

            }

            grid.appendChild(card);

        });


        // Select or remove an appliance
        const selectButtons = grid.querySelectorAll(".select-switch");

        selectButtons.forEach(function (button) {

            button.addEventListener("click", async function () {

                const card = button.closest(".appliance-card");
                const applianceId = card.dataset.id;

                const selectedIndex = data.appliances.findIndex(
                    function (appliance) {
                        return appliance.id === applianceId;
                    }
                );

                try {
                    if (selectedIndex >= 0) {
                        const selected = data.appliances[selectedIndex];
                        await apiRequest(`/api/appliances/${selected.dbId}`, "DELETE");
                        data.appliances.splice(selectedIndex, 1);
                    } else {
                        const appliance = applianceCatalog.find(item => item.id === applianceId);
                        const saved = await apiRequest("/api/appliances", "POST", {
                            name: appliance.name, category: appliance.category,
                            wattage: appliance.watts, hours: appliance.hours, days: appliance.days
                        });
                        data.appliances.push({ ...appliance, dbId: saved.appliance.id });
                    }
                    saveEyeWattData(data);
                    renderCards();
                    updateSummary();
                } catch (error) {
                    showToast(error.message);
                }

            });

        });


        // Update appliance details
        const controls = grid.querySelectorAll("[data-field]");

        controls.forEach(function (control) {

            control.addEventListener("change", async function () {

                const card = control.closest(".appliance-card");

                const appliance = findSelectedAppliance(
                    card.dataset.id
                );

                const previousValue = appliance[control.dataset.field];
                appliance[control.dataset.field] = Number(control.value);
                try {
                    await apiRequest(`/api/appliances/${appliance.dbId}`, "PUT", {
                        name: appliance.name, category: appliance.category,
                        wattage: appliance.watts, hours: appliance.hours, days: appliance.days
                    });
                    saveEyeWattData(data);
                    renderCards();
                    updateSummary();
                } catch (error) {
                    appliance[control.dataset.field] = previousValue;
                    showToast(error.message);
                    renderCards();
                }

            });

        });

    }


    // Create the hours-per-day options
    function createHourOptions(selectedHours) {

        const hourOptions = [
            {label: "Less than 1 hour", value: 0.5},
            {label: "1–2 hours", value: 1.5},
            {label: "2–3 hours", value: 2.5},
            {label: "3–4 hours", value: 3.5},
            {label: "4–6 hours", value: 5},
            {label: "6–8 hours", value: 7},
            {label: "8–12 hours", value: 10},
            {label: "12–18 hours", value: 15},
            {label: "18–24 hours", value: 21},
            {label: "All day", value: 24}
        ];

        return hourOptions.map(function (option) {

            const selected =
                Number(option.value) === Number(selectedHours)
                    ? "selected"
                    : "";

            return `
                <option value="${option.value}" ${selected}>
                    ${option.label}
                </option>
            `;

        }).join("");

    }


    // Create the days-per-week options
    function createDayOptions(selectedDays) {

        const dayOptions = [
            {label: "1 day", value: 1},
            {label: "2 days", value: 2},
            {label: "3 days", value: 3},
            {label: "4 days", value: 4},
            {label: "5 days", value: 5},
            {label: "6 days", value: 6},
            {label: "Every day", value: 7}
        ];

        return dayOptions.map(function (option) {

            const selected =
                Number(option.value) === Number(selectedDays)
                    ? "selected"
                    : "";

            return `
                <option value="${option.value}" ${selected}>
                    ${option.label}
                </option>
            `;

        }).join("");

    }


    // Update the summary at the bottom of the page
    function updateSummary() {

        const numberSelected = data.appliances.length;

        selectedCount.textContent =
            numberSelected +
            " appliance" +
            (numberSelected === 1 ? "" : "s") +
            " selected";

        estimatedUse.textContent =
            "Estimated usage: " +
            calculateTotalKwh(data.appliances).toFixed(1) +
            " kWh per month";

    }


    // Open the custom appliance pop-up
    customButton.addEventListener("click", function () {

        customDialog.showModal();

    });


    // Add a custom appliance
    customForm.addEventListener("submit", async function (event) {

        if (
            event.submitter &&
            event.submitter.value === "cancel"
        ) {
            return;
        }

        event.preventDefault();

        const newAppliance = {
            id: "custom-" + Date.now(),
            name: customName.value.trim(),
            icon: "⚡",
            category: customCategory.value,
            watts: Number(customWatts.value),
            hours: 1.5,
            days: 7
        };

        try {
            const saved = await apiRequest("/api/appliances", "POST", {
                name: newAppliance.name, category: newAppliance.category,
                wattage: newAppliance.watts, hours: newAppliance.hours, days: newAppliance.days
            });
            newAppliance.dbId = saved.appliance.id;
            newAppliance.id = "custom-" + saved.appliance.id;
            applianceCatalog.push(newAppliance);
            data.appliances.push({ ...newAppliance });
            saveEyeWattData(data);
        } catch (error) {
            showToast(error.message);
            return;
        }

        customDialog.close();
        customForm.reset();

        activeCategory = "All";

        renderTabs();
        renderCards();
        updateSummary();

        showToast("Custom appliance added.");

    });


    renderTabs();
    renderCards();
    updateSummary();

}


// Start the code for the current page
initialiseEntryPages();
initialiseHouseholdPage();
initialiseAppliancePage();