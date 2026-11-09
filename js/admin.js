
/* js/admin.js — Admin dashboard loader. */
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

    function formatNumber(value, decimals) {
        if (value == null || value === '') return '—';

        var n = Number(value);

        if (!isFinite(n)) return '—';

        return n.toFixed(decimals);
    }

    function formatDate(iso) {
        if (!iso) return '—';

        try {
            return new Date(iso).toLocaleDateString();
        } catch (e) {
            return iso;
        }
    }

    function renderOverview(data) {
        document.getElementById('totalUsers').textContent = data.total_users || 0;
        document.getElementById('totalHouseholds').textContent = data.total_households || 0;
        document.getElementById('totalAppliances').textContent = data.total_appliances || 0;
        document.getElementById('totalBills').textContent = data.total_bills || 0;
        document.getElementById('totalWeeklyLogs').textContent = data.total_weekly_logs || 0;
        document.getElementById('totalPredictions').textContent = data.total_predictions || 0;
    }

    function renderMunicipalities(municipalities) {
        var rows = document.getElementById('municipalityRows');

        if (!municipalities || municipalities.length === 0) {
            rows.innerHTML = '<tr><td colspan="6">No municipality data available.</td></tr>';
            return;
        }

        rows.innerHTML = municipalities.map(function (m) {
            return '<tr>' +
                '<td>' + escapeHtml(m.name) + '</td>' +
                '<td>' + (m.household_count || 0) + '</td>' +
                '<td>R' + formatNumber(m.average_budget, 2) + '</td>' +
                '<td>R' + formatNumber(m.average_tariff_rate, 4) + '</td>' +
                '<td>' + formatNumber(m.actual_kwh, 2) + '</td>' +
                '<td>R' + formatNumber(m.actual_cost, 2) + '</td>' +
                '</tr>';
        }).join('');
    }

    function renderApplianceStatistics(categories) {
        var container = document.getElementById('applianceStatistics');

        if (!categories || categories.length === 0) {
            container.innerHTML = '<p><em>No appliance information available.</em></p>';
            return;
        }

        container.innerHTML =
            '<div style="overflow-x:auto">' +
                '<table style="width:100%; text-align:left; border-collapse:collapse">' +
                    '<thead><tr><th>Category</th><th>Registered Appliances</th></tr></thead>' +
                    '<tbody>' +
                        categories.map(function (item) {
                            return '<tr>' +
                                '<td>' + escapeHtml(item.category) + '</td>' +
                                '<td>' + item.count + '</td>' +
                            '</tr>';
                        }).join('') +
                    '</tbody>' +
                '</table>' +
            '</div>';
    }

function renderUserRows(users) {
    var rows = document.getElementById('userRows');

    if (!users || users.length === 0) {
        rows.innerHTML = '<tr><td colspan="11">No registered users found.</td></tr>';
        return;
    }

    rows.innerHTML = users.map(function (u) {
        var h = u.household || {};
        var isMe = !!u.is_current_user;
        var rowStyle = isMe ? ' style="background:#fff8e1; font-weight:600"' : '';
        var name = escapeHtml(u.username) +
            (isMe ? ' <span style="color:#b26a00">(You)</span>' : '');

        return '<tr' + rowStyle + '>' +
            '<td>' + name + '</td>' +
            '<td>' + escapeHtml(u.email) + '</td>' +
            '<td>' + escapeHtml(h.name || '—') + '</td>' +
            '<td>' + escapeHtml(h.municipality || '—') + '</td>' +
            '<td>' + formatNumber(h.tariff_rate, 4) + '</td>' +
            '<td>' + formatNumber(h.budget, 2) + '</td>' +
            '<td>' + (u.appliance_count || 0) + '</td>' +
            '<td>' + (u.bill_count || 0) + '</td>' +
            '<td>' + (u.weekly_log_count || 0) + '</td>' +
            '<td>' + escapeHtml(formatDate(u.created_at)) + '</td>' +
            '<td>' +
                (isMe
                    ? '<span>Current admin</span>'
                    : '<button type="button" class="btn btn-secondary small delete-user-btn" data-user-id="' + Number(u.id) + '">Delete</button>'
                ) +
            '</td>' +
        '</tr>';
    }).join('');
}

