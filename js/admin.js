/* js/admin.js — Admin dashboard loader. */
(function () {
  'use strict';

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
    try { return new Date(iso).toLocaleDateString(); }
    catch (e) { return iso; }
  }

  function renderUserRows(users) {
    var rows = document.getElementById('userRows');
    if (!users || users.length === 0) {
      rows.innerHTML = '<tr><td colspan="10">No registered users yet.</td></tr>';
      return;
    }
    rows.innerHTML = users.map(function (u) {
      var h = u.household || {};
      var isMe = !!u.is_current_user;
      var rowStyle = isMe ? ' style="background:#fff8e1; font-weight:600"' : '';
      var name = escapeHtml(u.username) + (isMe ? ' <span style="color:#b26a00">(You)</span>' : '');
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
      '</tr>';
    }).join('');
  }

  function appliancesTable(appliances) {
    if (!appliances || appliances.length === 0) {
      return '<p><em>No appliances saved.</em></p>';
    }
    return '<h3>Appliances (' + appliances.length + ')</h3>' +
      '<div style="overflow-x:auto"><table style="width:100%; text-align:left; border-collapse:collapse">' +
        '<thead><tr><th>Name</th><th>Watts</th><th>Hours/day</th><th>Days/week</th></tr></thead><tbody>' +
        appliances.map(function (a) {
          return '<tr><td>' + escapeHtml(a.name) + '</td>' +
            '<td>' + formatNumber(a.wattage, 0) + '</td>' +
            '<td>' + formatNumber(a.hours_per_day, 1) + '</td>' +
            '<td>' + formatNumber(a.days_per_week, 1) + '</td></tr>';
        }).join('') +
      '</tbody></table></div>';
  }

  function billsTable(bills) {
    if (!bills || bills.length === 0) return '<p><em>No bills saved.</em></p>';
    return '<h3>Bills (' + bills.length + ')</h3>' +
      '<div style="overflow-x:auto"><table style="width:100%; text-align:left; border-collapse:collapse">' +
        '<thead><tr><th>Period start</th><th>Period end</th><th>Actual kWh</th><th>Actual cost</th><th>Top-up</th><th>Notes</th></tr></thead><tbody>' +
        bills.map(function (b) {
          return '<tr><td>' + escapeHtml(b.period_start || '—') + '</td>' +
            '<td>' + escapeHtml(b.period_end || '—') + '</td>' +
            '<td>' + formatNumber(b.actual_kwh, 3) + '</td>' +
            '<td>' + formatNumber(b.actual_cost, 2) + '</td>' +
            '<td>' + formatNumber(b.top_up, 2) + '</td>' +
            '<td>' + escapeHtml(b.notes || '') + '</td></tr>';
        }).join('') +
      '</tbody></table></div>';
  }

  function weeklyLogsTable(logs) {
    if (!logs || logs.length === 0) return '<p><em>No weekly logs saved.</em></p>';
    return '<h3>Weekly logs (' + logs.length + ')</h3>' +
      '<div style="overflow-x:auto"><table style="width:100%; text-align:left; border-collapse:collapse">' +
        '<thead><tr><th>Week #</th><th>Year</th><th>Total kWh</th><th>Unusual?</th><th>Notes</th></tr></thead><tbody>' +
        logs.map(function (l) {
          return '<tr><td>' + escapeHtml(l.week_number) + '</td>' +
            '<td>' + escapeHtml(l.week_year) + '</td>' +
            '<td>' + formatNumber(l.total_kwh, 3) + '</td>' +
            '<td>' + (l.is_unusual_week ? 'Yes' : 'No') + '</td>' +
            '<td>' + escapeHtml(l.notes || '') + '</td></tr>';
        }).join('') +
      '</tbody></table></div>';
  }

  function predictionsTable(preds) {
    if (!preds || preds.length === 0) return '<p><em>No predictions saved.</em></p>';
    return '<h3>Saved predictions (' + preds.length + ')</h3>' +
      '<div style="overflow-x:auto"><table style="width:100%; text-align:left; border-collapse:collapse">' +
        '<thead><tr><th>Type</th><th>Value</th><th>Unit</th><th>Created</th></tr></thead><tbody>' +
        preds.map(function (p) {
          return '<tr><td>' + escapeHtml(p.prediction_type) + '</td>' +
            '<td>' + formatNumber(p.predicted_value, 2) + '</td>' +
            '<td>' + escapeHtml(p.unit || '—') + '</td>' +
            '<td>' + escapeHtml(formatDate(p.created_at)) + '</td></tr>';
        }).join('') +
      '</tbody></table></div>';
  }

  function renderMyData(me) {
    var card = document.getElementById('myDataCard');
    var container = document.getElementById('myData');
    if (!me) { card.style.display = 'none'; return; }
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
    if (!users || users.length === 0) { details.innerHTML = ''; return; }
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
      '</details>';
    }).join('');
  }

  async function loadAdminDashboard() {
    var totalUsers = document.getElementById('totalUsers');
    var adminError = document.getElementById('adminError');

    try {
      var response = await fetch('/api/admin/dashboard', {
        credentials: 'include',
        headers: { 'Accept': 'application/json' }
      });
      if (response.status === 401) { window.location.href = 'login.html'; return; }

      var data = await response.json().catch(function () { return {}; });
      if (!response.ok) throw new Error(data.error || 'Could not load the admin dashboard.');

      var users = data.users || [];
      totalUsers.textContent = data.total_users;

      var me = users.find(function (u) { return u.is_current_user; });
      renderMyData(me);
      renderUserRows(users);
      renderUserDetails(users);
    } catch (err) {
      if (adminError) adminError.textContent = err.message || String(err);
    }
  }

  document.addEventListener('DOMContentLoaded', loadAdminDashboard);
})();