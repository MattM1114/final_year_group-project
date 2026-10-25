async function loadAdminDashboard() {
  const error = document.getElementById("adminError");
  try {
    const response = await fetch("/api/admin/dashboard", { credentials: "same-origin" });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Unable to load admin dashboard.");
    document.getElementById("totalUsers").textContent = data.total_users;
    const rows = document.getElementById("userRows");
    rows.replaceChildren();
    data.users.forEach(user => {
      const row = document.createElement("tr");
      const name = document.createElement("td"); name.textContent = user.username;
      const email = document.createElement("td"); email.textContent = user.email;
      row.append(name, email); rows.appendChild(row);
    });
  } catch (err) { error.textContent = err.message; }
}
loadAdminDashboard();

