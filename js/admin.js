(function () {
    'use strict';

    var allUsers = [];

    function escapeHtml(value) {
        return String(value == null ? '' : value)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#39;');
    }

    function formatDate(value) {
        if (!value) return '—';

        var date = new Date(value);

        if (isNaN(date.getTime())) return '—';

        return date.toLocaleDateString();
    }

    function renderCounts(counts) {
        document.getElementById('totalUsers').textContent =
            counts.total_users || 0;

        document.getElementById('totalHouseholds').textContent =
            counts.total_households || 0;

        document.getElementById('totalAppliances').textContent =
            counts.total_appliances || 0;

        document.getElementById('totalBills').textContent =
            counts.total_bills || 0;
    }

    function renderMunicipalities(municipalities) {
        var rows = document.getElementById('municipalityRows');

        if (!municipalities || municipalities.length === 0) {
            rows.innerHTML =
                '<tr><td colspan="2">No household municipality data available.</td></tr>';
            return;
        }

        rows.innerHTML = municipalities.map(function (item) {
            return '<tr>' +
                '<td>' + escapeHtml(item.municipality) + '</td>' +
                '<td>' + item.households + '</td>' +
                '</tr>';
        }).join('');
    }

    function renderUsers(users) {
        var rows = document.getElementById('userRows');

        if (!users || users.length === 0) {
            rows.innerHTML =
                '<tr><td colspan="4">No registered users found.</td></tr>';
            return;
        }

        rows.innerHTML = users.map(function (user) {
            return '<tr>' +
                '<td>' + escapeHtml(user.username) + '</td>' +
                '<td>' + escapeHtml(user.email) + '</td>' +
                '<td>' + escapeHtml(user.municipality) + '</td>' +
                '<td>' + escapeHtml(formatDate(user.created_at)) + '</td>' +
                '</tr>';
        }).join('');
    }

    function searchUsers() {
        var search = document.getElementById('userSearch')
            .value.toLowerCase().trim();

        var filteredUsers = allUsers.filter(function (user) {
            return (
                String(user.username || '').toLowerCase().includes(search) ||
                String(user.email || '').toLowerCase().includes(search) ||
                String(user.municipality || '').toLowerCase().includes(search)
            );
        });

        renderUsers(filteredUsers);
    }

    async function loadAdminDashboard() {
        var adminError = document.getElementById('adminError');

        try {
            var response = await fetch('/api/admin/dashboard', {
                credentials: 'include',
                headers: {
                    'Accept': 'application/json'
                }
            });

            if (response.status === 401) {
                window.location.href = 'login.html';
                return;
            }

            var data = await response.json();

            if (!response.ok) {
                throw new Error(
                    data.error || 'Could not load the admin dashboard.'
                );
            }

            renderCounts(data.counts || {});
            renderMunicipalities(data.municipalities || []);

            allUsers = data.users || [];
            renderUsers(allUsers);

        } catch (error) {
            adminError.textContent =
                error.message || 'Something went wrong loading the dashboard.';
        }
    }

    document.addEventListener('DOMContentLoaded', function () {
        document.getElementById('userSearch')
            .addEventListener('input', searchUsers);

        loadAdminDashboard();
    });

})();