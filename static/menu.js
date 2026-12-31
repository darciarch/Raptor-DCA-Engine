// menu.js - Düğmeden açılan küçük pencereler (.menu) dışarı tıklayınca,
// Escape tuşuyla ya da bir seçenek seçilince kapanır

// Grafikler tıklamayı durdurduğu için olay en baştan (capture) dinlenir
document.addEventListener('pointerdown', (event) => {
    document.querySelectorAll('.menu[open]').forEach(menu => {
        if (!menu.contains(event.target)) menu.open = false;
    });
}, true);

document.addEventListener('keydown', (event) => {
    if (event.key !== 'Escape') return;
    document.querySelectorAll('.menu[open]').forEach(menu => {
        menu.open = false;
        menu.querySelector('summary').focus();
    });
});

document.addEventListener('click', (event) => {
    const item = event.target.closest('.menu-item');
    if (item) item.closest('.menu').open = false;
});
