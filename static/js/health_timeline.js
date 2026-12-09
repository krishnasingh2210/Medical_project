/**
 * MediNear AI 2.0 — Smart Health Timeline & Biomarker Comparator (health_timeline.js)
 * Manages chronological multi-source timeline filtering, vitals entry,
 * and multi-report comparative biomarker analysis with Chart.js visualization.
 */

document.addEventListener('DOMContentLoaded', () => {
  initHealthTimeline();
});

function initHealthTimeline() {
  const categoryFilters = document.querySelectorAll('.timeline-category-filter');
  const eventItems = document.querySelectorAll('.timeline-event-item');
  const btnLogVitals = document.getElementById('btnSubmitVitals');
  const vitalsForm = document.getElementById('logVitalsForm');
  const btnCompareReports = document.getElementById('btnRunReportComparison');
  const reportCheckboxes = document.querySelectorAll('.report-compare-select');
  const comparisonResultsCard = document.getElementById('comparisonResultsCard');
  const comparisonTableBody = document.getElementById('comparisonTableBody');
  const comparisonSummaryText = document.getElementById('comparisonSummaryText');
  let comparisonChartInstance = null;

  function getCsrfToken() {
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute('content') : '';
  }

  // Category Filtering
  categoryFilters.forEach(btn => {
    btn.addEventListener('click', () => {
      categoryFilters.forEach(b => b.classList.remove('active'));
      btn.classList.add('active');

      const cat = btn.dataset.category;
      eventItems.forEach(item => {
        if (cat === 'all' || item.dataset.category === cat) {
          item.classList.remove('d-none');
        } else {
          item.classList.add('d-none');
        }
      });
    });
  });

  // Log Vitals Form Submit
  if (vitalsForm) {
    vitalsForm.addEventListener('submit', async (e) => {
      e.preventDefault();

      const payload = {
        systolic_bp: parseFloat(document.getElementById('vitalSystolic')?.value) || null,
        diastolic_bp: parseFloat(document.getElementById('vitalDiastolic')?.value) || null,
        blood_sugar: parseFloat(document.getElementById('vitalSugar')?.value) || null,
        heart_rate: parseInt(document.getElementById('vitalHeartRate')?.value, 10) || null,
        oxygen_saturation: parseFloat(document.getElementById('vitalSpo2')?.value) || null,
        temperature: parseFloat(document.getElementById('vitalTemp')?.value) || null,
        weight_kg: parseFloat(document.getElementById('vitalWeight')?.value) || null,
        notes: document.getElementById('vitalNotes')?.value || ''
      };

      try {
        const res = await fetch('/api/health-vitals/log', {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': getCsrfToken()
          },
          body: JSON.stringify(payload)
        });

        const data = await res.json();
        if (res.ok && data.success) {
          if (typeof showToast === 'function') showToast('Health vitals recorded successfully!', 'success');
          setTimeout(() => window.location.reload(), 600);
        } else {
          if (typeof showToast === 'function') showToast(data.error || data.message || 'Failed to record vitals.', 'warning');
        }
      } catch (err) {
        console.error('Error logging vitals:', err);
        if (typeof showToast === 'function') showToast('Failed to connect to vitals service.', 'error');
      }
    });
  }

  // Multi-report Comparison Analyzer
  if (btnCompareReports) {
    btnCompareReports.addEventListener('click', async () => {
      const selectedIds = [];
      document.querySelectorAll('.report-compare-select:checked').forEach(cb => {
        selectedIds.push(cb.value);
      });

      if (selectedIds.length < 1) {
        if (typeof showToast === 'function') showToast('Please select at least 1 or 2 medical reports to compare.', 'warning');
        return;
      }

      btnCompareReports.disabled = true;
      btnCompareReports.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span> Analyzing Reports...';

      try {
        const res = await fetch(`/api/reports/compare?report_ids=${selectedIds.join(',')}`);
        const data = await res.json();

        btnCompareReports.disabled = false;
        btnCompareReports.innerHTML = '<i class="bi bi-graph-up-arrow me-1"></i> Compare Biomarkers';

        if (!res.ok || !data.success) {
          if (typeof showToast === 'function') showToast(data.error || data.message || 'Failed to run comparative analysis.', 'warning');
          return;
        }

        renderComparisonResults(data);

        if (comparisonResultsCard) {
          comparisonResultsCard.classList.remove('d-none');
          comparisonResultsCard.scrollIntoView({ behavior: 'smooth' });
        }

      } catch (err) {
        btnCompareReports.disabled = false;
        btnCompareReports.innerHTML = '<i class="bi bi-graph-up-arrow me-1"></i> Compare Biomarkers';
        console.error('Comparative analysis error:', err);
        if (typeof showToast === 'function') showToast('Error connecting to report analysis service.', 'error');
      }
    });
  }

  function renderComparisonResults(data) {
    if (comparisonSummaryText) {
      comparisonSummaryText.textContent = data.summary || 'Biomarker trajectory generated.';
    }

    if (comparisonTableBody) {
      comparisonTableBody.innerHTML = '';
      const biomarkers = data.biomarkers || [];

      if (biomarkers.length === 0) {
        comparisonTableBody.innerHTML = '<tr><td colspan="6" class="text-center text-muted">No overlapping quantitative biomarkers found.</td></tr>';
      } else {
        biomarkers.forEach(b => {
          let deltaClass = 'stable';
          let trendIcon = 'bi-dash';
          if (b.delta > 0) {
            deltaClass = b.status === 'High' ? 'up-bad' : 'good';
            trendIcon = 'bi-arrow-up-right';
          } else if (b.delta < 0) {
            deltaClass = b.status === 'Low' ? 'down-bad' : 'good';
            trendIcon = 'bi-arrow-down-right';
          }

          const tr = document.createElement('tr');
          tr.innerHTML = `
            <td><strong>${escapeHtml(b.name)}</strong></td>
            <td>${b.baseline_value !== null ? b.baseline_value : '—'} ${b.unit || ''}</td>
            <td><strong>${b.latest_value}</strong> ${b.unit || ''}</td>
            <td>
              <span class="delta-badge ${deltaClass}">
                <i class="bi ${trendIcon}"></i> ${b.delta > 0 ? '+' : ''}${b.delta} (${b.percent_change > 0 ? '+' : ''}${b.percent_change}%)
              </span>
            </td>
            <td><small class="text-muted">${b.reference_range || 'Normal'}</small></td>
            <td>
              <span class="badge ${b.status === 'Normal' ? 'bg-success' : 'bg-warning text-dark'}">${b.status}</span>
            </td>
          `;
          comparisonTableBody.appendChild(tr);
        });
      }
    }

    // Chart.js render
    renderComparisonChart(data.chart_data);
  }

  function renderComparisonChart(chartData) {
    const canvas = document.getElementById('biomarkerTrendChart');
    if (!canvas || !chartData || !window.Chart) return;

    if (comparisonChartInstance) {
      comparisonChartInstance.destroy();
    }

    const ctx = canvas.getContext('2d');
    comparisonChartInstance = new Chart(ctx, {
      type: 'line',
      data: {
        labels: chartData.labels || ['Baseline', 'Latest'],
        datasets: (chartData.datasets || []).map((ds, i) => {
          const colors = ['#0F766E', '#0284C7', '#DC2626', '#F59E0B', '#7C3AED'];
          const color = colors[i % colors.length];
          return {
            label: ds.label,
            data: ds.data,
            borderColor: color,
            backgroundColor: color,
            tension: 0.25,
            fill: false,
            pointRadius: 5
          };
        })
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { position: 'top' },
          tooltip: { mode: 'index', intersect: false }
        },
        scales: {
          y: { beginAtZero: false }
        }
      }
    });
  }

  function escapeHtml(str) {
    const p = document.createElement('p');
    p.appendChild(document.createTextNode(str));
    return p.innerHTML;
  }
}