async function deleteUser(userId, button) {
    var confirmed = window.confirm(
        'Are you sure you want to delete this user account?\n\n' +
        'Their household, appliances, bills, weekly logs and predictions will also be deleted.\n\n' +
        'This action cannot be undone.'
    );

    if (!confirmed) return;

    var adminError = document.getElementById('adminError');

    button.disabled = true;
    button.textContent = 'Deleting...';

    try {
        var response = await fetch('/api/admin/users/' + userId, {
            method: 'DELETE',
            credentials: 'include',
            headers: {
                'Accept': 'application/json'
            }
        });

        var data = await response.json().catch(function () {
            return {};
        });

        if (!response.ok) {
            throw new Error(data.error || 'Could not delete the account.');
        }

        alert(data.message || 'User account deleted successfully.');

        window.location.reload();

    } catch (err) {
        adminError.textContent = err.message || String(err);
        button.disabled = false;
        button.textContent = 'Delete';
    }
}


    function appliancesTable(appliances) {
        if (!appliances || appliances.length === 0) {
            return '<p><em>No appliances saved.</em></p>';
        }

        return '<h3>Appliances (' + appliances.length + ')</h3>' +
            '<div style="overflow-x:auto"><table style="width:100%; text-align:left; border-collapse:collapse">' +
                '<thead><tr><th>Name</th><th>Watts</th><th>Hours/day</th><th>Days/week</th></tr></thead>' +
                '<tbody>' +
                    appliances.map(function (a) {
                        return '<tr>' +
                            '<td>' + escapeHtml(a.name) + '</td>' +
                            '<td>' + formatNumber(a.wattage, 0) + '</td>' +
                            '<td>' + formatNumber(a.hours_per_day, 1) + '</td>' +
                            '<td>' + formatNumber(a.days_per_week, 1) + '</td>' +
                        '</tr>';
                    }).join('') +
                '</tbody>' +
            '</table></div>';
    }

    function billsTable(bills) {
        if (!bills || bills.length === 0) {
            return '<p><em>No bills saved.</em></p>';
        }

        return '<h3>Bills (' + bills.length + ')</h3>' +
            '<div style="overflow-x:auto"><table style="width:100%; text-align:left; border-collapse:collapse">' +
                '<thead><tr><th>Period start</th><th>Period end</th><th>Actual kWh</th><th>Actual cost</th><th>Top-up</th><th>Notes</th></tr></thead>' +
                '<tbody>' +
                    bills.map(function (b) {
                        return '<tr>' +
                            '<td>' + escapeHtml(b.period_start || '—') + '</td>' +
                            '<td>' + escapeHtml(b.period_end || '—') + '</td>' +
                            '<td>' + formatNumber(b.actual_kwh, 3) + '</td>' +
                            '<td>' + formatNumber(b.actual_cost, 2) + '</td>' +
                            '<td>' + formatNumber(b.top_up, 2) + '</td>' +
                            '<td>' + escapeHtml(b.notes || '') + '</td>' +
                        '</tr>';
                    }).join('') +
                '</tbody>' +
            '</table></div>';
    }

    function weeklyLogsTable(logs) {
        if (!logs || logs.length === 0) {
            return '<p><em>No weekly logs saved.</em></p>';
        }

        return '<h3>Weekly logs (' + logs.length + ')</h3>' +
            '<div style="overflow-x:auto"><table style="width:100%; text-align:left; border-collapse:collapse">' +
                '<thead><tr><th>Week #</th><th>Year</th><th>Total kWh</th><th>Unusual?</th><th>Notes</th></tr></thead>' +
                '<tbody>' +
                    logs.map(function (l) {
                        return '<tr>' +
                            '<td>' + escapeHtml(l.week_number) + '</td>' +
                            '<td>' + escapeHtml(l.week_year) + '</td>' +
                            '<td>' + formatNumber(l.total_kwh, 3) + '</td>' +
                            '<td>' + (l.is_unusual_week ? 'Yes' : 'No') + '</td>' +
                            '<td>' + escapeHtml(l.notes || '') + '</td>' +
                        '</tr>';
                    }).join('') +
                '</tbody>' +
            '</table></div>';
    }

    function predictionsTable(preds) {
        if (!preds || preds.length === 0) {
            return '<p><em>No predictions saved.</em></p>';
        }

        return '<h3>Saved predictions (' + preds.length + ')</h3>' +
            '<div style="overflow-x:auto"><table style="width:100%; text-align:left; border-collapse:collapse">' +
                '<thead><tr><th>Type</th><th>Value</th><th>Unit</th><th>Created</th></tr></thead>' +
                '<tbody>' +
                    preds.map(function (p) {
                        return '<tr>' +
                            '<td>' + escapeHtml(p.prediction_type) + '</td>' +
                            '<td>' + formatNumber(p.predicted_value, 2) + '</td>' +
                            '<td>' + escapeHtml(p.unit || '—') + '</td>' +
                            '<td>' + escapeHtml(formatDate(p.created_at)) + '</td>' +
                        '</tr>';
                    }).join('') +
                '</tbody>' +
            '</table></div>';
    }

    function renderMyData(me) {
        var card = document.getElementById('myDataCard');
        var container = document.getElementById('myData');

        if (!me) {
            card.style.display = 'none';
            return;
        }

        card.style.display = '';

        var h = me.household || {};

        var header =
            '<p><strong>Household:</strong> ' + escapeHtml(h.name || '—') +
            ' &nbsp;|&nbsp; <strong>Municipality:</strong> ' + escapeHtml(h.municipality || '—') +
            ' &nbsp;|&nbsp; <strong>Tariff:</strong> R' + formatNumber(h.tariff_rate, 4) + ' / kWh' +
            ' &nbsp;|&nbsp; <strong>Budget:</strong> R' + formatNumber(h.budget, 2) + '</p>';

        container.innerHTML =
            header +
            appliancesTable(me.appliances) +
            billsTable(me.bills) +
            weeklyLogsTable(me.weekly_logs) +
            predictionsTable(me.predictions);
    }

    function renderUserDetails(users) {
        var details = document.getElementById('userDetails');

        if (!users || users.length === 0) {
            details.innerHTML = '';
            return;
        }

        details.innerHTML = users.map(function (u) {
            var h = u.household || {};
            var appliances = u.appliances || [];
            var isMe = !!u.is_current_user;

            return '<details style="margin-bottom:1rem">' +
                '<summary>' +
                    '<strong>' + escapeHtml(u.username) + '</strong>' +
                    (isMe ? ' <span style="color:#b26a00">(You)</span>' : '') +
                    ' — ' + escapeHtml(u.email) +
                    ' (' + appliances.length + ' appliance' + (appliances.length === 1 ? '' : 's') + ')' +
                '</summary>' +
                '<p style="margin-top:0.75rem">' +
                    '<strong>Household:</strong> ' + escapeHtml(h.name || '—') +
                    ' &nbsp;|&nbsp; <strong>Municipality:</strong> ' + escapeHtml(h.municipality || '—') +
                    ' &nbsp;|&nbsp; <strong>Budget:</strong> R' + formatNumber(h.budget, 2) +
                '</p>' +
                appliancesTable(appliances) +
                billsTable(u.bills) +
                weeklyLogsTable(u.weekly_logs) +
                predictionsTable(u.predictions) +
            '</details>';
        }).join('');
    }

    function filterUsers() {
        var search = document.getElementById('userSearch').value.toLowerCase().trim();

        var filtered = allUsers.filter(function (u) {
            var h = u.household || '';

            var searchable = [
                u.username,
                u.email,
                h.name,
                h.municipality
            ].join(' ').toLowerCase();

            return searchable.includes(search);
        });

        renderUserRows(filtered);
    }

    async function loadAdminDashboard() {
        var totalUsers = document.getElementById('totalUsers');
        var adminError = document.getElementById('adminError');

        try {
            var response = await fetch('/api/admin/dashboard', {
                credentials: 'include',
                headers: { 'Accept': 'application/json' }
            });

            if (response.status === 401) {
                window.location.href = 'login.html';
                return;
            }

            var data = await response.json().catch(function () {
                return {};
            });

            if (!response.ok) {
                throw new Error(data.error || 'Could not load the admin dashboard.');
            }

            allUsers = data.users || [];

            renderOverview(data);
            renderMunicipalities(data.municipalities);
            renderApplianceStatistics(data.appliance_categories);

            var me = allUsers.find(function (u) {
                return u.is_current_user;
            });

            renderMyData(me);
            renderUserRows(allUsers);
            renderUserDetails(allUsers);

            document.getElementById('userSearch').addEventListener('input', filterUsers);

        } catch (err) {
            if (adminError) {
                adminError.textContent = err.message || String(err);
            }
        }
    }
document.addEventListener('DOMContentLoaded', function () {
    document.getElementById('userRows').addEventListener('click', function (event) {
        var button = event.target.closest('.delete-user-btn');

        if (!button) return;

        deleteUser(button.dataset.userId, button);
    });

    loadAdminDashboard();
});

})();
