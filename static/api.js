// api.js - Handles all network requests

export const API = {
    async fetchSessionSummary(sessionId) {
        const res = await fetch(`/lockdown/${sessionId}/summary`);
        if (!res.ok) throw new Error('Summary fetch failed');
        return await res.json();
    },

    async fetchSessionChart(sessionId) {
        const res = await fetch(`/lockdown/${sessionId}/chart`);
        return res.ok ? await res.json() : [];
    },

    async fetchSessionTrades(sessionId) {
        const res = await fetch(`/lockdown/${sessionId}/trades`);
        return res.ok ? await res.json() : [];
    },

    async fetchSessionLogs(sessionId) {
        const res = await fetch(`/lockdown/${sessionId}/logs`);
        return res.ok ? await res.json() : [];
    },

    async fetchGlobalSummary() {
        const res = await fetch('/lockdown/global_summary');
        return res.ok ? await res.json() : null;
    },

    async fetchGlobalChart() {
        const res = await fetch('/lockdown/global_chart');
        return res.ok ? await res.json() : [];
    },

    async fetchGlobalLogs() {
        const res = await fetch('/lockdown/global_logs');
        return res.ok ? await res.json() : [];
    },

    async createSessionFromBacktest(resultId, initialCapital) {
        const res = await fetch('/lockdown/create', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ result_id: resultId, initial_capital: initialCapital })
        });
        if (!res.ok) {
            const txt = await res.text();
            throw new Error(`Create failed (${res.status}): ${txt}`);
        }
        return await res.json();
    },

    async fetchActiveStrategies() {
        const res = await fetch('/lockdown/active_strategies');
        return res.ok ? await res.json() : [];
    },

    async manualTrade(sessionId, action, amount) {
        const res = await fetch(`/lockdown/${sessionId}/trade`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ action, amount })
        });
        if (!res.ok) {
            const txt = await res.text();
            throw new Error(`Trade failed (${res.status}): ${txt}`);
        }
        return await res.json();
    },

    async syncSession(sessionId) {
        const res = await fetch(`/lockdown/${sessionId}/sync`, { method: 'POST' });
        if (!res.ok) throw new Error('Sync failed');
    },

    async syncAllSessions() {
        const res = await fetch('/lockdown/sync_all', { method: 'POST' });
        if (!res.ok) throw new Error('Sync failed');
    },

    async adjustBalance(sessionId, amount, type) {
        const res = await fetch(`/lockdown/${sessionId}/adjust`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ amount, type })
        });
        if (!res.ok) {
            const txt = await res.text();
            throw new Error(`Server Error (${res.status}): ${txt}`);
        }
        return await res.json();
    },

    async deleteSession(sessionId) {
        const res = await fetch(`/lockdown/delete/${sessionId}`, { method: 'POST' });
        return res.ok;
    },

    async deleteBacktest(resultId) {
        const res = await fetch(`/lockdown/delete_backtest/${resultId}`, { method: 'POST' });
        if (!res.ok) throw new Error(`Delete failed (${res.status})`);
    }
};
