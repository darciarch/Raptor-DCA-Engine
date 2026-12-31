// charts.js - Handles Plotly Charts

// Renkler theme.css içindeki değişkenlerden okunur
const cssVar = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

const baseLayout = () => ({
    paper_bgcolor: 'rgba(0,0,0,0)',
    plot_bgcolor: 'rgba(0,0,0,0)',
    font: { family: 'Inter, system-ui, sans-serif', size: 12, color: cssVar('--text-secondary') },
    hoverlabel: {
        bgcolor: cssVar('--surface-3'),
        bordercolor: cssVar('--border-strong'),
        font: { color: cssVar('--text') }
    },
    modebar: { bgcolor: 'rgba(0,0,0,0)', color: cssVar('--text-muted'), activecolor: cssVar('--text') },
    hovermode: 'x unified'
});

// Görünmez çentikler tarih etiketlerini aşağı iter; "$0" ile çakışmazlar
const dateTicks = { ticks: 'outside', ticklen: 8, tickcolor: 'rgba(0,0,0,0)', automargin: true };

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

        const isNarrow = chartDiv.clientWidth < 520; // Dar ekranda açıklamalar grafiğin altına iner
        const dates = snapshots.map(s => s.date);
        const equityData = snapshots.map(s => s.equity);

        const layout = {
            ...baseLayout(),
            margin: { t: 40, r: 16, b: isNarrow ? 64 : 32, l: 60 },
            xaxis: {
                ...dateTicks,
                type: 'date',
                gridcolor: cssVar('--chart-grid'),
                showgrid: true,
                zeroline: false,
                rangeselector: {
                    buttons: [
                        { count: 1, label: '1M', step: 'month', stepmode: 'backward' },
                        { count: 6, label: '6M', step: 'month', stepmode: 'backward' },
                        { count: 1, label: 'YTD', step: 'year', stepmode: 'todate' },
                        { count: 1, label: '1Y', step: 'year', stepmode: 'backward' },
                        { step: 'all', label: 'ALL' }
                    ],
                    font: { size: 12, color: cssVar('--text') },
                    bgcolor: cssVar('--surface-2'),
                    activecolor: '#1d5a42',
                    x: 0,
                    y: 1.02,
                    yanchor: 'bottom'
                }
            },
            yaxis: { gridcolor: cssVar('--chart-grid'), tickprefix: '$', hoverformat: ',.2f', zeroline: false },
            showlegend: true,
            legend: isNarrow
                ? { x: 0, y: -0.14, yanchor: 'top', orientation: 'h' }
                : { x: 1, xanchor: 'right', y: 1.02, yanchor: 'bottom', orientation: 'h' },
            autosize: true,
            uirevision: 'lockdown-chart'
        };

        const traceEquity = {
            x: dates,
            y: equityData,
            mode: 'lines',
            name: 'Equity',
            line: { color: cssVar('--chart-up'), width: 2 },
            fill: 'tozeroy',
            fillcolor: cssVar('--chart-up') + '14'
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
            marker: { symbol: 'triangle-up', size: 11, color: cssVar('--chart-up'), line: { width: 2, color: cssVar('--surface') } },
            type: 'scatter',
            hoverinfo: 'text',
            text: buyTrades.map(t => `BUY ${t.ticker}<br>Price: ${t.price}`)
        };

        const traceSells = {
            x: sellTrades.map(t => t.timestamp),
            y: sellTrades.map(t => getEquityAtDate(t.timestamp)),
            mode: 'markers',
            name: 'Sell',
            marker: { symbol: 'triangle-down', size: 11, color: cssVar('--chart-down'), line: { width: 2, color: cssVar('--surface') } },
            type: 'scatter',
            hoverinfo: 'text',
            text: sellTrades.map(t => `SELL ${t.ticker}<br>Price: ${t.price}`)
        };

        Plotly.react(containerId, [traceEquity, traceBuys, traceSells], layout, {
            responsive: true,
            displayModeBar: 'hover',
            modeBarButtonsToRemove: ['lasso2d', 'select2d'],
            displaylogo: false
        });

        chartDiv.__snapshotsCache = snapshots;
    },

    renderGlobalChart(data, mode, timeRange, containerId = 'global-chart') {
        const chartDiv = document.getElementById(containerId);
        if (!chartDiv || !window.Plotly) return;
        if (chartDiv.offsetParent === null) return; // Gizliyken çizilirse genişliği yanlış kalır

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
            Plotly.purge(chartDiv);
            chartDiv.innerHTML = '<div class="list-message">No data for this range</div>';
            return;
        }
        chartDiv.querySelector('.list-message')?.remove();

        const dates = filteredData.map(d => d.date);
        const values = filteredData.map(d => mode === 'value' ? d.total_equity : d.total_pnl);
        const color = cssVar(mode === 'value' ? '--chart-value' : '--chart-up');

        const trace = {
            x: dates,
            y: values,
            mode: 'lines',
            name: mode === 'value' ? 'Total Value' : 'Total PnL',
            line: { color: color, width: 2 },
            fill: 'tozeroy',
            fillcolor: color + '14'
        };

        const layout = {
            ...baseLayout(),
            margin: { t: 12, r: 16, b: 32, l: 60 },
            xaxis: { ...dateTicks, gridcolor: cssVar('--chart-grid'), showgrid: true },
            yaxis: { gridcolor: cssVar('--chart-grid'), zerolinecolor: cssVar('--border-strong'), tickprefix: '$', hoverformat: ',.2f' },
            showlegend: false,
            dragmode: 'pan'
        };

        const config = {
            responsive: true,
            displayModeBar: 'hover',
            modeBarButtonsToRemove: ['lasso2d', 'select2d'],
            displaylogo: false,
            scrollZoom: true
        };

        layout.uirevision = 'global-chart';
        Plotly.react(containerId, [trace], layout, config);
    }
};
