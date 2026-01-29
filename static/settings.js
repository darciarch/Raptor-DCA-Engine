// settings.js - Handles Settings and LocalStorage

const DEFAULT_SETTINGS = {
    syncMode: 'icon', // 'icon' or 'text'
    syncGlow: false,
    theme: 'dark'
};

export const Settings = {
    get() {
        const s = localStorage.getItem('lockdown_settings');
        return s ? { ...DEFAULT_SETTINGS, ...JSON.parse(s) } : DEFAULT_SETTINGS;
    },

    save(settings) {
        localStorage.setItem('lockdown_settings', JSON.stringify(settings));
    },

    openModal() {
        const modal = document.getElementById('settings-modal');
        if (modal) {
            modal.style.display = 'flex';
            const s = this.get();

            // Populate fields
            const modeSelect = document.getElementById('setting-sync-mode');
            if (modeSelect) modeSelect.value = s.syncMode;

            const glowCheck = document.getElementById('setting-sync-glow');
            if (glowCheck) glowCheck.checked = s.syncGlow;
        }
    },

    closeModal() {
        const modal = document.getElementById('settings-modal');
        if (modal) modal.style.display = 'none';
    },

    saveFromModal() {
        const modeSelect = document.getElementById('setting-sync-mode');
        const glowCheck = document.getElementById('setting-sync-glow');

        const newSettings = {
            ...this.get(),
            syncMode: modeSelect ? modeSelect.value : 'icon',
            syncGlow: glowCheck ? glowCheck.checked : false
        };

        this.save(newSettings);
        this.closeModal();
        return newSettings; // Return so UI can update immediately
    }
};
