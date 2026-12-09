/**
 * MediNear AI 2.0 — Preventive Health & Wellness Dashboard (wellness.js)
 * Manages daily water tracking, sleep and step logging, dynamic 0-100 score,
 * and age/gender-appropriate preventive care checklist.
 */

document.addEventListener('DOMContentLoaded', () => {
  initWellnessDashboard();
});

function initWellnessDashboard() {
  const btnAddWater250 = document.getElementById('btnAddWater250');
  const btnAddWater500 = document.getElementById('btnAddWater500');
  const waterFill = document.getElementById('wellnessWaterFill');
  const waterText = document.getElementById('wellnessWaterAmount');
  const sleepInput = document.getElementById('wellnessSleepInput');
  const activityInput = document.getElementById('wellnessActivityInput');
  const stepsInput = document.getElementById('wellnessStepsInput');
  const btnSaveLifestyle = document.getElementById('btnSaveLifestyle');
  const scoreNumber = document.getElementById('wellnessScoreNumber');
  const scoreCategory = document.getElementById('wellnessScoreCategory');
  const screeningButtons = document.querySelectorAll('.btn-complete-screening');

  function getCsrfToken() {
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute('content') : '';
  }

  // Hydration quick adds
  if (btnAddWater250) {
    btnAddWater250.addEventListener('click', () => addWater(250));
  }
  if (btnAddWater500) {
    btnAddWater500.addEventListener('click', () => addWater(500));
  }

  async function addWater(amountMl) {
    try {
      const currentWater = parseInt(waterText?.dataset.amount || '0', 10);
      const newWater = currentWater + amountMl;

      const res = await fetch('/api/wellness/update', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRFToken': getCsrfToken()
        },
        body: JSON.stringify({ water_ml: newWater })
      });

      const data = await res.json();
      if (data.success) {
        updateWellnessUI(data);
      }
    } catch (err) {
      console.error('Error updating water:', err);
    }
  }

  // Save Lifestyle metrics (Sleep & Activity)
  if (btnSaveLifestyle) {
    btnSaveLifestyle.addEventListener('click', async () => {
      const payload = {
        sleep_hours: parseFloat(sleepInput?.value) || 0,
        activity_minutes: parseInt(activityInput?.value, 10) || 0,
        steps_count: parseInt(stepsInput?.value, 10) || 0
      };

      btnSaveLifestyle.disabled = true;
      btnSaveLifestyle.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span> Saving...';

      try {
        const res = await fetch('/api/wellness/update', {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': getCsrfToken()
          },
          body: JSON.stringify(payload)
        });

        const data = await res.json();
        btnSaveLifestyle.disabled = false;
        btnSaveLifestyle.innerHTML = '<i class="bi bi-check-lg me-1"></i> Saved!';

        if (data.success) {
          updateWellnessUI(data);
          setTimeout(() => {
            btnSaveLifestyle.innerHTML = '<i class="bi bi-save me-1"></i> Save Wellness Metrics';
          }, 2000);
        }
      } catch (err) {
        btnSaveLifestyle.disabled = false;
        btnSaveLifestyle.innerHTML = '<i class="bi bi-save me-1"></i> Save Wellness Metrics';
        console.error('Error updating wellness metrics:', err);
      }
    });
  }

  function updateWellnessUI(data) {
    if (data.log) {
      const water = data.log.water_ml || 0;
      if (waterText) {
        waterText.dataset.amount = water;
        waterText.textContent = `${water} ml / 2000 ml`;
      }
      if (waterFill) {
        const pct = Math.min(100, Math.round((water / 2000) * 100));
        waterFill.style.height = `${pct}%`;
      }
    }

    if (data.score) {
      if (scoreNumber) scoreNumber.textContent = data.score.overall_score || 0;
      if (scoreCategory) {
        scoreCategory.textContent = data.score.category || 'Good';
        scoreCategory.className = `badge bg-${data.score.category_class || 'primary'} mt-1`;
      }
      const tipEl = document.getElementById('wellnessDynamicTip');
      if (tipEl && data.score.dynamic_tip) {
        tipEl.textContent = data.score.dynamic_tip;
      }
    }
  }

  // Preventative Screenings Complete Checkbox
  screeningButtons.forEach(btn => {
    btn.addEventListener('click', async () => {
      const screeningId = btn.dataset.id;
      if (!screeningId) return;

      btn.disabled = true;
      try {
        const res = await fetch(`/api/wellness/screenings/${screeningId}/complete`, {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': getCsrfToken()
          }
        });

        const data = await res.json();
        if (data.success) {
          const itemCard = btn.closest('.screening-checklist-item');
          if (itemCard) {
            itemCard.classList.add('completed');
            btn.outerHTML = '<span class="badge bg-success"><i class="bi bi-check-circle-fill me-1"></i> Completed</span>';
          }
        } else {
          btn.disabled = false;
          if (typeof showToast === 'function') showToast(data.error || data.message || 'Failed to update screening.', 'warning');
        }
      } catch (err) {
        btn.disabled = false;
        console.error('Error completing screening:', err);
      }
    });
  });
}
