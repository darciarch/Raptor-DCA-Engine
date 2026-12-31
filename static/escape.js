// escape.js - Strateji adı gibi serbest metinleri HTML içine güvenle yazar

function escapeHtml(text) {
    const entities = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
    return String(text ?? '').replace(/[&<>"']/g, char => entities[char]);
}
