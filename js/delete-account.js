
document.addEventListener("DOMContentLoaded", function () {
    const deleteButton = document.getElementById("deleteAccountBtn");
    const passwordInput = document.getElementById("deletePassword");
    const message = document.getElementById("deleteAccountMessage");

    if (!deleteButton) return;

    deleteButton.addEventListener("click", async function () {
        const password = passwordInput.value.trim();

        if (!password) {
            message.textContent = "Please enter your password.";
            return;
        }

        const confirmed = confirm(
            "Are you sure you want to permanently delete your account and all your EyeWatt data? This cannot be undone."
        );

        if (!confirmed) return;

        deleteButton.disabled = true;
        message.textContent = "Deleting your account...";

        try {
            const response = await fetch("/api/auth/delete-account", {
                method: "DELETE",
                headers: {
                    "Content-Type": "application/json"
                },
                body: JSON.stringify({ password: password })
            });

            const result = await response.json();

            if (!response.ok) {
                message.textContent = result.error || "Account deletion failed.";
                deleteButton.disabled = false;
                return;
            }

            alert("Your account and all associated data have been deleted.");

           window.location.href = "/login.html";

        } catch (error) {
            message.textContent = "Could not connect to the server. Please try again.";
            deleteButton.disabled = false;
        }
    });
});
