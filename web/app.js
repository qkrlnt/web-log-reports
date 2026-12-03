const form = document.querySelector('#period-form');
const fields = document.querySelector('#period-fields');
const startDate = document.querySelector('#start-date');
const endDate = document.querySelector('#end-date');
const reportButton = document.querySelector('#report-button');
const message = document.querySelector('#status');
const formatter = new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 2 });
const indicators = {
    requests: document.querySelector('#requests'),
    errors: document.querySelector('#errors'),
    error_rate_percent: document.querySelector('#error-rate'),
    bytes_sent: document.querySelector('#bytes-sent'),
};

let utcOffset;
let appliedQuery = null;

function showMessage(text, error = false) {
    message.textContent = text;
    message.dataset.error = String(error);
}

function showStats(stats) {
    for (const [key, element] of Object.entries(indicators)) {
        element.textContent = stats === null ? '—' : formatter.format(stats[key]);
    }
    if (stats !== null) indicators.error_rate_percent.textContent += ' %';
}

async function showPeriodStats() {
    if (startDate.valueAsNumber > endDate.valueAsNumber) {
        showMessage('Начало периода должно быть раньше конца или совпадать с ним.', true);
        return;
    }

    appliedQuery = null;
    reportButton.disabled = true;
    fields.disabled = true;
    showStats(null);
    showMessage('Обрабатываем записи за выбранный период…');
    const query = new URLSearchParams({
        start: `${startDate.value}${utcOffset}`,
        end: `${endDate.value}${utcOffset}`,
    });
    try {
        const response = await fetch(`/api/stats?${query}`, { cache: 'no-store' });
        if (!response.ok) throw new Error('Statistics request failed');

        const stats = await response.json();
        showStats(stats);
        showMessage(stats.requests === 0 ? 'За выбранный период записей нет.' : '');
        appliedQuery = query;
    } catch {
        showMessage('Не удалось получить сводку за выбранный период.', true);
    } finally {
        fields.disabled = false;
        reportButton.disabled = appliedQuery === null;
    }
}

form.addEventListener('input', () => {
    appliedQuery = null;
    reportButton.disabled = true;
    showStats(null);
    showMessage('Нажмите «Показать сводку», чтобы применить новый период.');
});

form.addEventListener('submit', (event) => {
    event.preventDefault();
    void showPeriodStats();
});

reportButton.addEventListener('click', async () => {
    fields.disabled = true;
    reportButton.disabled = true;
    showMessage('Формируем PDF…');
    try {
        const response = await fetch(`/api/report.pdf?${appliedQuery}`, { cache: 'no-store' });
        if (!response.ok) throw new Error('PDF generation failed');

        const url = URL.createObjectURL(await response.blob());
        const link = document.createElement('a');
        link.href = url;
        link.download = 'access-report.pdf';
        link.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
        showMessage('PDF готов к скачиванию.');
    } catch {
        showMessage('Не удалось сформировать PDF.', true);
    } finally {
        fields.disabled = false;
        reportButton.disabled = false;
    }
});

async function loadLogPeriod() {
    try {
        const response = await fetch('/api/log-period', { cache: 'no-store' });
        if (!response.ok) throw new Error('Log period request failed');

        const period = await response.json();
        if (!period.start) {
            showMessage('Ожидаем записи от Fluent Bit…');
            setTimeout(loadLogPeriod, 2000);
            return;
        }

        utcOffset = period.start.slice(-6);
        startDate.value = period.start.slice(0, -6);
        endDate.value = period.end.slice(0, -6);
        document.querySelector('#time-zone').textContent = `Время UTC${utcOffset}`;
        await showPeriodStats();
    } catch {
        showMessage('Не удалось загрузить период журнала. Обновите страницу.', true);
    }
}

void loadLogPeriod();
