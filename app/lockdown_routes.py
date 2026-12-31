from flask import Blueprint, render_template, jsonify, request, redirect, url_for
from app.lockdown import lockdown_manager, lockdown_service
from .time_manager import set_manual_time, get_time_offset

lockdown_bp = Blueprint('lockdown', __name__, url_prefix='/lockdown')

@lockdown_bp.route('/')
def lockdown_index():
    data = lockdown_service.get_dashboard_initial_data()
    return render_template('lockdown.html', 
                           sessions=data['sessions'], 
                           recent_backtests=data['recent_backtests'], 
                           global_logs=data['global_logs'])

@lockdown_bp.route('/create', methods=['POST'])
def create_session():
    try:
        data = request.json
        result_id = data.get('result_id')
        initial_capital = float(data.get('initial_capital', 10000))
        
        session_id = lockdown_service.create_session_from_backtest(result_id, initial_capital)
        return jsonify({'status': 'success', 'session_id': session_id})
    except ValueError as e:
        return jsonify({'status': 'error', 'error': str(e)}), 404
    except Exception as e:
        return jsonify({'status': 'error', 'error': str(e)}), 500

@lockdown_bp.route('/check_active', methods=['POST'])
def check_active():
    sessions = lockdown_service.find_active_sessions(request.json.get('result_id'))
    return jsonify({'exists': bool(sessions), 'sessions': sessions})

@lockdown_bp.route('/<session_id>/summary')
def get_summary(session_id):
    data = lockdown_service.get_session_details(session_id)
    if not data:
        return jsonify({'error': 'Session not found'}), 404
    
    data['time_offset'] = get_time_offset()
    return jsonify(data)

@lockdown_bp.route('/global_chart')
def get_global_chart():
    return jsonify(lockdown_service.get_global_chart_data())

@lockdown_bp.route('/global_summary')
def get_global_summary():
    return jsonify(lockdown_service.get_global_summary())

@lockdown_bp.route('/global_logs')
def get_global_logs():
    return jsonify(lockdown_service.get_global_logs_data())

@lockdown_bp.route('/<session_id>/chart')
def get_chart(session_id):
    return jsonify(lockdown_service.get_session_chart_data(session_id))

@lockdown_bp.route('/<session_id>/trades')
def get_trades(session_id):
    return jsonify(lockdown_service.get_session_trades_data(session_id))

@lockdown_bp.route('/<session_id>/logs')
def get_logs(session_id):
    return jsonify(lockdown_service.get_session_logs_data(session_id))

@lockdown_bp.route('/<session_id>/sync', methods=['POST'])
def sync_session(session_id):
    lockdown_manager.trigger_update(session_id)
    return jsonify({'status': 'triggered'})

@lockdown_bp.route('/sync_all', methods=['POST'])
def sync_all_sessions():
    count = 0
    for session_id in list(lockdown_manager.engines.keys()):
        lockdown_manager.trigger_update(session_id)
        count += 1
    return jsonify({'status': 'triggered', 'count': count})

@lockdown_bp.route('/active_strategies')
def get_active_strategies_status():
    return jsonify(lockdown_service.get_active_strategies())

@lockdown_bp.route('/<session_id>/adjust', methods=['POST'])
def adjust_balance(session_id):
    try:
        amount = float(request.json.get('amount'))
        tx_type = request.json.get('type', 'DEPOSIT').upper()
        
        lockdown_service.adjust_session_balance(session_id, amount, tx_type)
        return jsonify({'status': 'success'})
    except ValueError as e:
        return jsonify({'status': 'error', 'message': str(e)}), 400
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500

@lockdown_bp.route('/<session_id>/trade', methods=['POST'])
def manual_trade(session_id):
    try:
        data = request.json
        action = data.get('action')
        amount = float(data.get('amount', 0))
        
        if session_id not in lockdown_manager.engines:
            lockdown_manager.add_session(session_id, initial=False)
            
        if session_id in lockdown_manager.engines:
            lockdown_manager.engines[session_id].execute_manual_trade(action, amount)
            return jsonify({'status': 'success'})
        return jsonify({'status': 'error', 'message': 'Session not active'}), 404
    except ValueError as e:
        return jsonify({'status': 'error', 'message': str(e)}), 400
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500

@lockdown_bp.route('/settings', methods=['GET', 'POST'])
def handle_settings():
    if request.method == 'POST':
        manual_time = request.json.get('manual_time')
        if manual_time:
            success, msg = set_manual_time(manual_time)
            return jsonify({'status': 'success' if success else 'error', 'message': msg, 'offset': msg if success else None})
    return jsonify({'offset': get_time_offset()})

@lockdown_bp.route('/delete/<session_id>', methods=['POST'])
def delete_session(session_id):
    lockdown_service.delete_session_data(session_id)
    return jsonify({'status': 'success'})

@lockdown_bp.route('/delete_backtest/<result_id>', methods=['POST'])
def delete_backtest(result_id):
    lockdown_service.delete_backtest(result_id)
    return jsonify({'status': 'success'})

