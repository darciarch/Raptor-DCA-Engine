// ui.js - Handles DOM updates
import { Settings } from './settings.js';

export const UI = {
    formatCurrency(val) {
        if (val === undefined || val === null) return '$0.00';
        return (val < 0 ? '-$' : '$') + Math.abs(val).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    },

    renderSessionHeader(s, settings = null) {
        const prefs = settings || Settings.get();
        document.getElementById('s-name').innerText = s.strategy_name;
        document.getElementById('s-capital').innerText = this.formatCurrency(s.equity);
        document.getElementById('s-last-price').innerText = s.last_updated ? new Date(s.last_updated).toLocaleString() : '-';

        // SSOT: Backend sends pre-calculated status text and color class
        const syncEl = document.getElementById('s-last-sync');
        if (syncEl) {
            const status = s.sync_status || 'offline';
            const text = s.sync_text || status;
            const colorMap = {
                live: 'text-green',
                stale: 'text-orange',
                waiting: 'text-muted',
                offline: 'text-red'
            };
            const colorClass = colorMap[status] || (s.sync_class || 'text-muted');
            const glowClass = prefs.syncGlow && status === 'live' ? 'glow-animation' : '';

            if (prefs.syncMode === 'icon') {
                syncEl.innerHTML = `<span class="${colorClass} ${glowClass}">●</span> <span class="monospace">${text}</span>`;
                syncEl.className = '';
            } else {
                syncEl.innerHTML = text;
                syncEl.className = `monospace ${colorClass} ${glowClass}`.trim();
            }
        }

        // Holdings
        const holdings = JSON.parse(s.holdings_json || '{}');
        const lastPrice = s.last_price || 0;
        const hText = Object.entries(holdings)
            .filter(([, v]) => v > 0.00001)
            .map(([k, v]) => `${k}: ${v.toFixed(6)} (${this.formatCurrency(v * lastPrice)})`)
            .join(' ');
        const hEl = document.getElementById('s-holdings');
        hEl.innerText = hText ? `${hText}, cash: ${this.formatCurrency(s.current_capital)}` : '100% Cash';
        hEl.className = hText ? 'monospace text-green' : 'monospace text-muted';
    },

    updateFundingUI(s) {
        const netDeposits = Number(s.net_deposits || s.initial_capital || 0);
        const totalPnl = Number(s.net_pnl || 0);
        const pnlPercent = Number(s.net_pnl_pct || 0) * 100;
        const maxDd = Number(s.max_drawdown || 0) * 100;
        const maxRunUp = Number(s.max_runup || 0) * 100;

        // PnL
        const pnlEl = document.getElementById('s-pnl');
        pnlEl.innerText = this.formatCurrency(totalPnl);
        pnlEl.className = totalPnl >= 0 ? 'stat-value text-green' : 'stat-value text-red';

        const pnlPctEl = document.getElementById('s-pnl-pct');
        if (pnlPctEl) {
            pnlPctEl.innerText = `(${pnlPercent.toFixed(2)}%)`;
            pnlPctEl.className = totalPnl >= 0 ? 'monospace text-green' : 'monospace text-red';
        }

        // Drawdown & Run-Up
        document.getElementById('s-dd').innerText = maxDd.toFixed(2) + '%';

        const runUpEl = document.getElementById('s-runup');
        if (runUpEl) {
            runUpEl.innerText = maxRunUp.toFixed(2) + '%';
            runUpEl.className = 'stat-value text-green';
        }

        // Funding Details
        const initial = s.initial_capital || 0;
        const adjustments = netDeposits - initial;

        document.getElementById('fund-initial').innerText = this.formatCurrency(initial);
        const adjEl = document.getElementById('fund-adjust');
        adjEl.innerText = `${adjustments >= 0 ? '+' : ''}${this.formatCurrency(adjustments)}`;
        adjEl.className = adjustments > 0 ? 'monospace text-green' : (adjustments < 0 ? 'monospace text-red' : 'monospace text-muted');
    },

    renderTrades(trades) {
        const tBody = document.getElementById('trade-body');
        if (!trades || trades.length === 0) {
            tBody.innerHTML = '<tr><td colspan="6" class="empty">No trades recorded yet.</td></tr>';
            return;
        }

        tBody.innerHTML = trades.map(t => {
            const iso = t.timestamp.endsWith('Z') ? t.timestamp : `${t.timestamp}Z`;
            const total = t.price * t.amount;
            let typeClass = 'badge-info';
            if (t.type === 'BUY') typeClass = 'badge-buy';
            else if (t.type === 'SELL') typeClass = 'badge-sell';
            else if (t.type === 'DEPOSIT') typeClass = 'badge-deposit';
            else if (t.type === 'WITHDRAW') typeClass = 'badge-withdraw';

            return `
                <tr>
                    <td class="text-muted monospace">${new Date(iso).toLocaleString()}</td>
                    <td><span class="${typeClass}">${t.type}</span></td>
                    <td class="monospace">${t.ticker}</td>
                    <td class="monospace">${this.formatCurrency(t.price)}</td>
                    <td class="monospace">${t.amount.toFixed(4)}</td>
                    <td class="monospace text-bright">${this.formatCurrency(total)}</td>
                </tr>
            `;
        }).join('');
    },

    renderLogs(logs, containerId = 'log-body') {
        const lBody = document.getElementById(containerId);
        if (!lBody) return;

        if (!logs || logs.length === 0) {
            lBody.innerHTML = '<div class="list-message">No logs.</div>';
            return;
        }

        lBody.innerHTML = logs.map(l => {
            let colorClass = 'text-muted';
            if (l.level === 'ERROR') colorClass = 'text-red';
            else if (l.level === 'TRADE') colorClass = 'text-green';
            else if (l.level === 'WARNING') colorClass = 'text-orange';

            const iso = l.timestamp.endsWith('Z') ? l.timestamp : `${l.timestamp}Z`;
            const sessId = l.session_id ? `(${l.session_id.substring(0, 6)}) ` : '';

            return `<div class="log-line ${colorClass}">
                <span class="log-time">[${new Date(iso).toLocaleTimeString()}]</span>
                <span class="log-msg">${sessId}${escapeHtml(l.message)}</span>
            </div>`;
        }).join('');
    },

    renderActiveStrategies(strategies, loadSessionCallback, deleteSessionCallback, activeId = null) {
        const tbody = document.querySelector('.trade-table tbody');
        if (!tbody) return;

        if (strategies.length === 0) {
            tbody.innerHTML = '<tr><td colspan="6" class="empty">No active strategies. Start one from Backtest History.</td></tr>';
            return;
        }

        tbody.innerHTML = strategies.map(s => {
            const pnlClass = s.net_pnl >= 0 ? 'text-green' : 'text-red';

            // Use backend provided status if available, otherwise fallback (though we should enforce backend SSOT)
            let statusHtml = s.status_html || '<span class="text-muted">-</span>';

            const rowActive = activeId && activeId === s.id;
            return `
            <tr onclick="window.loadSession('${s.id}')" class="${rowActive ? 'active' : ''}">
                <td class="session-name">${escapeHtml(s.strategy_name)}</td>
                <td class="monospace text-bright">${this.formatCurrency(s.equity)}</td>
                <td class="monospace ${pnlClass}">
                    ${this.formatCurrency(s.net_pnl)} (${(s.net_pnl_pct * 100).toFixed(2)}%)
                </td>
                <td class="monospace">${(s.drawdown * 100).toFixed(2)}%</td>
                <td class="monospace">${statusHtml}</td>
                <td>
                    <button class="btn-xs" onclick="event.stopPropagation(); window.loadSession('${s.id}')">View</button>
                    <button class="btn-xs danger"
                        onclick="event.stopPropagation(); window.deleteSession('${s.id}')">Stop</button>
                </td>
            </tr>
            `;
        }).join('');
    },

    renderSidebarSessions(strategies, activeId = null) {
        const list = document.getElementById('session-list');
        if (strategies.length === 0) {
            list.innerHTML = '<p class="sidebar-empty">No active sessions.</p>';
            return;
        }

        list.innerHTML = strategies.map(s => `
            <div class="session-item ${s.id === activeId ? 'active' : ''}" data-id="${s.id}" onclick="loadSession('${s.id}')">
                <div class="session-main">
                    <div class="session-name">${escapeHtml(s.strategy_name)}</div>
                    <div class="session-meta">
                        <span>${this.formatCurrency(s.equity)}</span>
                        ${s.status_html}
                    </div>
                </div>
                <button type="button" class="item-close" aria-label="Stop and delete session"
                    onclick="event.stopPropagation(); deleteSession('${s.id}')"><svg class="icon icon-sm" aria-hidden="true"><use href="/static/icons.svg#close"></use></svg></button>
            </div>`).join('');
    },

    updateGlobalStats(summary, chartData, mode, timeRange) {
        if (!summary) return;

        const currentVal = summary.current_equity;
        const totalPnl = summary.total_pnl;
        const allTimeHigh = Math.max(
            mode === 'value' ? currentVal : totalPnl,
            ...(chartData || []).map(d => Number(mode === 'value' ? (d.total_equity || 0) : (d.total_pnl || 0)))
        );

        // Big Number
        if (mode === 'value') {
            document.getElementById('global-total-val').innerText = this.formatCurrency(currentVal);
        } else {
            document.getElementById('global-total-val').innerText = this.formatCurrency(totalPnl);
        }

        // Calculate Change (Frontend calculation for now, but could be moved to backend later)
        // We need chartData to calculate change over time
        let changeVal = 0;
        let changePct = 0;

        if (chartData && chartData.length > 0) {
            const now = new Date();
            let startTime;

            switch (timeRange) {
                case '1D': startTime = new Date(now - 24 * 60 * 60 * 1000); break;
                case '1W': startTime = new Date(now - 7 * 24 * 60 * 60 * 1000); break;
                case '1M': startTime = new Date(now - 30 * 24 * 60 * 60 * 1000); break;
                case '3M': startTime = new Date(now - 90 * 24 * 60 * 60 * 1000); break;
                case 'YTD': startTime = new Date(now.getFullYear(), 0, 1); break;
                default: startTime = new Date(0); // ALL
            }

            const startPoint = chartData.find(d => new Date(d.date) >= startTime);

            if (startPoint) {
                // Dönem içinde yatırılan para kazanç sayılmaz; değişim kâr/zarar üzerinden hesaplanır
                const startDeposits = startPoint.total_equity - startPoint.total_pnl;
                const added = Math.max(summary.net_deposits - startDeposits, 0);
                const capital = startPoint.total_equity + added;

                changeVal = totalPnl - startPoint.total_pnl;
                changePct = capital > 0 ? (changeVal / capital) * 100 : 0;
            }
        }

        const changeEl = document.getElementById('global-change-val');
        const pctEl = document.getElementById('global-change-pct');

        const sign = changeVal >= 0 ? '+' : '';
        const colorClass = changeVal >= 0 ? 'text-green' : 'text-red';

        changeEl.innerText = `${sign}${this.formatCurrency(changeVal)}`;
        changeEl.className = `monospace ${colorClass}`;

        pctEl.innerText = `(${sign}${changePct.toFixed(2)}%)`;
        pctEl.className = `monospace ${colorClass}`;

        const maxEl = document.getElementById('global-max-val');
        const maxLabel = document.getElementById('global-max-label');
        if (maxEl) {
            maxEl.innerText = this.formatCurrency(allTimeHigh);
        }
        if (maxLabel) {
            maxLabel.innerText = mode === 'value' ? 'All-Time High (Value)' : 'All-Time High (PnL)';
        }
    }
};
