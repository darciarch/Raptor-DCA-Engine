// charts.js - Handles Plotly Charts

export const Charts = {
    renderSessionChart(snapshots, trades, fallback, containerId = 'lockdown-chart') {
        const chartDiv = document.getElementById(containerId);
        if (!window.Plotly || !chartDiv) return;

        if (!snapshots || snapshots.length === 0) {
            snapshots = [{
                date: new Date().toISOString(),
                equity: (fallback.current_capital || 0) + (fallback.holdings_val || 0),
                cash: fallback.current_capital || 0
            }];
        }

        const dates = snapshots.map(s => s.date);
        const equityData = snapshots.map(s => s.equity);

        const layout = {
            paper_bgcolor: 'rgba(0,0,0,0)',
            plot_bgcolor: 'rgba(0,0,0,0)',
            font: { family: 'JetBrains Mono, monospace', color: '#888' },
            margin: { t: 50, r: 20, b: 40, l: 60 },
            xaxis: {
                type: 'date',
                gridcolor: '#222',
                showgrid: true,
                zeroline: false,
                rangeselector: {
                    buttons: [
                        { count: 1, label: '1M', step: 'month', stepmode: 'backward' },
                        { count: 6, label: '6M', step: 'month', stepmode: 'backward' },
                        { count: 1, label: 'YTD', step: 'year', stepmode: 'todate' },
                        { count: 1, label: '1Y', step: 'year', stepmode: 'backward' },
                        { step: 'all' }
                    ],
                    font: { size: 10, color: '#eee' },
                    bgcolor: '#333',
                    activecolor: '#10b981'
                }
            },
            yaxis: { gridcolor: '#222', tickprefix: '$', zeroline: false },
            showlegend: true,
            legend: { x: 0, y: 1, orientation: 'h', font: { color: '#eee' } },
            autosize: true,
            hovermode: 'x unified',
            uirevision: 'lockdown-chart'
        };

        const traceEquity = {
            x: dates,
            y: equityData,
            mode: 'lines',
            name: 'Equity',
            line: { color: '#00ff88', width: 2 },
            fill: 'tozeroy',
            fillcolor: 'rgba(0, 255, 136, 0.05)'
        };

        // Trades
        const buyTrades = trades.filter(t => t.type === 'BUY');
        const sellTrades = trades.filter(t => t.type === 'SELL');

        const getEquityAtDate = (dateStr) => {
            const tTime = new Date(dateStr).getTime();
            const closest = snapshots.reduce((prev, curr) => {
                return Math.abs(new Date(curr.date).getTime() - tTime) < Math.abs(new Date(prev.date).getTime() - tTime) ? curr : prev;
            });
            return closest ? closest.equity : 0;
        };

        const traceBuys = {
            x: buyTrades.map(t => t.timestamp),
            y: buyTrades.map(t => getEquityAtDate(t.timestamp)),
            mode: 'markers',
            name: 'Buy',
            marker: { symbol: 'triangle-up', size: 10, color: '#00ff88', line: { width: 1, color: '#000' } },
            type: 'scatter',
            hoverinfo: 'text',
            text: buyTrades.map(t => `BUY ${t.ticker}<br>Price: ${t.price}`)
        };

        const traceSells = {
            x: sellTrades.map(t => t.timestamp),
            y: sellTrades.map(t => getEquityAtDate(t.timestamp)),
            mode: 'markers',
            name: 'Sell',
            marker: { symbol: 'triangle-down', size: 10, color: '#ff4444', line: { width: 1, color: '#000' } },
            type: 'scatter',
            hoverinfo: 'text',
            text: sellTrades.map(t => `SELL ${t.ticker}<br>Price: ${t.price}`)
        };

        Plotly.react(containerId, [traceEquity, traceBuys, traceSells], layout, {
            responsive: true,
            displayModeBar: true,
            modeBarButtonsToRemove: ['lasso2d', 'select2d'],
            displaylogo: false
        });

        chartDiv.__snapshotsCache = snapshots;
    },

    renderGlobalChart(data, mode, timeRange, containerId = 'global-chart') {
        const chartDiv = document.getElementById(containerId);
        if (!chartDiv || !window.Plotly) return;

        // Filter data based on timeRange
        let filteredData = data;
        if (timeRange !== 'ALL') {
            const now = new Date();
            let startTime;
            switch (timeRange) {
                case '1D': startTime = new Date(now - 24 * 60 * 60 * 1000); break;
                case '1W': startTime = new Date(now - 7 * 24 * 60 * 60 * 1000); break;
                case '1M': startTime = new Date(now - 30 * 24 * 60 * 60 * 1000); break;
                case '3M': startTime = new Date(now - 90 * 24 * 60 * 60 * 1000); break;
                case 'YTD': startTime = new Date(now.getFullYear(), 0, 1); break;
                default: startTime = new Date(0);
            }
            filteredData = data.filter(d => new Date(d.date) >= startTime);
        }

        if (!filteredData || filteredData.length === 0) {
            chartDiv.innerHTML = '<div style="text-align:center; padding:50px; color:#666;">No data for this range</div>';
            return;
        }

        const dates = filteredData.map(d => d.date);
        const values = filteredData.map(d => mode === 'value' ? d.total_equity : d.total_pnl);
        const color = mode === 'value' ? '#3b82f6' : '#10b981';

        const trace = {
            x: dates,
            y: values,
            mode: 'lines',
            name: mode === 'value' ? 'Total Value' : 'Total PnL',
            line: { color: color, width: 2 },
            fill: 'tozeroy',
            fillcolor: color + '10'
        };

        const layout = {
            paper_bgcolor: 'rgba(0,0,0,0)',
            plot_bgcolor: 'rgba(0,0,0,0)',
            font: { family: 'JetBrains Mono, monospace', color: '#888' },
            margin: { t: 20, r: 20, b: 40, l: 60 },
            xaxis: { gridcolor: '#222', showgrid: true },
            yaxis: { gridcolor: '#222', tickprefix: '$' },
            showlegend: false,
            hovermode: 'x unified',
            dragmode: 'pan'
        };

        const config = {
            responsive: true,
            displayModeBar: true,
            modeBarButtonsToRemove: ['lasso2d', 'select2d'],
            displaylogo: false,
            scrollZoom: true
        };

        layout.uirevision = 'global-chart';
        Plotly.react(containerId, [trace], layout, config);
    }
};
