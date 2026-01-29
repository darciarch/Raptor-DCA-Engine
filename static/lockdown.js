import { API } from './api.js';
import { UI } from './ui.js';
import { Charts } from './charts.js';
import { Settings } from './settings.js';

// State
const state = {
    sessionId: null,
    summary: null,
    snapshots: [],
    trades: [],
    logs: [],
    globalData: [],
    globalSummary: null,
    globalChartMode: 'value', // 'value' or 'pnl'
    globalTimeRange: 'ALL',
    updateInterval: null
};

// --- Initialization ---

document.addEventListener('DOMContentLoaded', () => {
    // Expose functions to window for HTML onclick handlers (legacy support)
    window.loadSession = loadSession;
    window.closeSession = closeSession;
    window.initLockdownFromBacktest = initLockdownFromBacktest;
    window.deleteSession = deleteSession;
    window.adjustBalance = adjustBalance;
    window.syncSession = syncSession;
    window.syncAllSessions = syncAllSessions;
    window.manualTrade = manualTrade;
    window.openSettings = () => Settings.openModal();
    window.closeSettings = () => Settings.closeModal();
    window.saveSettings = () => {
        const newSettings = Settings.saveFromModal();
        // Force re-render of header to apply new settings immediately
        if (state.summary) UI.renderSessionHeader(state.summary, newSettings);
        // Actually renderSessionHeader expects session object, but we might need to re-fetch or just re-render.
        // The backend provides the text/class now, so changing settings locally might not update text immediately 
        // unless we re-fetch or if settings control client-side overrides.
        // Since we moved logic to backend, client-side settings for "Icon vs Text" might need to be sent to backend 
        // OR we just handle the display preference here if the backend sends raw data too.
        // Wait, my plan was SSOT from backend. 
        // If user changes "Icon vs Text", that's a client-side preference on HOW to display the status.
        // The backend sends `sync_status` ('live', 'stale'). 
        // The UI.js `renderSessionHeader` uses `sync_text` from backend.
        // If we want to support the toggle, UI.js should use `sync_status` and the Setting to decide what to show.
        // Let's update UI.js to handle this hybrid approach if needed, or just rely on backend text.
        // For now, let's re-fetch to be safe.
        if (state.sessionId) fetchSessionData();
    };

    window.toggleGlobalChart = (mode) => {
        state.globalChartMode = mode;
        document.getElementById('btn-global-val').className = mode === 'value' ? 'btn-xs active' : 'btn-xs';
        document.getElementById('btn-global-pnl').className = mode === 'pnl' ? 'btn-xs active' : 'btn-xs';
        Charts.renderGlobalChart(state.globalData, state.globalChartMode, state.globalTimeRange);
        UI.updateGlobalStats(state.globalSummary, state.globalData, state.globalChartMode, state.globalTimeRange);
    };

    window.setGlobalRange = (range) => {
        state.globalTimeRange = range;
        document.querySelectorAll('.btn-xs[onclick^="setGlobalRange"]').forEach(btn => {
            btn.classList.toggle('active', btn.innerText === range);
        });
        Charts.renderGlobalChart(state.globalData, state.globalChartMode, state.globalTimeRange);
        UI.updateGlobalStats(state.globalSummary, state.globalData, state.globalChartMode, state.globalTimeRange);
    };

    // Initial Load
    initGlobalDashboard();
});

// --- Main Workflows ---

async function initGlobalDashboard() {
    await Promise.all([
        updateGlobalData(),
        updateActiveStrategies()
    ]);

    // Start Polling
    setInterval(() => {
        updateGlobalData();
        updateActiveStrategies();
        if (state.sessionId) fetchSessionData();
    }, 3000); // 3s polling for everything
}

async function updateGlobalData() {
    try {
        const [summary, chartData, logs] = await Promise.all([
            API.fetchGlobalSummary(),
            API.fetchGlobalChart(),
            API.fetchGlobalLogs()
        ]);

        state.globalSummary = summary;
        state.globalData = chartData;

        UI.updateGlobalStats(summary, chartData, state.globalChartMode, state.globalTimeRange);
        Charts.renderGlobalChart(chartData, state.globalChartMode, state.globalTimeRange);
        UI.renderLogs(logs, 'global-log-container');
    } catch (e) {
        console.error("Global Update Error:", e);
    }
}

async function updateActiveStrategies() {
    try {
        const strategies = await API.fetchActiveStrategies();
        UI.renderActiveStrategies(strategies, loadSession, deleteSession, state.sessionId);
    } catch (e) {
        console.error("Active Strategies Error:", e);
    }
}

async function initLockdownFromBacktest(resultId) {
    try {
        const val = prompt('Initial capital ($):', '10000');
        if (val === null) return;
        const initial = parseFloat(val);
        if (isNaN(initial) || initial <= 0) return alert('Invalid capital');
        const resp = await API.createSessionFromBacktest(resultId, initial);
        if (resp.status !== 'success') {
            return alert(resp.error || 'Could not create session');
        }
        await updateActiveStrategies();
        await loadSession(resp.session_id);
    } catch (e) {
        alert(e.message);
    }
}

