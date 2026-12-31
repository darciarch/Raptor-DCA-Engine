import json
import threading
import pandas as pd
from datetime import datetime, timezone
import traceback

# --- App Imports ---
from app.repository import (
    save_session_state, log_event, record_trade, record_snapshot,
    get_session_config, get_session_state, get_all_session_ids,
    get_active_sessions_summary, get_active_strategies_details,
    get_all_sessions_ordered, get_recent_backtests, get_recent_logs,
    get_backtest_by_id, create_session, get_global_snapshots,
    get_session_snapshots, get_session_trades, get_session_logs,
    update_session_balance, delete_session, bulk_insert_snapshots,
    delete_backtest_by_id
)
from app.time_manager import get_corrected_now
from app.core import Strategy, Context, Portfolio, Indicators
from app.strategy_loader import load_strategy_class
from app.market_data import MarketDataFetcher
from app.services.backtest_service import update_history_file
from app.pnl_calculator import (
    calculate_holdings_value, calculate_equity, calculate_drawdown,
    calculate_max_drawdown, calculate_unrealized_pnl, calculate_net_pnl,
    calculate_net_pnl_pct, calculate_max_runup, calculate_trade_units,
    calculate_sell_revenue, calculate_basis_reduction, calculate_realized_pnl_change
)

# Scheduler Import
try:
    from apscheduler.schedulers.background import BackgroundScheduler
    HAS_SCHEDULER = True
except ImportError:
    HAS_SCHEDULER = False


def _to_iso_utc(ts):
    """Convert sqlite timestamps or datetime objects to ISO string with Z suffix."""
    if not ts:
        return None
    try:
        if isinstance(ts, str):
            # sqlite might return "YYYY-MM-DD HH:MM:SS"
            ts = datetime.fromisoformat(ts.replace('Z', ''))
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        return ts.astimezone(timezone.utc).isoformat().replace('+00:00', 'Z')
    except Exception:
        return str(ts)

_SESSION_LOCKS = {}
_SESSION_LOCKS_GUARD = threading.Lock()

def session_lock(session_id):
    """
    Oturum başına tek kilit. Otomatik güncelleme sürerken yapılan alım, satım
    veya para girişi, güncelleme eski durumu geri yazdığı için kaybolmasın.
    """
    with _SESSION_LOCKS_GUARD:
        return _SESSION_LOCKS.setdefault(session_id, threading.RLock())

def session_equity(cash, holdings, state):
    """Toplam değer: nakit + eldeki varlıkların son fiyatla değeri."""
    last_price = state.get('last_price') or 0.0
    return (cash or 0.0) + sum(units * last_price for units in holdings.values())


