// Name used to save EyeWatt information in the browser
const EYEWATT_KEY = "eyewatt_frontend_data";


// Default EyeWatt information
const EYEWATT_DEFAULTS = {

    user: {
        name: "Guest",
        email: "",
        guest: true
    },

    household: {
        name: "My Household",
        occupants: 3,
        propertyType: "House",
        rooms: 4,
        electricityType: "Prepaid",
        municipality: "",
        budget: 1200
    },

    appliances: [],
    weeks: [],
    bills: []

};


// Get saved EyeWatt information from the browser
function getEyeWattData() {

    try {

        const savedInformation = localStorage.getItem(EYEWATT_KEY);

        const savedData = JSON.parse(
            savedInformation || "{}"
        );

        return {

            ...EYEWATT_DEFAULTS,
            ...savedData,

            user: {
                ...EYEWATT_DEFAULTS.user,
                ...(savedData.user || {})
            },

            household: {
                ...EYEWATT_DEFAULTS.household,
                ...(savedData.household || {})
            },

            appliances: savedData.appliances || [],
            weeks: savedData.weeks || [],
            bills: savedData.bills || []

        };

    } catch (error) {

        // Return fresh information if the saved data cannot be read
        return JSON.parse(
            JSON.stringify(EYEWATT_DEFAULTS)
        );

    }

}


// Save EyeWatt information in the browser
function saveEyeWattData(data) {

    const informationToSave = JSON.stringify(data);

    localStorage.setItem(
        EYEWATT_KEY,
        informationToSave
    );

}


// Show a short message on the screen
function showToast(message) {

    const toast = document.createElement("div");

    toast.className = "toast";
    toast.textContent = message;

    document.body.appendChild(toast);

    // Remove the message after 3.2 seconds
    setTimeout(function () {

        toast.remove();

    }, 3200);

}


// Calculate the monthly usage of one appliance
function calculateMonthlyKwh(appliance) {

    const watts = Number(appliance.watts);
    const hoursPerDay = Number(appliance.hours);
    const daysPerWeek = Number(appliance.days);

    const kilowatts = watts / 1000;

    const weeklyUsage =
        kilowatts *
        hoursPerDay *
        daysPerWeek;

    // There are approximately 4.345 weeks in a month
    const monthlyUsage = weeklyUsage * 4.345;

    return monthlyUsage;

}


// Calculate the total monthly usage of all selected appliances
function calculateTotalKwh(appliances) {

    let totalUsage = 0;

    appliances.forEach(function (appliance) {

        totalUsage =
            totalUsage +
            calculateMonthlyKwh(appliance);

    });

    return totalUsage;

}


// Create the navigation bar
function createMainHeader() {

    const header = document.querySelector("#mainHeader");

    // Stop if the page does not have a main header
    if (!header) {
        return;
    }

    const data = getEyeWattData();
    const currentPage = document.body.dataset.page;


    // Navigation links
    const links = [
        {
            page: "dashboard",
            url: "dashboard.html",
            label: "Dashboard"
        },
        {
            page: "household",
            url: "household.html",
            label: "Home Setup"
        },
        {
            page: "appliances",
            url: "appliances.html",
            label: "Appliances"
        },
        {
            page: "estimate",
            url: "estimate.html",
            label: "Estimate"
        },
        {
            page: "weekly",
            url: "weekly.html",
            label: "Weekly Usage"
        },
        {
            page: "bills",
            url: "bills.html",
            label: "Bills"
        },
        {
            page: "history",
            url: "history.html",
            label: "History"
        },
        {
            page: "ml",
            url: "ml.html",
            label: "Reports"
        }
    ];


    // Create the navigation links
    const navigationLinks = links.map(function (link) {

        let activeClass = "";

        if (currentPage === link.page) {
            activeClass = "active";
        }

        return `
            <a
                href="${link.url}"
                class="${activeClass}">
                ${link.label}
            </a>
        `;

    }).join("");


    // Get the first letter of the user's name
    const userName = data.user.name || "Guest";

    const firstLetter = userName
        .charAt(0)
        .toUpperCase();


    // Display Guest or the registered user's name
    let displayedName;

    if (data.user.guest) {
        displayedName = "Guest";
    } else {
        displayedName = userName;
    }


    // Add the navigation bar to the page
    header.className = "main-header";

    header.innerHTML = `
        <a href="dashboard.html" class="logo logo-light">
            <span>⚡</span>
            EyeWatt
        </a>

        <nav class="main-nav" id="mainNav">
            ${navigationLinks}
        </nav>

        <div class="user-chip">

            <span class="avatar">
                ${firstLetter}
            </span>

            ${displayedName}

        </div>

        <button type="button" class="logout-button" id="logoutButton">Log out</button>

        <button
            type="button"
            class="menu-button"
            id="menuButton"
            aria-label="Open navigation menu">
            ☰
        </button>
    `;


    // Show the Admin Dashboard only when Flask confirms this session is an admin.
    const nav = document.querySelector("#mainNav");
    if (nav && !data.user.guest) {
        fetch("/api/admin/dashboard", { credentials: "same-origin" })
            .then(function (response) {
                if (response.ok && !nav.querySelector('a[href="admin.html"]')) {
                    const link = document.createElement("a");
                    link.href = "admin.html";
                    link.textContent = "Admin Dashboard";
                    if (currentPage === "admin") link.className = "active";
                    nav.appendChild(link);
                }
            })
            .catch(function () { /* Keep admin link hidden if the check fails. */ });
    }

    // Log out through Flask so the server session is cleared too.
    const logoutButton = document.querySelector("#logoutButton");
    logoutButton.addEventListener("click", async function () {
        try {
            await fetch("/api/auth/logout", {
                method: "POST",
                credentials: "same-origin"
            });
        } catch (error) {
            console.error("Logout request failed:", error);
        }
        // Keep saved household information when logging out.
        window.location.href = "login.html";
    });

    // Open or close the navigation menu on smaller screens
    const menuButton = document.querySelector("#menuButton");
    const mainNavigation = document.querySelector("#mainNav");

    menuButton.addEventListener("click", function () {

        mainNavigation.classList.toggle("open");

    });

}


// Create the navigation bar when the page loads
createMainHeader();