async function loadSession(id) {
    state.sessionId = id;

    // UI Switching
    const emptyView = document.getElementById('empty-view');
    const detailView = document.getElementById('detail-view');
    if (emptyView) emptyView.style.display = 'none';
    if (detailView) detailView.style.display = 'block';

    document.querySelectorAll('.session-item').forEach(el => el.classList.remove('active'));
    // We don't have the sidebar element reference easily here without querying by ID or attribute
    // But UI.renderActiveStrategies rebuilds the list, so we might lose the 'active' class on rebuild.
    // Actually, renderActiveStrategies is called periodically. It should highlight the active session.
    // We can add logic in UI.js to highlight `state.sessionId`.

    await fetchSessionData();
}

async function fetchSessionData() {
    if (!state.sessionId) return;

    try {
        const summary = await API.fetchSessionSummary(state.sessionId);
        state.summary = summary;

        // Parallel fetch for heavy data
        const [chartData, trades, logs] = await Promise.all([
            API.fetchSessionChart(state.sessionId),
            API.fetchSessionTrades(state.sessionId),
            API.fetchSessionLogs(state.sessionId)
        ]);

        state.snapshots = chartData;
        state.trades = trades;
        state.logs = logs;

        // Render
        UI.renderSessionHeader(summary, Settings.get());
        UI.updateFundingUI(summary);
        UI.renderTrades(trades);
        UI.renderLogs(logs, 'log-body');

        Charts.renderSessionChart(chartData, trades, {
            current_capital: summary.current_capital,
            holdings_val: 0, // Calculated in backend equity usually, or we can approx
            // Actually charts.js handles fallback if empty.
        });

    } catch (e) {
        console.error("Session Sync Error:", e);
    }
}

function closeSession() {
    state.sessionId = null;
    state.summary = null;
    const emptyView = document.getElementById('empty-view');
    const detailView = document.getElementById('detail-view');
    if (detailView) detailView.style.display = 'none';
    if (emptyView) emptyView.style.display = 'flex';
    // Remove active highlight
    document.querySelectorAll('.session-item').forEach(el => el.classList.remove('active'));
}

async function adjustBalance(isDeposit) {
    if (!state.sessionId) return;
    const promptText = isDeposit ? 'Deposit Amount ($):' : 'Withdraw Amount ($):';
    const val = prompt(promptText);
    if (!val) return;

    const amount = parseFloat(val);
    if (isNaN(amount) || amount <= 0) return alert('Invalid amount');

    try {
        await API.adjustBalance(state.sessionId, amount, isDeposit ? 'DEPOSIT' : 'WITHDRAW');
        await fetchSessionData();
    } catch (e) {
        alert(e.message);
    }
}

async function manualTrade(action) {
    if (!state.sessionId) return;
    const val = prompt(`${action.toUpperCase()} amount in USD:`);
    const amount = parseFloat(val);
    if (!val || isNaN(amount) || amount <= 0) return alert('Invalid amount');
    try {
        await API.manualTrade(state.sessionId, action, amount);
        await fetchSessionData();
        alert(`${action} executed`);
    } catch (e) {
        alert(e.message);
    }
}

async function syncSession() {
    if (!state.sessionId) return;
    const btn = document.getElementById('sync-btn');
    if (btn) {
        btn.innerText = 'Syncing...';
        btn.disabled = true;
    }
    try {
        await API.syncSession(state.sessionId);
        setTimeout(async () => {
            await fetchSessionData();
            if (btn) {
                btn.innerText = 'Done';
                btn.disabled = false;
                setTimeout(() => btn.innerText = '⟳ Sync', 1000);
            }
        }, 1000);
    } catch (e) {
        if (btn) btn.innerText = 'Error';
    }
}

async function syncAllSessions() {
    const btn = document.getElementById('global-sync-btn');
    if (btn) {
        btn.innerText = 'Syncing...';
        btn.disabled = true;
    }
    try {
        await API.syncAllSessions();
        setTimeout(async () => {
            await updateGlobalData();
            await updateActiveStrategies();
            if (btn) {
                btn.innerText = 'Done';
                btn.disabled = false;
                setTimeout(() => btn.innerText = '⟳ Force Sync', 1000);
            }
        }, 1000);
    } catch (e) {
        if (btn) btn.innerText = 'Error';
    }
}

async function deleteSession(id) {
    if (confirm('Are you sure you want to stop and delete this session?')) {
        await API.deleteSession(id);
        if (state.sessionId === id) {
            state.sessionId = null;
            document.getElementById('detail-view').style.display = 'none';
            document.getElementById('empty-view').style.display = 'flex'; // Flex or block?
            // Check original CSS, usually flex for centering
            document.getElementById('empty-view').style.display = 'block';
        }
        updateActiveStrategies();
    }
}
