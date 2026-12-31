# -*- coding: utf-8 -*-
import pandas as pd
import numpy as np
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from typing import Dict, Any, List, Optional
from app.metrics import (
    calculate_metrics, calculate_investment_stats,
    adjusted_returns, drawdown_series, monthly_returns
)
import os
import webbrowser

# Grafik renkleri (static/theme.css içindeki --chart-* değerleriyle aynı)
CHART_UP = "#17b67c"
CHART_DOWN = "#c93a4c"
CHART_DOWN_FILL = "rgba(201, 58, 76, 0.14)"
CHART_REFERENCE = "#a3ada9"
CHART_SIMULATION = "rgba(163, 173, 169, 0.2)"  # fullscreen.html bu çizgileri "rgba" ile tanıyor
CHART_GRID = "rgba(255, 255, 255, 0.06)"
CHART_AXIS = "rgba(255, 255, 255, 0.16)"
CHART_TEXT = "#a3ada9"

# Kazanç/kayıp anlamı taşıyan metrikler; yalnızca bunlar yeşil/kırmızı gösterilir
SIGNED_METRICS = {"Total Return", "CAGR", "Max Drawdown", "Avg Drawdown", "Best Month", "Worst Month"}

def _axis_style(**overrides) -> Dict[str, Any]:
    """Tüm eksenlerin ortak görünümü."""
    return {
        "gridcolor": CHART_GRID,
        "zerolinecolor": CHART_AXIS,
        "tickfont": dict(size=12, color=CHART_TEXT),
        "fixedrange": False,
        **overrides
    }

def _layout_style(**overrides) -> Dict[str, Any]:
    """Tüm grafiklerin ortak görünümü."""
    return {
        "template": "plotly_dark",
        "paper_bgcolor": "rgba(0,0,0,0)",
        "plot_bgcolor": "rgba(0,0,0,0)",
        "font": dict(family="Inter, system-ui, sans-serif", size=12, color=CHART_TEXT),
        "hoverlabel": dict(bgcolor="#242a28", bordercolor=CHART_AXIS, font=dict(color="#e8edeb", size=12)),
        "modebar": dict(bgcolor="rgba(0,0,0,0)", color="#828d88", activecolor="#e8edeb"),
        "dragmode": "pan",
        "hovermode": "x unified",
        **overrides
    }

