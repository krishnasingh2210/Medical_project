/**
 * MediNear AI 2.0 — AI Prescription Scanner (prescription_scanner.js)
 * Manages OCR file dropzone, image preview, editable medicine cards,
 * uncertainty warning flags, and 1-click sync to Medicine Reminder schedules.
 */

document.addEventListener('DOMContentLoaded', () => {
  initPrescriptionScanner();
});

function initPrescriptionScanner() {
  const dropzone = document.getElementById('scannerDropzone');
  const fileInput = document.getElementById('prescriptionFileInput');
  const previewBox = document.getElementById('scannerPreviewBox');
  const previewImg = document.getElementById('scannerPreviewImg');
  const previewDocName = document.getElementById('previewDocName');
  const btnScan = document.getElementById('btnStartScan');
  const scanProgress = document.getElementById('scanProgressBar');
  const resultsCard = document.getElementById('extractedResultsCard');
  const itemsContainer = document.getElementById('extractedMedicinesList');
  const confirmCheckbox = document.getElementById('confirmPrescriptionCheck');
  const btnSyncReminders = document.getElementById('btnSyncReminders');
  const btnPrintSummary = document.getElementById('btnPrintPrescriptionSummary');
  const btnAddNewItem = document.getElementById('btnAddNewMedItem');

  let currentFile = null;
  let currentPrescriptionId = null;

  function getCsrfToken() {
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute('content') : '';
  }

  // Setup drag and drop
  if (dropzone && fileInput) {
    dropzone.addEventListener('click', () => fileInput.click());

    dropzone.addEventListener('dragover', (e) => {
      e.preventDefault();
      dropzone.classList.add('dragover');
    });

    dropzone.addEventListener('dragleave', () => {
      dropzone.classList.remove('dragover');
    });

    dropzone.addEventListener('drop', (e) => {
      e.preventDefault();
      dropzone.classList.remove('dragover');
      if (e.dataTransfer.files && e.dataTransfer.files.length > 0) {
        handleFileSelection(e.dataTransfer.files[0]);
      }
    });

    fileInput.addEventListener('change', (e) => {
      if (e.target.files && e.target.files.length > 0) {
        handleFileSelection(e.target.files[0]);
      }
    });
  }

  function handleFileSelection(file) {
    const validTypes = ['image/jpeg', 'image/png', 'image/jpg', 'image/webp', 'application/pdf'];
    if (!validTypes.includes(file.type) && !file.name.toLowerCase().endsWith('.pdf')) {
      if (typeof showToast === 'function') showToast('Please upload a valid image (PNG/JPG) or PDF prescription file.', 'warning');
      return;
    }

    if (file.size > 10 * 1024 * 1024) {
      if (typeof showToast === 'function') showToast('Prescription file size exceeds 10MB limit.', 'warning');
      return;
    }

    currentFile = file;
    if (previewDocName) previewDocName.textContent = `${file.name} (${(file.size / 1024).toFixed(1)} KB)`;

    if (file.type.startsWith('image/')) {
      const reader = new FileReader();
      reader.onload = (e) => {
        if (previewImg) {
          previewImg.src = e.target.result;
          previewImg.classList.remove('d-none');
        }
      };
      reader.readAsDataURL(file);
    } else {
      if (previewImg) previewImg.classList.add('d-none');
    }

    if (previewBox) previewBox.classList.remove('d-none');
    if (btnScan) btnScan.disabled = false;
  }

  // Handle scan trigger
  if (btnScan) {
    btnScan.addEventListener('click', async () => {
      if (!currentFile) return;

      btnScan.disabled = true;
      if (scanProgress) scanProgress.classList.remove('d-none');

      const formData = new FormData();
      formData.append('file', currentFile);

      try {
        const res = await fetch('/api/prescriptions/scan', {
          method: 'POST',
          headers: {
            'X-CSRFToken': getCsrfToken()
          },
          body: formData
        });

        const data = await res.json();
        if (scanProgress) scanProgress.classList.add('d-none');
        btnScan.disabled = false;

        if (!res.ok || !data.success) {
          if (typeof showToast === 'function') showToast(data.message || data.error || 'Failed to scan prescription.', 'warning');
          return;
        }

        currentPrescriptionId = data.prescription_id || (data.prescription && data.prescription.id);
        const rawTextEl = document.getElementById('rawOcrTextPreview');
        if (rawTextEl) {
          rawTextEl.textContent = data.raw_text || 'No readable OCR text found. Add medicines manually below.';
        }
        const uncTextEl = document.getElementById('ocrUncertaintyText');
        if (uncTextEl && data.uncertainty_warning) {
          uncTextEl.textContent = data.uncertainty_warning;
        }
        renderExtractedMedicines(data.prescription || {});

        if (resultsCard) {
          resultsCard.classList.remove('d-none');
          resultsCard.scrollIntoView({ behavior: 'smooth' });
        }

      } catch (err) {
        if (scanProgress) scanProgress.classList.add('d-none');
        btnScan.disabled = false;
        console.error('OCR scanning error:', err);
        if (typeof showToast === 'function') showToast('An error occurred during OCR analysis. Please try again.', 'error');
      }
    });
  }

  function renderExtractedMedicines(prescription) {
    if (!itemsContainer) return;
    itemsContainer.innerHTML = '';

    const items = prescription.items || prescription.medicines || [];
    if (items.length === 0) {
      itemsContainer.innerHTML = `
        <div class="alert alert-warning small">
          <i class="bi bi-exclamation-triangle-fill me-2"></i>
          <strong>Please verify the prescription with your doctor or pharmacist before creating a reminder.</strong><br>
          No medicines could be confidently identified from the image. Click <strong>"+ Add Medicine"</strong> above to enter confirmed details manually.
        </div>
      `;
    }

    items.forEach((item, index) => {
      const card = createMedicineCard(item, index);
      itemsContainer.appendChild(card);
    });

    if (confirmCheckbox) confirmCheckbox.checked = false;
    if (btnSyncReminders) btnSyncReminders.disabled = true;
  }

  function createMedicineCard(item, index) {
    const div = document.createElement('div');
    const isUncertain = Boolean(item.is_uncertain);
    div.className = `scanned-med-card mb-3 ${isUncertain ? 'uncertain' : ''}`;
    div.dataset.index = index;

    const durDays = item.duration_days || '';
    const isConfirmed = item.is_confirmed !== undefined ? Boolean(item.is_confirmed) : !isUncertain;

    div.innerHTML = `
      <div class="d-flex justify-content-between align-items-center mb-2 flex-wrap gap-2">
        <div class="d-flex align-items-center gap-2">
          <input class="form-check-input item-confirm-check" type="checkbox" id="confirm_item_${index}" ${isConfirmed ? 'checked' : ''} title="Confirm this medicine for reminder">
          <span class="badge bg-primary text-white rounded-circle" style="width: 24px; height: 24px; line-height: 18px;">${index + 1}</span>
          <span class="fw-bold text-dark item-title">${escapeHtml(item.medicine_name || 'Manual Entry')}</span>
          ${isUncertain ? '<span class="badge bg-warning text-dark"><i class="bi bi-exclamation-triangle"></i> Uncertain — Review & Check</span>' : '<span class="badge bg-success-subtle text-success"><i class="bi bi-check-circle"></i> Extracted</span>'}
        </div>
        <button type="button" class="btn btn-sm btn-outline-danger btn-remove-item" title="Remove"><i class="bi bi-trash"></i></button>
      </div>

      <div class="row g-2">
        <div class="col-md-4">
          <label class="form-label small text-muted mb-1">Medicine Name *</label>
          <input type="text" class="form-control form-control-sm med-name-input" value="${escapeHtml(item.medicine_name || '')}" placeholder="e.g. Paracetamol">
        </div>
        <div class="col-md-2 col-6">
          <label class="form-label small text-muted mb-1">Strength</label>
          <input type="text" class="form-control form-control-sm med-strength-input ${!item.strength && isUncertain ? 'border-warning' : ''}" value="${escapeHtml(item.strength || '')}" placeholder="e.g. 650mg">
        </div>
        <div class="col-md-2 col-6">
          <label class="form-label small text-muted mb-1">Dosage</label>
          <input type="text" class="form-control form-control-sm med-dosage-input ${!item.dosage && isUncertain ? 'border-warning' : ''}" value="${escapeHtml(item.dosage || '')}" placeholder="e.g. 1 tab">
        </div>
        <div class="col-md-2 col-6">
          <label class="form-label small text-muted mb-1">Frequency</label>
          <input type="text" class="form-control form-control-sm med-freq-input ${!item.frequency && isUncertain ? 'border-warning' : ''}" value="${escapeHtml(item.frequency || '')}" placeholder="Twice daily">
        </div>
        <div class="col-md-2 col-6">
          <label class="form-label small text-muted mb-1">Duration (Days)</label>
          <input type="number" min="1" max="180" class="form-control form-control-sm med-dur-input ${!durDays && isUncertain ? 'border-warning' : ''}" value="${durDays}" placeholder="5">
        </div>
        <div class="col-md-7 mt-2">
          <label class="form-label small text-muted mb-1">Reminder Times (Select &amp; Customize)</label>
          <div class="d-flex flex-wrap gap-2 pt-1 align-items-center">
            <div class="input-group input-group-sm" style="width: auto;">
              <div class="input-group-text">
                <input class="form-check-input mt-0 slot-morning" type="checkbox" id="morn_${index}" ${item.morning ? 'checked' : ''}>
                <label class="small ms-1 mb-0" for="morn_${index}">Morning</label>
              </div>
              <input type="time" class="form-control form-control-sm time-morning" value="${item.morning_time || '08:00'}" style="width: 95px;">
            </div>
            <div class="input-group input-group-sm" style="width: auto;">
              <div class="input-group-text">
                <input class="form-check-input mt-0 slot-afternoon" type="checkbox" id="aft_${index}" ${item.afternoon ? 'checked' : ''}>
                <label class="small ms-1 mb-0" for="aft_${index}">Afternoon</label>
              </div>
              <input type="time" class="form-control form-control-sm time-afternoon" value="${item.afternoon_time || '13:00'}" style="width: 95px;">
            </div>
            <div class="input-group input-group-sm" style="width: auto;">
              <div class="input-group-text">
                <input class="form-check-input mt-0 slot-night" type="checkbox" id="nit_${index}" ${item.night ? 'checked' : ''}>
                <label class="small ms-1 mb-0" for="nit_${index}">Night</label>
              </div>
              <input type="time" class="form-control form-control-sm time-night" value="${item.night_time || '20:30'}" style="width: 95px;">
            </div>
          </div>
        </div>
        <div class="col-md-2 mt-2">
          <label class="form-label small text-muted mb-1">Timing</label>
          <input type="text" class="form-control form-control-sm med-timing-input" value="${escapeHtml(item.timing || '')}" placeholder="After Food">
        </div>
        <div class="col-md-3 mt-2">
          <label class="form-label small text-muted mb-1">Instructions</label>
          <input type="text" class="form-control form-control-sm med-inst-input" value="${escapeHtml(item.instructions || '')}" placeholder="Take after meals">
        </div>
      </div>
    `;

    // Remove item listener
    const btnRemove = div.querySelector('.btn-remove-item');
    if (btnRemove) {
      btnRemove.addEventListener('click', () => {
        div.remove();
      });
    }

    return div;
  }

  // Add new manual item
  if (btnAddNewItem) {
    btnAddNewItem.addEventListener('click', () => {
      const currentCount = itemsContainer.querySelectorAll('.scanned-med-card').length;
      const newItem = {
        medicine_name: '',
        strength: '',
        dosage: '',
        frequency: 'Twice daily',
        duration_days: 5,
        timing: 'After Food',
        morning: true,
        afternoon: false,
        night: true,
        instructions: 'Take after meals',
        is_confirmed: true,
        is_uncertain: false
      };
      const card = createMedicineCard(newItem, currentCount);
      itemsContainer.appendChild(card);
    });
  }

  // Confirmation toggle
  if (confirmCheckbox && btnSyncReminders) {
    confirmCheckbox.addEventListener('change', () => {
      btnSyncReminders.disabled = !confirmCheckbox.checked;
    });
  }

  // Sync to Medicine Reminders
  if (btnSyncReminders) {
    btnSyncReminders.addEventListener('click', async () => {
      if (!currentPrescriptionId) return;

      const items = [];
      itemsContainer.querySelectorAll('.scanned-med-card').forEach(card => {
        const name = (card.querySelector('.med-name-input').value || '').trim();
        const itemConfirmed = card.querySelector('.item-confirm-check')?.checked;
        if (!name || !itemConfirmed) return;
        const rawDuration = (card.querySelector('.med-dur-input')?.value || '').trim();
        const parsedDuration = parseInt(rawDuration, 10);
        items.push({
          medicine_name: name,
          strength: (card.querySelector('.med-strength-input')?.value || '').trim(),
          dosage: (card.querySelector('.med-dosage-input')?.value || '').trim(),
          frequency: (card.querySelector('.med-freq-input')?.value || '').trim(),
          duration_days: Number.isFinite(parsedDuration) ? parsedDuration : null,
          timing: (card.querySelector('.med-timing-input')?.value || '').trim(),
          morning: card.querySelector('.slot-morning').checked,
          afternoon: card.querySelector('.slot-afternoon').checked,
          night: card.querySelector('.slot-night').checked,
          morning_time: card.querySelector('.time-morning')?.value || '08:00',
          afternoon_time: card.querySelector('.time-afternoon')?.value || '13:00',
          night_time: card.querySelector('.time-night')?.value || '20:30',
          instructions: (card.querySelector('.med-inst-input')?.value || '').trim() || 'As prescribed',
          is_confirmed: true
        });
      });

      if (items.length === 0) {
        if (typeof showToast === 'function') showToast('Please check and confirm at least one valid medicine before syncing to reminders.', 'warning');
        return;
      }

      btnSyncReminders.disabled = true;
      btnSyncReminders.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span> Syncing...';

      try {
        const res = await fetch(`/api/prescriptions/${currentPrescriptionId}/confirm-sync`, {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': getCsrfToken()
          },
          body: JSON.stringify({ items: items })
        });

        const data = await res.json();
        btnSyncReminders.disabled = false;
        btnSyncReminders.innerHTML = '<i class="bi bi-check2-all me-1"></i> Reminders Activated!';

        if (res.ok && data.success) {
          if (typeof showToast === 'function') showToast(`Successfully synced ${data.synced_count} medicine(s) to your Smart Medicine Tracker!`, 'success');
          setTimeout(() => { window.location.href = '/health-hub?tab=reminders'; }, 700);
        } else {
          if (typeof showToast === 'function') showToast(data.message || data.error || 'Failed to sync reminders.', 'warning');
        }

      } catch (err) {
        btnSyncReminders.disabled = false;
        btnSyncReminders.innerHTML = '<i class="bi bi-alarm me-1"></i> Sync to Medicine Reminders';
        console.error('Error syncing reminders:', err);
        if (typeof showToast === 'function') showToast('Failed to connect to reminder service.', 'error');
      }
    });
  }

  // Print Summary
  if (btnPrintSummary) {
    btnPrintSummary.addEventListener('click', () => {
      window.print();
    });
  }

  function escapeHtml(str) {
    const p = document.createElement('p');
    p.appendChild(document.createTextNode(str));
    return p.innerHTML;
  }
}