class LiveEngine:
    def __init__(self, session_id):
        self.session_id = session_id
        self._load_config()
        self.data_fetcher = MarketDataFetcher(session_id, self.config)
        
    def _load_config(self):
        row = get_session_config(self.session_id)
        if not row:
            raise ValueError(f"Session {self.session_id} not found")
        self.config = json.loads(row['config_json'])
        self.strategy_name = row['strategy_name']

    def _load_state(self):
        """Loads the current state from the DB (SSOT)."""
        row = get_session_state(self.session_id)
        
        if not row:
            return None, None, None, None
            
        state = json.loads(row['state_json']) if row['state_json'] else {}
        holdings = json.loads(row['holdings_json']) if row['holdings_json'] else {}
        current_capital = row['current_capital']
        
        StrategyClass = load_strategy_class(self.strategy_name)
        strategy = StrategyClass(self.config) if StrategyClass else None
        if strategy:
            # Hangi alımların yapıldığı gibi bilgiler önceki güncellemeden devam eder
            strategy.load_state(state.get('strategy_state', {}))
        
        return state, holdings, current_capital, strategy

    def update(self):
        """
        Main loop called by Scheduler.
        STATELESS EXECUTION:
        1. Load State from DB
        2. Fetch Data (Pipeline)
        3. Process
        4. Commit State to DB
        """
        with session_lock(self.session_id):
            self._run_update_cycle()

    def _run_update_cycle(self):
        # 1. Load State
        state, holdings, current_capital, strategy = self._load_state()
        if state is None:
            return # Session deleted?

        # Heartbeat
        save_session_state(self.session_id, state, last_heartbeat=get_corrected_now())
        
        if not strategy:
            return

        # --- Stage 4: SSOT Verification ---
        # Ensure net_deposits is set (Anchor for PnL)
        if state.get('net_deposits') is None:
            state['net_deposits'] = self.config.get('initial_capital', 10000)
        # ----------------------------------

        # 2. Data Pipeline (Stage 3: Fault Tolerance)
        # Fetch data first. If fails, exit early.
        try:
            df = self.data_fetcher.fetch_daily_candles(days=5)
        except Exception as e:
            log_event(self.session_id, f"Data Fetch Error: {e}", "WARNING")
            return

        if df is None or df.empty:
            log_event(self.session_id, "No data received, skipping update", "WARNING")
            return
        
        # 3. Process Daily Candle
        if df is not None and not df.empty:
            last_candle = df.iloc[-1]
            last_candle_date = last_candle['date'].to_pydatetime()
            
            last_processed_str = state.get('last_processed_date')
            if not last_processed_str or last_candle_date > pd.to_datetime(last_processed_str):
                log_event(self.session_id, f"New candle found: {last_candle_date}", "INFO")
                # Pass state explicitly
                state, holdings, current_capital = self._process_single_candle(
                    last_candle, df, state, holdings, current_capital, strategy
                )
        
        # 4. Process Realtime PnL
        # This updates state/holdings/capital in memory, then we save.
        state, holdings, current_capital = self._update_realtime_pnl(state, holdings, current_capital)

        # 5. Commit (Save State)
        save_session_state(self.session_id, state, current_capital, holdings, last_heartbeat=get_corrected_now())
        
        # 6. Cycle Log
        log_event(self.session_id, "Update Cycle Completed", "INFO")

    def _update_realtime_pnl(self, state, holdings, current_capital):
        current_price = self.data_fetcher.get_realtime_price()
        if current_price is None:
            return state, holdings, current_capital

        state['last_price'] = current_price
        ticker = self.config.get('ticker')
        holdings_val = calculate_holdings_value(holdings, current_price, ticker)
        equity = calculate_equity(current_capital, holdings_val)
        
        state = self._update_pnl_state(state, equity, holdings_val, current_capital)
        return state, holdings, current_capital

    def _process_single_candle(self, row, full_history, state, holdings, current_capital, strategy):
        try:
            current_date = row['date'].to_pydatetime()
            price = float(row['close'])
            ticker = self.config.get('ticker')

            # A. Portfolio Value
            holdings_val = calculate_holdings_value(holdings, price, ticker)
            equity = calculate_equity(current_capital, holdings_val)
            
            state = self._update_pnl_state(state, equity, holdings_val, current_capital)
            self._record_snapshot(current_date, equity, current_capital, holdings_val, state)

            # B. Context
            history_slice = full_history[full_history['date'] <= current_date]
            
            ctx = Context(
                date=current_date,
                price=price,
                fx_rate=1.0,
                drawdown=state.get('drawdown', 0),
                portfolio=Portfolio(
                    cash=current_capital, invested_usd=holdings_val,
                    cost_basis=state.get('cost_basis', 0.0), units=holdings.get(ticker, 0)
                ),
                I=Indicators(history_slice['close']),
                history=history_slice,
                state=state # Pass Persistent State
            )

            # C. Strategy
            actions = strategy.next(ctx)
            
            # D. Execute
            if actions:
                for index, action in enumerate(actions):
                    state, holdings, current_capital = self._execute_trade_safely(
                        action, index, price, current_date, state, holdings, current_capital
                    )
            
            # E. Update State Markers
            state['last_processed_date'] = current_date.isoformat()
            state['last_price'] = price
            state['strategy_state'] = strategy.dump_state()
            
            return state, holdings, current_capital
            
        except Exception as e:
            log_event(self.session_id, f"Candle Error ({current_date}): {e}", "ERROR")
            traceback.print_exc()
            return state, holdings, current_capital



    def _update_pnl_state(self, state, equity, holdings_val, current_capital):
        # Stage 4: SSOT - Calculate from history if possible, but for now use state
        net_deposits = state.get('net_deposits')
        if net_deposits is None:
            net_deposits = self.config.get('initial_capital', 10000)
            state['net_deposits'] = net_deposits
        
        # Initialize max_equity if missing
        max_equity = state.get('max_equity')
        if max_equity is None:
             max_equity = max(equity, net_deposits)
             state['max_equity'] = max_equity
             
        # Update max_equity if current equity is higher
        if equity > max_equity:
            max_equity = equity
            state['max_equity'] = max_equity
        
        # Drawdown Calculation
        dd = calculate_drawdown(max_equity, equity)
        state['drawdown'] = dd
        
        max_dd = state.get('max_drawdown', 0.0)
        state['max_drawdown'] = calculate_max_drawdown(dd, max_dd)
        
        cost_basis = state.get('cost_basis', 0.0)
        state['unrealized_pnl'] = calculate_unrealized_pnl(holdings_val, cost_basis)
        state['net_pnl'] = calculate_net_pnl(equity, net_deposits)
        state['net_pnl_pct'] = calculate_net_pnl_pct(equity, net_deposits)
        
        # Run-Up Calculation
        initial_capital = self.config.get('initial_capital', 10000)
        state['max_runup'] = calculate_max_runup(max_equity, net_deposits, initial_capital)
        
        return state

    def _record_snapshot(self, date, equity, cash, holdings_val, state):
        now = get_corrected_now()
        if date > now:
            snap_date = now.isoformat()
        else:
            snap_date = date.isoformat()
        
        record_snapshot(
            self.session_id, snap_date, equity, cash, holdings_val,
            drawdown=state.get('drawdown', 0),
            realized_pnl=state.get('realized_pnl', 0),
            unrealized_pnl=state.get('unrealized_pnl', 0),
            net_deposits=state.get('net_deposits', self.config.get('initial_capital', 10000))
        )

    def _execute_trade_safely(self, action, index, price, date, state, holdings, current_capital):
        act_type = action.get('type')
        amount_usd = float(action.get('amount', 0.0))
        ticker = self.config.get('ticker')
        
        # Aynı mum yeniden işlenirse yapılmış işlemler tekrarlanmaz.
        # Sıra numarası, aynı gün gelen birden fazla alımı birbirinden ayırır.
        candle_key = date.isoformat()
        trade_key = f"{candle_key}_{index}_{act_type}_{ticker}"
        done_keys = [k for k in state.get('trade_keys', []) if k.startswith(candle_key)]
        if trade_key in done_keys:
            return state, holdings, current_capital
            
        current_units = holdings.get(ticker, 0.0)
        
        if act_type == 'buy' and current_capital >= amount_usd:
            units = calculate_trade_units(amount_usd, price)
            current_capital -= amount_usd
            holdings[ticker] = current_units + units
            state['cost_basis'] = state.get('cost_basis', 0) + amount_usd
            
            record_trade(self.session_id, 'BUY', ticker, price, units, datetime.utcnow())
            log_event(self.session_id, f"BUY {units:.6f} {ticker} ($ {amount_usd:.0f})", "TRADE")
            
        elif act_type == 'buy':
            log_event(self.session_id, f"Buy skipped: ${amount_usd:.0f} needed, ${current_capital:.0f} cash left", "WARNING")
            
        elif act_type == 'sell':
            units_to_sell = calculate_trade_units(amount_usd, price)
            if current_units >= units_to_sell * 0.99: 
                real_sell = min(current_units, units_to_sell)
                revenue = calculate_sell_revenue(real_sell, price)
                
                pct_sold = real_sell / current_units if current_units > 0 else 0
                basis_reduction = calculate_basis_reduction(state.get('cost_basis', 0), pct_sold)
                state['cost_basis'] -= basis_reduction
                state['realized_pnl'] = state.get('realized_pnl', 0) + calculate_realized_pnl_change(revenue, basis_reduction)

                current_capital += revenue
                holdings[ticker] = current_units - real_sell
                
                record_trade(self.session_id, 'SELL', ticker, price, real_sell, datetime.utcnow())
                log_event(self.session_id, f"SELL {real_sell:.6f} {ticker} ($ {revenue:.0f})", "TRADE")
            else:
                 log_event(self.session_id, f"Sell fail: Not enough units", "WARNING")

        state['trade_keys'] = done_keys + [trade_key]
        return state, holdings, current_capital

    def execute_manual_trade(self, action_type, amount_usd):
        """
        Manually executes a trade (Buy/Sell) and updates state immediately.
        """
        with session_lock(self.session_id):
            return self._run_manual_trade(action_type, amount_usd)

    def _run_manual_trade(self, action_type, amount_usd):
        # 1. Load State
        state, holdings, current_capital, strategy = self._load_state()
        if state is None:
            raise ValueError("Session not found")

        # 2. Get Current Price
        current_price = self.data_fetcher.get_realtime_price()
        if current_price is None:
            # Fallback to last known price if realtime fails
            current_price = state.get('last_price')
            if not current_price:
                 raise ValueError("Cannot determine price for trade")

        # 3. Construct Action
        action = {'type': action_type.lower(), 'amount': amount_usd}
        date = get_corrected_now()

        # 4. Execute
        # We use a dummy trade key to ensure it always executes (manual override)
        # But _execute_trade_safely checks against last_trade_key.
        # We can bypass or just ensure key is unique.
        # Let's modify _execute_trade_safely slightly or just pass a unique date/key
        
        # Actually, let's just do the logic here to be safe and explicit
        ticker = self.config.get('ticker')
        current_units = holdings.get(ticker, 0.0)
        
        if action_type.lower() == 'buy':
            if current_capital < amount_usd:
                raise ValueError(f"Insufficient capital: ${current_capital:.2f} < ${amount_usd:.2f}")
                
            units = calculate_trade_units(amount_usd, current_price)
            current_capital -= amount_usd
            holdings[ticker] = current_units + units
            state['cost_basis'] = state.get('cost_basis', 0) + amount_usd
            
            record_trade(self.session_id, 'BUY', ticker, current_price, units, date)
            log_event(self.session_id, f"MANUAL BUY {units:.6f} {ticker} ($ {amount_usd:.0f})", "TRADE")
            
        elif action_type.lower() == 'sell':
            units_to_sell = calculate_trade_units(amount_usd, current_price)
            # Allow small tolerance
            if current_units < units_to_sell * 0.99:
                 raise ValueError(f"Insufficient holdings: {current_units:.6f} < {units_to_sell:.6f}")
            
            real_sell = min(current_units, units_to_sell)
            revenue = calculate_sell_revenue(real_sell, current_price)
            
            pct_sold = real_sell / current_units if current_units > 0 else 0
            basis_reduction = calculate_basis_reduction(state.get('cost_basis', 0), pct_sold)
            state['cost_basis'] -= basis_reduction
            state['realized_pnl'] = state.get('realized_pnl', 0) + calculate_realized_pnl_change(revenue, basis_reduction)

            current_capital += revenue
            holdings[ticker] = current_units - real_sell
            
            record_trade(self.session_id, 'SELL', ticker, current_price, real_sell, date)
            log_event(self.session_id, f"MANUAL SELL {real_sell:.6f} {ticker} ($ {revenue:.0f})", "TRADE")

        # 5. Update PnL & Save
        state['last_price'] = current_price
        holdings_val = calculate_holdings_value(holdings, current_price, ticker)
        equity = current_capital + holdings_val
        state = self._update_pnl_state(state, equity, holdings_val, current_capital)
        
        save_session_state(self.session_id, state, current_capital, holdings, last_heartbeat=get_corrected_now())
        
        # 6. Snapshot
        self._record_snapshot(date, equity, current_capital, holdings_val, state)
        
        return True