class Visualizer:
    def __init__(self, results_df: pd.DataFrame, stats: Dict[str, Any], metrics: Dict[str, Any] = None):
        self.df = results_df
        self.stats = stats
        # We will recalculate metrics dynamically for windows
        self.metrics = metrics or {}

        returns = adjusted_returns(self.df["portfolio"], self.df["contributed"])
        self.df["port_dd"] = drawdown_series(returns)
        self.monthly_returns = monthly_returns(self.df["date"], returns)

    def _get_windowed_data(self, days: int) -> pd.DataFrame:
        if days == 0: # All time
            return self.df
        
        cutoff_date = self.df["date"].iloc[-1] - pd.Timedelta(days=days)
        return self.df[self.df["date"] > cutoff_date].copy()

    def _format_val(self, key, val):
        if isinstance(val, str): return val
        if "Ratio" in key or "Factor" in key: return f"{val:.2f}"
        if "Amount" in key: return f"${val:,.2f}"
        if "Frequency" in key: return f"{val:.1f} days"
        if "Return" in key or "CAGR" in key or "Drawdown" in key or "Vol" in key or "Rate" in key or "Month" in key:
            return f"{val*100:.2f}%"
        return f"{val:.2f}"

    def plot_equity_curve(self, title: str = "Backtest Results", mc_results: Optional[List[pd.DataFrame]] = None, custom_window: Optional[Dict[str, str]] = None):
        if self.df.empty:
            print("No data to plot.")
            return

        # --- Calculate Windowed Metrics ---
        windows = {
            "All Time": 0,
            "Last 1 Year": 365,
            "Last 6 Months": 180,
            "Last 1 Month": 30
        }
        
        # Add Custom Window if provided
        if custom_window:
            # custom_window = {"name": "Custom (2023)", "start_date": "2023-01-01"}
            # We need to handle this in _get_windowed_data or similar
            pass # Handled below
        
        report_data = {}
        
        for name, days in windows.items():
            sub_df = self._get_windowed_data(days)
            if sub_df.empty:
                continue
                
            m = calculate_metrics(sub_df)
            inv = calculate_investment_stats(sub_df)
            
            # Merge
            combined = {**m, **inv}
            report_data[name] = combined
            
        # Handle Custom Window separately
        if custom_window:
            try:
                start_date = pd.to_datetime(custom_window["start_date"])
                sub_df = self.df[self.df["date"] >= start_date].copy()
                if not sub_df.empty:
                    m = calculate_metrics(sub_df)
                    inv = calculate_investment_stats(sub_df)
                    report_data[custom_window["name"]] = {**m, **inv}
            except Exception as e:
                print(f"Could not calculate custom window: {e}")

        # --- Create Plotly Figure (Charts Only) ---
        fig = make_subplots(
            rows=3, cols=1,
            shared_xaxes=False,
            vertical_spacing=0.12, # Increased spacing
            row_heights=[0.5, 0.25, 0.25],
            subplot_titles=("Portfolio Value", "Drawdown", "Monthly Returns"),
            specs=[[{"type": "xy"}], [{"type": "xy"}], [{"type": "xy"}]]
        )

        # Portfolio & Invested
        fig.add_trace(go.Scattergl(
            x=self.df["date"], y=self.df["portfolio"],
            mode='lines', name='Portfolio',
            line=dict(color='#00ff88', width=2)
        ), row=1, col=1)
        
        fig.add_trace(go.Scattergl(
            x=self.df["date"], y=self.df["invested"],
            mode='lines', name='Invested',
            line=dict(color='#ffffff', width=1, dash='dash')
        ), row=1, col=1)
        
        # Drawdown
        if "port_dd" not in self.df.columns:
            self.df["port_dd"] = self.df["portfolio"] / self.df["portfolio"].cummax() - 1.0
        fig.add_trace(go.Scattergl(
            x=self.df["date"], y=self.df["port_dd"],
            mode='lines', name='Drawdown',
            line=dict(color='#ff3366', width=1),
            # fill='tozeroy' # Removed for performance (WebGL fill is heavy)
        ), row=2, col=1)

        # Monte Carlo (Background)
        if mc_results:
            # Limit to 20 lines for better performance
            for mc_df in mc_results[:20]:
                fig.add_trace(go.Scattergl(
                    x=mc_df["date"], y=mc_df["portfolio"],
                    mode='lines',
                    line=dict(color='rgba(255, 255, 255, 0.03)', width=1),
                    showlegend=False,
                    hoverinfo='skip'
                ), row=1, col=1)

        # Monthly Returns
        df_monthly = self.df.set_index("date").resample("ME").last().reset_index()
        monthly_ret = df_monthly.set_index("date")["portfolio"].pct_change().fillna(0)
        colors = ['#00ff88' if v > 0 else '#ff3366' for v in monthly_ret.values]
        fig.add_trace(go.Bar(
            x=monthly_ret.index, y=monthly_ret.values,
            name='Monthly Return',
            marker_color=colors
        ), row=3, col=1)

        # Layout Updates for Web View
        fig.update_layout(
            title=dict(
                text=f"<b>{title}</b>",
                y=0.98,
                x=0.5,
                xanchor='center',
                yanchor='top'
            ),
            template="plotly_dark",
            autosize=True, # Let it fill the container
            margin=dict(r=20, t=50, b=20, l=50),
            dragmode="pan",
            hovermode="x unified",
            legend=dict(
                orientation="h",
                yanchor="bottom",
                y=1.02,
                xanchor="right",
                x=1
            ),
            xaxis=dict(
                showticklabels=True,
                tickformat="%Y-%m-%d",
                showgrid=True,
                gridcolor='rgba(128, 128, 128, 0.2)',
                rangeselector=dict(
                    buttons=list([
                        dict(count=1, label="1D", step="day", stepmode="backward"),
                        dict(count=7, label="1W", step="day", stepmode="backward"),
                        dict(count=1, label="1M", step="month", stepmode="backward"),
                        dict(count=6, label="6M", step="month", stepmode="backward"),
                        dict(count=1, label="YTD", step="year", stepmode="todate"),
                        dict(count=1, label="1Y", step="year", stepmode="backward"),
                        dict(step="all", label="MAX")
                    ]),
                    bgcolor="#2d2d2d",
                    activecolor="#00ff88",
                    y=1.12 # Raise closer to top for better alignment
                )
            ),
            yaxis=dict(autorange=True, fixedrange=False),
            yaxis2=dict(autorange=True, fixedrange=False),
            yaxis3=dict(autorange=True, fixedrange=False, tickformat=".1%"),
            xaxis2=dict(showticklabels=True, tickformat="%Y-%m-%d", showgrid=True, gridcolor='rgba(128, 128, 128, 0.2)'),
            xaxis3=dict(showticklabels=True, tickformat="%Y-%m-%d", showgrid=True, gridcolor='rgba(128, 128, 128, 0.2)')
        )

        return fig

    def get_report_components(self, title: str, mc_results: Optional[List[pd.DataFrame]] = None):
        """
        Returns dictionary of components for the web report.
        """
        # 1. Calculate Windowed Metrics
        windows = {
            "All Time": 0,
            "Last 1 Year": 365,
            "Last 6 Months": 180,
            "Last 1 Month": 30
        }
        
        report_data = {}
        for name, days in windows.items():
            sub_df = self._get_windowed_data(days)
            if sub_df.empty: continue
            m = calculate_metrics(sub_df)
            inv = calculate_investment_stats(sub_df)
            report_data[name] = {**m, **inv}
            
        # 2. Generate Tables
        metrics_table = self._generate_metrics_table(report_data)
        mc_table = self._generate_mc_table(mc_results) if mc_results else "<p class='card-note'>No Monte Carlo ran.</p>"
        
        # 3. Generate Plot JSON (combined for fullscreen + individual for main page)
        fig = self._create_figure(title, mc_results)

        base_config = {
            'scrollZoom': False, # Disabled by default, enabled on click
            'displayModeBar': False, 
            'displaylogo': False,
            'responsive': True # Re-enable responsive
        }

        import json
        from plotly.utils import PlotlyJSONEncoder
        plot_json = json.dumps({
            "data": fig.data,
            "layout": fig.layout,
            "config": base_config
        }, cls=PlotlyJSONEncoder)

        indiv = self._build_individual_figs(mc_results, base_config)
        
        # 4. Raw Data for JS
        js_data = self.df[["date", "portfolio", "contributed", "bought"]].copy()
        js_data["date"] = js_data["date"].dt.strftime("%Y-%m-%d")
        json_data = js_data.to_json(orient="records")
        
        return {
            "metrics_table": metrics_table,
            "mc_table": mc_table,
            "plot_json": plot_json,
            "plot_portfolio_json": indiv["portfolio"],
            "plot_drawdown_json": indiv["drawdown"],
            "plot_returns_json": indiv["returns"],
            "json_data": json_data
        }

    def _create_figure(self, title, mc_results):
        # Extracted logic from plot_equity_curve to reuse
        fig = make_subplots(
            rows=3, cols=1,
            shared_xaxes=False,
            vertical_spacing=0.15, # Increased spacing
            row_heights=[0.5, 0.25, 0.25],
            subplot_titles=("Portfolio Value", "Drawdown", "Monthly Returns"),
            specs=[[{"type": "xy"}], [{"type": "xy"}], [{"type": "xy"}]]
        )

        # Portfolio & Money put in
        fig.add_trace(go.Scatter(
            x=self.df["date"], y=self.df["portfolio"],
            mode='lines', name='Portfolio',
            line=dict(color=CHART_UP, width=2)
        ), row=1, col=1)
        
        fig.add_trace(go.Scatter(
            x=self.df["date"], y=self.df["contributed"],
            mode='lines', name='Money put in',
            line=dict(color=CHART_REFERENCE, width=1.5, dash='dash')
        ), row=1, col=1)
        
        # Drawdown
        fig.add_trace(go.Scatter(
            x=self.df["date"], y=self.df["port_dd"],
            mode='lines', name='Drawdown',
            line=dict(color=CHART_DOWN, width=1.5),
            fill='tozeroy',
            fillcolor=CHART_DOWN_FILL
        ), row=2, col=1)

        # Monte Carlo (Background)
        if mc_results:
            for i, mc_df in enumerate(mc_results[:50]):
                fig.add_trace(go.Scatter(
                    x=mc_df["date"], y=mc_df["portfolio"],
                    mode='lines', name='Monte Carlo paths', legendgroup='mc',
                    line=dict(color=CHART_SIMULATION, width=1), zorder=-1,
                    showlegend=(i == 0),
                    hoverinfo='skip'
                ), row=1, col=1)

        # Monthly Returns
        monthly_ret = self.monthly_returns
        colors = [CHART_UP if v > 0 else CHART_DOWN for v in monthly_ret.values]
        fig.add_trace(go.Bar(
            x=monthly_ret.index, y=monthly_ret.values,
            name='Monthly Return',
            marker_color=colors
        ), row=3, col=1)
        
        # Layout Updates for Web View
        date_axis = _axis_style(showticklabels=True, showgrid=True, hoverformat="%Y-%m-%d")
        fig.update_layout(**_layout_style(
            # Title removed as per user request
            autosize=True, # Re-enable autosize
            height=500, # Explicit height to match CSS container
            margin=dict(r=10, t=30, b=10, l=50), # Further reduced margins
            legend=dict(orientation="h", yanchor="bottom", y=1.01, xanchor="right", x=1),
            xaxis=date_axis,
            xaxis2={**date_axis, "matches": "x"},
            xaxis3={**date_axis, "matches": "x"},
            yaxis=_axis_style(autorange=True, tickprefix="$", hoverformat=",.2f"),
            yaxis2=_axis_style(autorange=True, tickformat=".0%", hoverformat=".2%"),
            yaxis3=_axis_style(autorange=True, tickformat=".0%", hoverformat=".2%")
        ))

        return fig

    def plot_equity_curve(self, title: str = "Backtest Results", mc_results: Optional[List[pd.DataFrame]] = None, custom_window: Optional[Dict[str, str]] = None):
        # Legacy method support if needed, or just redirect
        pass

    def _build_individual_figs(self, mc_results, base_config):
        """
        Build three independent figures for portfolio, drawdown, and returns.
        """
        import json
        from plotly.utils import PlotlyJSONEncoder

        portfolio_fig = go.Figure()
        portfolio_fig.add_trace(go.Scatter(
            x=self.df["date"], y=self.df["portfolio"],
            mode='lines', name='Portfolio',
            line=dict(color=CHART_UP, width=2)
        ))
        portfolio_fig.add_trace(go.Scatter(
            x=self.df["date"], y=self.df["contributed"],
            mode='lines', name='Money put in',
            line=dict(color=CHART_REFERENCE, width=1.5, dash='dash')
        ))
        if mc_results:
            for i, mc_df in enumerate(mc_results[:20]):
                portfolio_fig.add_trace(go.Scatter(
                    x=mc_df["date"], y=mc_df["portfolio"],
                    mode='lines', name='Monte Carlo paths', legendgroup='mc',
                    line=dict(color=CHART_SIMULATION, width=1), zorder=-1,
                    showlegend=(i == 0),
                    hoverinfo='skip'
                ))
        date_axis = _axis_style(showticklabels=True, hoverformat="%Y-%m-%d")
        portfolio_fig.update_layout(**_layout_style(
            legend=dict(orientation="h", y=1.02, yanchor="bottom", x=1, xanchor="right"),
            yaxis=_axis_style(tickprefix="$", hoverformat=",.2f"),
            xaxis={
                **date_axis,
                "rangeselector": dict(
                    buttons=list([
                        dict(count=1, label="1D", step="day", stepmode="backward"),
                        dict(count=7, label="1W", step="day", stepmode="backward"),
                        dict(count=1, label="1M", step="month", stepmode="backward"),
                        dict(count=6, label="6M", step="month", stepmode="backward"),
                        dict(count=1, label="YTD", step="year", stepmode="todate"),
                        dict(count=1, label="1Y", step="year", stepmode="backward"),
                        dict(step="all", label="MAX")
                    ]),
                    bgcolor="#1b201e",
                    activecolor="#1d5a42",
                    y=1.02,
                    yanchor="bottom",
                    x=0,
                    font=dict(size=12, color="#e8edeb")
                )
            }
        ))

        drawdown_fig = go.Figure()
        drawdown_fig.add_trace(go.Scatter(
            x=self.df["date"], y=self.df["port_dd"],
            mode='lines', name='Drawdown',
            line=dict(color=CHART_DOWN, width=1.5),
            fill='tozeroy',
            fillcolor=CHART_DOWN_FILL
        ))
        drawdown_fig.update_layout(**_layout_style(
            showlegend=False,
            yaxis=_axis_style(tickformat=".0%", hoverformat=".2%"),
            xaxis=date_axis
        ))

        returns_fig = go.Figure()
        monthly_ret = self.monthly_returns
        colors = [CHART_UP if v > 0 else CHART_DOWN for v in monthly_ret.values]
        returns_fig.add_trace(go.Bar(
            x=monthly_ret.index, y=monthly_ret.values,
            name='Monthly Return',
            marker_color=colors
        ))
        returns_fig.update_layout(**_layout_style(
            showlegend=False,
            bargap=0.3,
            barcornerradius=3,
            yaxis=_axis_style(tickformat=".0%", hoverformat=".2%"),
            xaxis=date_axis
        ))

        def to_json(fig):
            return json.dumps({
                "data": fig.data,
                "layout": fig.layout,
                "config": base_config
            }, cls=PlotlyJSONEncoder)

        return {
            "portfolio": to_json(portfolio_fig),
            "drawdown": to_json(drawdown_fig),
            "returns": to_json(returns_fig)
        }

    def _generate_metrics_table(self, data: Dict[str, Dict[str, Any]]) -> str:
        # Get all metric names from the first period
        first_period = list(data.values())[0]
        metric_names = list(first_period.keys())
        
        html = "<table class='data-table'><thead><tr><th>Metric</th>"
        for period in data.keys():
            html += f"<th>{period}</th>"
        html += "</tr></thead><tbody>"
        
        for metric in metric_names:
            html += f"<tr><td class='metric-name'>{metric}</td>"
            for period in data.keys():
                val = data[period].get(metric, "-")
                formatted = self._format_val(metric, val)
                
                # Color coding
                cls = ""
                if metric in SIGNED_METRICS and "%" in formatted:
                    if "-" in formatted: cls = "negative"
                    elif formatted != "0.00%": cls = "positive"
                
                html += f"<td class='{cls}'>{formatted}</td>"
            html += "</tr>"
            
        html += "</tbody></table>"
        return html

    def _generate_mc_table(self, mc_results: List[pd.DataFrame]) -> str:
        if not mc_results:
            return "<p>No Monte Carlo data available.</p>"
            
        final_values = [df["portfolio"].iloc[-1] for df in mc_results]
        final_values = np.array(final_values)
        
        stats = {
            "Mean Final Value": np.mean(final_values),
            "Median Final Value": np.median(final_values),
            "Best Case (Max)": np.max(final_values),
            "Worst Case (Min)": np.min(final_values),
            "P90 (Conservative)": np.percentile(final_values, 10), # 90% chance to beat this
            "P10 (Optimistic)": np.percentile(final_values, 90)
        }
        
        html = "<table class='data-table'><thead><tr><th>Statistic</th><th>Value</th></tr></thead><tbody>"
        for k, v in stats.items():
            html += f"<tr><td class='metric-name'>{k}</td><td>${v:,.2f}</td></tr>"
        html += "</tbody></table>"
        return html
