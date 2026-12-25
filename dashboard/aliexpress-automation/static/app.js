/* ═══════════════════════════════════════════════════════════════════════════
   app.js — Dashboard client-side logic
   ═══════════════════════════════════════════════════════════════════════════ */

const API_BASE = '';

// ─── UI: Tab Switching ──────────────────────────────────────────────────────

function showTab(tabName) {
    // Hide all tabs
    ['dashboard', 'settings', 'logs'].forEach(name => {
        const tab = document.getElementById(`tab-${name}`);
        const nav = document.getElementById(`nav-${name}`);
        if (tab) tab.style.display = 'none';
        if (nav) nav.classList.remove('active');
    });

    // Show active tab
    const activeTab = document.getElementById(`tab-${tabName}`);
    const activeNav = document.getElementById(`nav-${tabName}`);
    if (activeTab) activeTab.style.display = 'block';
    if (activeNav) activeNav.classList.add('active');

    if (tabName === 'dashboard') refreshAll();
}

// ─── UI: Toasts ─────────────────────────────────────────────────────────────

function showToast(message, type = 'info') {
    const toast = document.createElement('div');
    toast.className = 'toast';
    toast.textContent = message;
    document.body.appendChild(toast);
    setTimeout(() => {
        toast.style.opacity = '0';
        setTimeout(() => toast.remove(), 300);
    }, 3000);
}

// ─── API Helpers ────────────────────────────────────────────────────────────

async function apiGet(path) {
    try {
        const res = await fetch(`${API_BASE}${path}`);
        return await res.json();
    } catch (e) {
        console.error(`GET ${path} failed:`, e);
        return null;
    }
}

async function apiPost(path, body = null) {
    try {
        const opts = { method: 'POST', headers: { 'Content-Type': 'application/json' } };
        if (body) opts.body = JSON.stringify(body);
        const res = await fetch(`${API_BASE}${path}`, opts);
        return await res.json();
    } catch (e) {
        console.error(`POST ${path} failed:`, e);
        return null;
    }
}

// ─── Refresh Stats ──────────────────────────────────────────────────────────

async function refreshStats() {
    const data = await apiGet('/api/stats');
    if (!data) return;

    document.getElementById('stat-products').textContent = data.total_products || 0;
    if (document.getElementById('stat-posted-products')) {
        document.getElementById('stat-posted-products').textContent = data.posted_products || 0;
    }
    if (document.getElementById('stat-remaining-products')) {
        document.getElementById('stat-remaining-products').textContent = data.remaining_products || 0;
    }
    document.getElementById('stat-total').textContent = data.total_posts || 0;
    if (document.getElementById('stat-success')) {
        document.getElementById('stat-success').textContent = data.successful || 0;
    }
    if (document.getElementById('stat-failed')) {
        document.getElementById('stat-failed').textContent = data.failed || 0;
    }

    const dot = document.getElementById('status-dot');
    const text = document.getElementById('status-text');
    const toggleBtn = document.getElementById('btn-toggle');
    if (data.scheduler_running) {
        dot.className = 'status-dot';
        text.textContent = 'Scheduler Active';
        toggleBtn.textContent = '⏸ Stop Scheduler';
        toggleBtn.className = 'btn btn-danger';
    } else {
        dot.className = 'status-dot inactive';
        text.textContent = 'Scheduler Off';
        toggleBtn.textContent = '▶ Start Scheduler';
        toggleBtn.className = 'btn btn-outline';
    }
}

// ─── Refresh Post History ───────────────────────────────────────────────────

async function refreshLogs() {
    const data = await apiGet('/api/logs?limit=20');
    const tbody = document.querySelector('#logs-table tbody');
    if (!data || data.length === 0) {
        tbody.innerHTML = '<tr><td colspan="6" style="text-align:center;padding:20px;color:var(--text-dim)">No history.</td></tr>';
        return;
    }

    const getStatusIcon = (status) => {
        if (status === 'success') return '<span style="color:var(--accent-success)">✅</span>';
        if (status === 'failed') return '<span style="color:var(--accent-danger)">❌</span>';
        return '<span style="color:var(--text-dim)">—</span>';
    };

    tbody.innerHTML = data.map(log => {
        const time = log.last_post ? new Date(log.last_post).toLocaleTimeString() : '—';
        return `<tr>
            <td title="${log.product_title}">${log.product_title.substring(0, 40)}...</td>
            <td style="text-align:center">${getStatusIcon(log.platforms.telegram)}</td>
            <td style="text-align:center">${getStatusIcon(log.platforms.facebook_page)}</td>
            <td style="text-align:center">${getStatusIcon(log.platforms.facebook_group)}</td>
            <td style="text-align:center">${getStatusIcon(log.platforms.instagram)}</td>
            <td style="text-align:center">${getStatusIcon(log.platforms.youtube)}</td>
            <td>${time}</td>
        </tr>`;
    }).join('');
}

