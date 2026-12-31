// busy.js - Backtest çalışırken gösterilen bekleme ekranı

function showBusy() {
    let overlay = document.getElementById('busy-overlay');
    if (!overlay) {
        overlay = document.createElement('div');
        overlay.id = 'busy-overlay';
        overlay.className = 'busy';
        overlay.setAttribute('role', 'status');
        overlay.innerHTML = `
            <div class="busy-track"></div>
            <div class="busy-title">Running backtest</div>
            <div class="busy-text">Downloading price data and simulating the strategy.</div>`;
        document.body.appendChild(overlay);
    }
    overlay.classList.add('visible');
}

// Tarayıcının geri tuşuyla dönüldüğünde ekran takılı kalmasın
window.addEventListener('pageshow', () => {
    const overlay = document.getElementById('busy-overlay');
    if (overlay) overlay.classList.remove('visible');
});
