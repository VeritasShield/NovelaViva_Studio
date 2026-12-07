/**
 * Dashboard Metrics Ribbon Renderer (ES Module).
 */

export function renderizarBarraMetricas(m) {
  const bar = document.getElementById("dashboard-metrics-bar");
  if (!bar || !m) return;
  bar.innerHTML = `
    <div class="metric-card">
      <span class="metric-icon">📚</span>
      <div class="metric-info">
        <span class="metric-value">${m.total_novelas ?? 0}</span>
        <span class="metric-label">Novelas</span>
      </div>
    </div>
    <div class="metric-card">
      <span class="metric-icon">📑</span>
      <div class="metric-info">
        <span class="metric-value">${m.total_capitulos_compilados ?? 0} / ${m.total_capitulos ?? 0}</span>
        <span class="metric-label">Capítulos Compilados</span>
      </div>
    </div>
    <div class="metric-card">
      <span class="metric-icon">👥</span>
      <div class="metric-info">
        <span class="metric-value">${m.total_personajes ?? 0}</span>
        <span class="metric-label">Personajes</span>
      </div>
    </div>
    <div class="metric-card">
      <span class="metric-icon">💾</span>
      <div class="metric-info">
        <span class="metric-value">${m.cache_fragmentos ?? 0}</span>
        <span class="metric-label">Caché (${m.cache_tamano_kb ?? 0} KB)</span>
      </div>
    </div>
  `;
}