// ─── Refresh Live Logs ──────────────────────────────────────────────────────

async function refreshLiveLogs() {
    const data = await apiGet('/api/live-logs?limit=50');
    const viewer = document.getElementById('live-logs');
    if (!data || data.length === 0) return;

    viewer.innerHTML = data.map(entry => {
        const time = entry.timestamp ? new Date(entry.timestamp).toLocaleTimeString() : '';
        return `<div><span style="color:#555">[${time}]</span> ${entry.message}</div>`;
    }).join('');
    viewer.scrollTop = viewer.scrollHeight;
}

// ─── Refresh Queue Preview ──────────────────────────────────────────────────

async function refreshPreview() {
    const data = await apiGet('/api/preview?limit=5');
    const container = document.getElementById('preview-list');
    if (!data || data.length === 0) {
        container.innerHTML = '<p style="color:var(--text-dim)">Queue empty.</p>';
        return;
    }

    container.innerHTML = data.map(p => `
        <div style="min-width: 100px; text-align: center;">
            <img src="${p.image_url || '/static/placeholder.png'}" style="width: 80px; height: 80px; border-radius: 10px; object-fit: cover; margin-bottom: 5px; border: 1px solid var(--glass-border);">
            <div style="font-size: 0.65rem; color: var(--text-dim); height: 2.4em; overflow: hidden;">${p.title}</div>
        </div>
    `).join('');
}

// ─── Caption Preview Logic ──────────────────────────────────────────────────

function updateCaptionPreview() {
    const template = document.getElementById('cfg-caption-template').value;
    const preview = document.getElementById('caption-preview');
    
    if (!template) {
        preview.textContent = "Your caption will appear here...";
        return;
    }

    // Sample data for preview
    const sample = {
        title: "Portable High-Speed SSD 2TB",
        price: "129.90",
        original_price: "250.00",
        discount: "48%",
        link: "https://s.click.aliexpress.com/e/_SampleLink",
        emoji: "🚀"
    };

    let rendered = template
        .replace(/{title}/g, sample.title)
        .replace(/{price}/g, `₪${sample.price}`)
        .replace(/{original_price}/g, `₪${sample.original_price}`)
        .replace(/{discount}/g, sample.discount)
        .replace(/{link}/g, sample.link)
        .replace(/{emoji}/g, sample.emoji)
        .replace(/{code}/g, '104');

    preview.textContent = rendered;
}

// ─── Database Management ────────────────────────────────────────────────────

async function clearDatabase() {
    if (!confirm("Are you sure? This will delete ALL imported products and post logs forever!")) return;
    
    showToast("Clearing database...", "info");
    const result = await apiPost('/api/clear-products');
    if (result && result.status === 'ok') {
        showToast("Database cleared successfully!", "success");
        refreshAll();
    }
}

// ─── Settings Logic ─────────────────────────────────────────────────────────

async function loadSettings() {
    const data = await apiGet('/api/settings');
    if (!data) return;

    const token = data.telegram_bot_token || '';
    document.getElementById('cfg-tg-token').value = token;
    const warning = document.getElementById('tg-token-warning');
    if (warning) {
        warning.style.display = (token === '********') ? 'block' : 'none';
    }
    
    document.getElementById('cfg-tg-channel').value = data.telegram_channel_id || '';
    document.getElementById('cfg-interval').value = data.schedule_interval_minutes || 60;
    document.getElementById('cfg-products').value = data.products_per_cycle || 3;
    document.getElementById('cfg-enable-scraping').checked = data.enable_scraping !== false;
    document.getElementById('cfg-headless-mode').checked = data.headless_mode !== false;
    document.getElementById('cfg-caption-template').value = data.caption_template || '';
    
    if (document.getElementById('cfg-start-hour')) {
        document.getElementById('cfg-start-hour').value = data.active_start_hour !== undefined ? data.active_start_hour : 8;
    }
    if (document.getElementById('cfg-end-hour')) {
        document.getElementById('cfg-end-hour').value = data.active_end_hour !== undefined ? data.active_end_hour : 23;
    }
    
    const days = data.active_days || ['sun', 'mon', 'tue', 'wed', 'thu', 'fri', 'sat'];
    ['sun', 'mon', 'tue', 'wed', 'thu', 'fri', 'sat'].forEach(d => {
        const el = document.getElementById(`day-${d}`);
        if (el) el.checked = days.includes(d);
    });

    updateCaptionPreview();
}