class LockdownManager:
    _instance = None
    
    def __new__(cls):
        if cls._instance is None:
            cls._instance = super(LockdownManager, cls).__new__(cls)
            cls._instance.scheduler = BackgroundScheduler() if HAS_SCHEDULER else None
            cls._instance.engines = {} 
        return cls._instance
        
    def start(self):
        if self.scheduler and not self.scheduler.running:
            self.scheduler.start()
            print("✅ Lockdown Scheduler Started")
            self.reload_sessions()
            
    def reload_sessions(self):
        session_ids = get_all_session_ids()
        for sid in session_ids:
            self.add_session(sid, initial=False)

    def add_session(self, session_id, initial=True):
        try:
            engine = LiveEngine(session_id)
            self.engines[session_id] = engine
            
            if self.scheduler:
                self.scheduler.add_job(
                    engine.update, 'interval', seconds=30, 
                    id=f"job_{session_id}", replace_existing=True,
                    max_instances=1, coalesce=True
                )
            
            if initial:
                engine.update()
        except Exception as e:
            print(f"Failed to add session {session_id}: {e}")
            
    def trigger_update(self, session_id):
        if session_id in self.engines:
            self.engines[session_id].update()
        else:
            self.add_session(session_id, initial=True)

class LockdownService:
    def __init__(self):
        self.manager = lockdown_manager

    def get_session_details(self, session_id):
        """
        Returns full session details including SSOT sync status.
        """
        row = get_session_state(session_id)
        if not row:
            return None
        
        state = json.loads(row['state_json']) if row['state_json'] else {}
        config = json.loads(row['config_json'])
        holdings = json.loads(row['holdings_json']) if row['holdings_json'] else {}
        
        # Check Stale Status
        last_heartbeat = row['last_heartbeat']
        now = get_corrected_now()
        now_utc = now.replace(tzinfo=timezone.utc)
        
        sync_status = 'offline'
        sync_text = 'Connection Lost'
        sync_class = 'text-red'
        
        if last_heartbeat:
            try:
                lh_dt = datetime.fromisoformat(str(last_heartbeat).replace('Z', ''))
                # Normalize to local time for display to avoid UTC offset confusion
                if lh_dt.tzinfo is None:
                    lh_dt = lh_dt.replace(tzinfo=timezone.utc)
                display_dt = lh_dt.astimezone()
                diff = (now_utc - lh_dt).total_seconds()
                
                if diff < 60:
                    sync_status = 'live'
                    sync_text = f"Last Update: {display_dt.strftime('%H:%M:%S')}"
                    sync_class = 'text-green'
                elif diff < 300:
                    sync_status = 'stale'
                    sync_text = f"Stale ({int(diff)}s)"
                    sync_class = 'text-orange'
                else:
                    sync_status = 'offline'
                    sync_text = 'Connection Lost'
                    sync_class = 'text-red'
            except:
                pass
        else:
            sync_status = 'waiting'
            sync_text = 'Waiting...'
            sync_class = 'text-muted'

        # Trigger update if stale and active
        if sync_status == 'stale' or (sync_status == 'waiting' and row['status'] == 'active'):
            self.manager.trigger_update(session_id)

        # Metrics
        net_deposits = state.get('net_deposits', config.get('initial_capital', 10000))
        if net_deposits == 0:
            net_deposits = 1.0
        
        return {
            'id': row['id'],
            'strategy_name': row['strategy_name'],
            'current_capital': row['current_capital'],
            'equity': session_equity(row['current_capital'], holdings, state),
            'holdings_json': row['holdings_json'],
            'last_updated': _to_iso_utc(row['last_heartbeat']), # Use heartbeat as main update time
            'last_price': state.get('last_price'),
            'last_heartbeat': _to_iso_utc(row['last_heartbeat']),
            'net_deposits': net_deposits,
            'drawdown': state.get('drawdown', 0.0),
            'max_drawdown': state.get('max_drawdown', 0.0),
            'initial_capital': config.get('initial_capital'),
            'time_offset': 0, # We can get this from time_manager if needed, but 0 is safe default
            'net_pnl': state.get('net_pnl', 0.0),
            'net_pnl_pct': state.get('net_pnl_pct', 0.0),
            'max_runup': state.get('max_runup', 0.0),
            
            # SSOT Fields
            'sync_status': sync_status,
            'sync_text': sync_text,
            'sync_class': sync_class
        }

    def get_global_summary(self):
        sessions = get_active_sessions_summary()
        
        current_equity = 0.0
        current_pnl = 0.0
        total_net_deposits = 0.0
        
        for sess in sessions:
            state = json.loads(sess['state_json']) if sess['state_json'] else {}
            config = json.loads(sess['config_json']) if sess['config_json'] else {}
            
            holdings = json.loads(sess['holdings_json']) if sess['holdings_json'] else {}
            equity = session_equity(sess['current_capital'], holdings, state)
            pnl = state.get('net_pnl', 0.0)
            net_deposits = state.get('net_deposits', config.get('initial_capital', 0.0))
            
            current_equity += equity
            current_pnl += pnl
            total_net_deposits += net_deposits

        return {
            'current_equity': current_equity,
            'total_pnl': current_pnl,
            'net_deposits': total_net_deposits
        }

    def get_active_strategies(self):
        sessions = get_active_strategies_details()
        
        result = []
        now = get_corrected_now()
        now_utc = now.replace(tzinfo=timezone.utc)
        
        for s in sessions:
            state = json.loads(s['state_json']) if s['state_json'] else {}
            holdings = json.loads(s['holdings_json']) if s['holdings_json'] else {}
            
            # Calculate Status HTML (SSOT)
            last_heartbeat = s['last_heartbeat']
            status_html = '<span class="text-muted">-</span>'
            
            if last_heartbeat:
                try:
                    lh_dt = datetime.fromisoformat(str(last_heartbeat).replace('Z', ''))
                    if lh_dt.tzinfo is None:
                        lh_dt = lh_dt.replace(tzinfo=timezone.utc)
                    diff = (now_utc - lh_dt).total_seconds()
                    
                    if diff < 60:
                        status_html = '<span class="text-green">● Live</span>'
                    elif diff < 300:
                        status_html = f'<span class="text-orange">Stale ({int(diff)}s)</span>'
                    else:
                        status_html = '<span class="text-red">Offline</span>'
                except:
                    pass

            result.append({
                'id': s['id'],
                'strategy_name': s['strategy_name'],
                'current_capital': s['current_capital'],
                'equity': session_equity(s['current_capital'], holdings, state),
                'net_pnl': state.get('net_pnl', 0.0),
                'net_pnl_pct': state.get('net_pnl_pct', 0.0),
                'drawdown': state.get('max_drawdown', state.get('drawdown', 0.0)),
                'last_heartbeat': s['last_heartbeat'],
                'status_html': status_html
            })
        return result

    def get_dashboard_initial_data(self):
        """
        Fetches initial data for the dashboard index page.
        """
        sessions = get_all_sessions_ordered()
        backtests = get_recent_backtests(limit=10)
        global_logs = get_recent_logs(limit=50)
        
        processed_backtests = []
        for b in backtests:
            try:
                cfg = json.loads(b['config_json'])
                if not b['strategy_name'] or b['strategy_name'] == 'Unknown': continue
                processed_backtests.append({
                    'id': b['id'],
                    'strategy_name': b['strategy_name'],
                    'ticker': cfg.get('ticker', 'Unknown')
                })
            except: pass

        processed_sessions = []
        for s in sessions:
            s_dict = dict(s)
            try:
                state = json.loads(s_dict.get('state_json') or "{}")
            except Exception:
                state = {}
            s_dict['net_pnl'] = state.get('net_pnl', 0.0)
            s_dict['net_pnl_pct'] = state.get('net_pnl_pct', 0.0)
            s_dict['drawdown'] = state.get('max_drawdown', state.get('drawdown', 0.0))
            holdings = json.loads(s_dict.get('holdings_json') or "{}")
            s_dict['equity'] = session_equity(s_dict.get('current_capital'), holdings, state)
            processed_sessions.append(s_dict)
        
        return {
            'sessions': processed_sessions,
            'recent_backtests': processed_backtests,
            'global_logs': [dict(l) for l in global_logs]
        }

    def create_session_from_backtest(self, result_id, initial_capital):
        import uuid
        
        row = get_backtest_by_id(result_id)
        if not row:
            raise ValueError("Backtest not found")
            
        config = json.loads(row['config_json'])
        strategy_name = row['strategy_name']
        session_id = str(uuid.uuid4())
        config['initial_capital'] = initial_capital
        
        create_session(session_id, strategy_name, config, initial_capital)
            
        self.manager.add_session(session_id)
        backfill_session_history(session_id, config)
        return session_id

    def find_active_sessions(self, result_id):
        """Bu backtest'in stratejisiyle hâlâ çalışan oturumlar."""
        row = get_backtest_by_id(result_id)
        if not row:
            return []
        return [
            {'id': s['id'], 'strategy_name': s['strategy_name']}
            for s in get_active_strategies_details()
            if s['strategy_name'] == row['strategy_name']
        ]

    def delete_backtest(self, result_id):
        """Backtest sonucunu geçmişten siler; kayıtlı ayar dosyasına dokunmaz."""
        row = get_backtest_by_id(result_id)
        if row:
            delete_backtest_by_id(result_id)
            update_history_file(json.loads(row['config_json']).get('custom_name'))

    def get_global_chart_data(self):
        rows = get_global_snapshots()
            
        if not rows: return []

        def parse_date(d_str):
            try: return datetime.fromisoformat(d_str.replace('Z', ''))
            except: return None

        now = get_corrected_now()
        buckets = {}
        
        for r in rows:
            dt = parse_date(r['date'])
            if not dt or dt > now: continue
            dt_hour = dt.replace(minute=0, second=0, microsecond=0)
            key = dt_hour.isoformat()
            if key not in buckets: buckets[key] = {}
            buckets[key][r['session_id']] = {'equity': r['equity'], 'net_deposits': r['net_deposits']}

        result = []
        session_data = {}  # Her oturumun bilinen son değeri
        for key in sorted(buckets.keys()):
            # O saatte kaydı olmayan oturumlar toplamdan düşmesin, son değeriyle kalsın
            session_data.update(buckets[key])
            total_equity = sum(d['equity'] for d in session_data.values())
            total_net_deposits = sum(d['net_deposits'] for d in session_data.values())
            result.append({
                'date': key,
                'total_equity': total_equity,
                'total_pnl': total_equity - total_net_deposits
            })
        return result

    def get_global_logs_data(self):
        logs = get_recent_logs(limit=50)
        result = []
        for l in logs:
            rec = dict(l)
            rec['timestamp'] = _to_iso_utc(rec.get('timestamp'))
            result.append(rec)
        return result

    def get_session_chart_data(self, session_id):
        rows = get_session_snapshots(session_id)
        
        now = get_corrected_now()
        sanitized = []
        for r in rows:
            try:
                d = datetime.fromisoformat(r['date'].replace('Z', ''))
                if d <= now:
                    rec = dict(r)
                    rec['date'] = _to_iso_utc(rec['date'])
                    sanitized.append(rec)
            except: pass
        return sanitized

    def get_session_trades_data(self, session_id):
        rows = get_session_trades(session_id)
        result = []
        for r in rows:
            rec = dict(r)
            rec['timestamp'] = _to_iso_utc(rec.get('timestamp'))
            result.append(rec)
        return result

    def get_session_logs_data(self, session_id):
        rows = get_session_logs(session_id, limit=100)
        result = []
        for r in rows:
            rec = dict(r)
            rec['timestamp'] = _to_iso_utc(rec.get('timestamp'))
            result.append(rec)
        return result

    def adjust_session_balance(self, session_id, amount, tx_type):
        with session_lock(session_id):
            self._apply_balance_change(session_id, amount, tx_type)

    def _apply_balance_change(self, session_id, amount, tx_type):
        # Normalize amount
        if tx_type == 'WITHDRAW': amount = -abs(amount)
        else: amount = abs(amount)
        
        row = get_session_state(session_id)
        if not row: raise ValueError("Session not found")

        current_capital = row['current_capital']
        new_capital = current_capital + amount
        if new_capital < 0:
            raise ValueError(f"Not enough cash: ${current_capital:,.2f} available")
        
        state = json.loads(row['state_json']) if row['state_json'] else {}
        config = json.loads(row['config_json'])
        holdings = json.loads(row['holdings_json']) if row['holdings_json'] else {}
        
        state['net_deposits'] = state.get('net_deposits', config.get('initial_capital', 0)) + amount
        equity = session_equity(new_capital, holdings, state)
        holdings_val = equity - new_capital
        
        # DD/RunUp logic
        current_dd = state.get('drawdown', 0.0)
        if current_dd < 1: state['max_equity'] = equity / (1.0 - current_dd)
        else: state['max_equity'] = equity
        
        current_runup = state.get('max_runup', 0.0)
        state['min_equity'] = equity / (1.0 + current_runup)

        update_session_balance(session_id, new_capital, json.dumps(state))

        log_event(session_id, f"Balance adjustment: ${amount}", "INFO")
        record_trade(session_id, tx_type, 'CASH', 1.0, abs(amount), get_corrected_now())
        record_snapshot(session_id, get_corrected_now().isoformat(), equity, new_capital, holdings_val, 
                        drawdown=state.get('drawdown', 0), realized_pnl=state.get('realized_pnl', 0), 
                        unrealized_pnl=state.get('unrealized_pnl', 0), net_deposits=state.get('net_deposits'))

    def delete_session_data(self, session_id):
        with session_lock(session_id):
            delete_session(session_id)
            
            if session_id in self.manager.engines:
                del self.manager.engines[session_id]
                if self.manager.scheduler:
                     try: self.manager.scheduler.remove_job(f"job_{session_id}")
                     except: pass

lockdown_manager = LockdownManager()
lockdown_service = LockdownService()

def backfill_session_history(session_id, config):
    try:
        print(f"[Lockdown] Backfilling {session_id}...")
        ticker = config.get('ticker', 'BTC-USD')
        # Simple backfill, no need for complex MarketDataFetcher here yet
        import yfinance as yf
        df = yf.download(ticker, period="6mo", interval="1d", progress=False)
        
        if df.empty: return
        
        if isinstance(df.columns, pd.MultiIndex): df.columns = df.columns.get_level_values(0)
        df = df.reset_index()
        df.columns = [c.lower() for c in df.columns]
        df = df.rename(columns={"index": "date", "adj close": "close"})
        
        capital = config.get("initial_capital", 10000.0)
        
        data_to_insert = []
        
        for _, row in df.iterrows():
            d_str = row['date'].isoformat()
            data_to_insert.append((
                session_id, d_str, capital, capital, 0, 0, 0, 0, capital
            ))
            
        bulk_insert_snapshots(data_to_insert)
    except Exception as e:
        print(f"Backfill failed: {e}")