async function saveSettings() {
    const activeDays = [];
    ['sun', 'mon', 'tue', 'wed', 'thu', 'fri', 'sat'].forEach(d => {
        const el = document.getElementById(`day-${d}`);
        if (el && el.checked) activeDays.push(d);
    });

    const body = {
        telegram_bot_token: document.getElementById('cfg-tg-token').value,
        telegram_channel_id: document.getElementById('cfg-tg-channel').value,
        schedule_interval_minutes: parseInt(document.getElementById('cfg-interval').value),
        products_per_cycle: parseInt(document.getElementById('cfg-products').value),
        enable_scraping: document.getElementById('cfg-enable-scraping').checked,
        headless_mode: document.getElementById('cfg-headless-mode').checked,
        caption_template: document.getElementById('cfg-caption-template').value,
        active_start_hour: parseInt(document.getElementById('cfg-start-hour').value),
        active_end_hour: parseInt(document.getElementById('cfg-end-hour').value),
        active_days: activeDays
    };

    const result = await apiPost('/api/settings', body);
    if (result && result.status === 'ok') {
        showToast("Settings saved!", "success");
    }
}

// ─── Background Actions ─────────────────────────────────────────────────────

async function runNow() {
    showToast("Starting cycle...", "info");
    await apiPost('/api/run');
    setTimeout(refreshAll, 1000);
}

async function toggleScheduler() {
    const result = await apiPost('/api/toggle');
    if (result) {
        showToast(result.scheduler_running ? "Scheduler Started" : "Scheduler Stopped", "success");
        refreshStats();
    }
}

async function importCSV() {
    const el = document.getElementById('csv-path');
    const path = el ? el.value.trim() : '';
    if (!path) {
        showToast("Please enter a file path first.", "error");
        return;
    }
    
    showToast("Importing...", "info");
    const result = await apiPost(`/api/import-products?file_path=${encodeURIComponent(path)}`);
    if (result && result.status === 'ok') {
        showToast("Import started!", "success");
        setTimeout(refreshAll, 3000);
    }
}

async function reauth(platform) {
    showToast(`Opening ${platform} login window...`, "info");
    try {
        const result = await apiPost(`/api/reauth/${platform}`);
        if (result && result.status === 'ok') {
            showToast(result.message, "success");
        } else {
            showToast("Failed to open login window.", "error");
        }
    } catch (e) {
        showToast("Error triggering reauth.", "error");
    }
}

async function testFacebook() {
    try {
        showToast("Starting Facebook test post...", "info");
        const res = await apiPost('/api/test-post/facebook');
        showToast(res.message, "success");
    } catch (err) {
        showToast("Error triggering Facebook test: " + err.message, "error");
    }
}

async function testTelegram() {
    showToast("Testing Telegram connection...", "info");
    const result = await apiPost('/api/test-telegram');
    if (result && result.success) {
        showToast(`✅ Success! Connected to @${result.bot_name}`, "success");
    } else {
        showToast(`❌ Connection Failed: ${result ? result.error : 'Network error'}`, "error");
    }
}

async function testPostPlatform(plat) {
    showToast(`Testing ${plat} post...`, "info");
    await apiPost(`/api/test-post/${plat}`);
    setTimeout(refreshAll, 3000);
}

// ─── Core ───────────────────────────────────────────────────────────────────

async function refreshAll() {
    refreshStats();
    refreshLogs();
    refreshLiveLogs();
    refreshPreview();
}

document.addEventListener('DOMContentLoaded', () => {
    loadSettings();
    refreshAll();
    setInterval(refreshAll, 10000);
});
