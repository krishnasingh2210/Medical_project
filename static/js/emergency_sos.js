/**
 * MediNear AI 2.0 — Safety-First Emergency SOS & Contacts Controller (emergency_sos.js)
 * Features:
 * - Explicit user confirmation dialog (never auto-triggers without confirmation)
 * - Browser Geolocation with clear unavailable/denied messaging & OpenStreetMap link
 * - Saved Emergency Contacts display + Patient Dashboard CRUD manager
 * - Emergency Information Card, 112/108 tel links, WhatsApp & SMS share links
 * - Explicit DEMO MODE & Safety Disclaimers
 */

(function () {
  'use strict';

  function getCsrfToken() {
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute('content') : '';
  }

  function escapeHtml(str) {
    const p = document.createElement('p');
    p.appendChild(document.createTextNode(str || ''));
    return p.innerHTML;
  }

  function initEmergencySos() {
    const sosModalEl = document.getElementById('emergencySosModal');
    if (sosModalEl) {
      const confirmScreen = document.getElementById('sosCountdownScreen');
      const activeScreen = document.getElementById('sosActiveScreen');
      const btnCancel = document.getElementById('btnCancelSos');
      const btnConfirm = document.getElementById('btnConfirmSosNow');
      const triggerButtons = document.querySelectorAll('.trigger-sos-btn, #floatingSosBtn, #topBarSosBtn');

      triggerButtons.forEach(btn => {
        btn.addEventListener('click', (e) => {
          e.preventDefault();
          const modal = bootstrap.Modal.getOrCreateInstance(sosModalEl);
          modal.show();
        });
      });

      sosModalEl.addEventListener('show.bs.modal', () => {
        // Always start cleanly at Confirmation Dialog (NO auto-trigger)
        if (confirmScreen) confirmScreen.classList.remove('d-none');
        if (activeScreen) activeScreen.classList.add('d-none');
      });

      if (btnCancel) {
        btnCancel.addEventListener('click', () => {
          const modal = bootstrap.Modal.getInstance(sosModalEl);
          if (modal) modal.hide();
          if (typeof showToast === 'function') {
            showToast('Emergency SOS workflow cancelled.', 'info');
          }
        });
      }

      if (btnConfirm) {
        btnConfirm.addEventListener('click', () => {
          activateSosWorkflow();
        });
      }
    }

    // Standalone Medical ID Card Modal loader
    const medCardModalEl = document.getElementById('emergencyMedicalCardModal');
    if (medCardModalEl) {
      medCardModalEl.addEventListener('show.bs.modal', async () => {
        try {
          const res = await fetch('/api/emergency-sos/medical-card');
          const data = await res.json();
          if (data.success && (data.card || data.emergency_card)) {
            populateMedicalCardModal(data.card || data.emergency_card);
          }
        } catch (e) {
          console.error('Error fetching medical card:', e);
        }
      });
    }

    // Initialize Emergency Contact Manager on Dashboard if present
    initDashboardEmergencyContacts();
  }

  function activateSosWorkflow() {
    const confirmScreen = document.getElementById('sosCountdownScreen');
    const activeScreen = document.getElementById('sosActiveScreen');
    const locStatusEl = document.getElementById('sosLocationStatusText');
    const mapLinkBtn = document.getElementById('sosMapLinkBtn');

    if (confirmScreen) confirmScreen.classList.add('d-none');
    if (activeScreen) activeScreen.classList.remove('d-none');
    if (locStatusEl) locStatusEl.textContent = 'Requesting browser GPS location...';
    if (mapLinkBtn) mapLinkBtn.classList.add('d-none');

    const fallbackLoc = window.MediNearLocation && window.MediNearLocation.get
      ? window.MediNearLocation.get()
      : { locality: 'Sevoke Road, Siliguri', lat: 26.7271, lng: 88.3953 };

    if (!navigator.geolocation) {
      const reason = 'Geolocation is not supported by this browser. Using selected regional locality fallback.';
      if (locStatusEl) locStatusEl.textContent = reason;
      fetchSosData(fallbackLoc.lat || 26.7271, fallbackLoc.lng || 88.3953, fallbackLoc.locality || 'Sevoke Road, Siliguri', false);
      return;
    }

    navigator.geolocation.getCurrentPosition(
      (pos) => {
        const lat = pos.coords.latitude;
        const lng = pos.coords.longitude;
        if (locStatusEl) {
          locStatusEl.innerHTML = `<span class="text-success fw-semibold">Location acquired:</span> ${lat.toFixed(5)}, ${lng.toFixed(5)}`;
        }
        fetchSosData(lat, lng, fallbackLoc.locality || 'Live GPS Coordinates', true);
      },
      (err) => {
        let reason = 'Unable to obtain device location.';
        if (err.code === 1) reason = 'Location permission was denied by the browser.';
        else if (err.code === 2) reason = 'Location information is currently unavailable on your device.';
        else if (err.code === 3) reason = 'Location request timed out.';
        if (locStatusEl) {
          locStatusEl.innerHTML = `<span class="text-warning-emphasis fw-semibold">${escapeHtml(reason)}</span> Showing Siliguri fallback locality.`;
        }
        fetchSosData(fallbackLoc.lat || 26.7271, fallbackLoc.lng || 88.3953, fallbackLoc.locality || 'Siliguri', false);
      },
      { enableHighAccuracy: true, timeout: 6000, maximumAge: 30000 }
    );
  }

  async function fetchSosData(lat, lng, locality, hasLiveGps) {
    const mapLinkBtn = document.getElementById('sosMapLinkBtn');
    const mapUrl = `https://www.openstreetmap.org/?mlat=${lat}&mlon=${lng}#map=16/${lat}/${lng}`;

    if (mapLinkBtn) {
      mapLinkBtn.href = mapUrl;
      mapLinkBtn.classList.remove('d-none');
    }

    try {
      const res = await fetch('/api/emergency-sos/trigger', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRFToken': getCsrfToken()
        },
        body: JSON.stringify({
          latitude: lat,
          longitude: lng,
          locality: locality,
          emergency_type: hasLiveGps ? 'SOS Assisted Communication (GPS)' : 'SOS Assisted Communication (Regional)'
        })
      });

      const data = await res.json();
      if (res.status === 401) {
        renderUnauthenticatedSosState(mapUrl);
        return;
      }

      if (data.success) {
        renderSosHospitals(data.nearest_hospitals || data.hospitals || []);
        const card = data.emergency_card || data.medical_id || {};
        renderSosMedicalId(card);
        renderSosContacts(data.emergency_contacts || card.emergency_contacts || []);
        setupShareLinks(card, mapUrl, locality);
      }
    } catch (err) {
      console.error('Error fetching SOS data:', err);
    }
  }

  function renderUnauthenticatedSosState(mapUrl) {
    const contactsEl = document.getElementById('sosContactsList');
    const cardEl = document.getElementById('sosMedicalCardQuick');
    if (contactsEl) {
      contactsEl.innerHTML = '<div class="alert alert-light border small mb-0">Sign in to view your saved emergency contacts, or dial <strong>112</strong> directly above.</div>';
    }
    if (cardEl) {
      cardEl.innerHTML = '<div class="small text-white-50">Sign in to display your saved Emergency Information Card (blood group, allergies, medications).</div>';
    }
    setupShareLinks({ patient_name: 'Patient' }, mapUrl, 'Siliguri');
  }

  function setupShareLinks(card, mapUrl, locality) {
    const waBtn = document.getElementById('sosWhatsappShareBtn');
    const smsBtn = document.getElementById('sosSmsShareBtn');
    const copyBtn = document.getElementById('sosCopyShareBtn');

    const shareMsg = [
      `EMERGENCY ASSISTANCE NEEDED (MediNear AI DEMO MODE)`,
      `Patient: ${card.patient_name || card.full_name || 'Patient'}`,
      `Blood Group: ${card.blood_group || 'Not Specified'}`,
      `Allergies: ${(card.allergies || []).join(', ')}`,
      `Medical Conditions: ${(card.chronic_conditions || []).join(', ')}`,
      `Location (${locality}): ${mapUrl}`,
      `India Emergency Helpline: 112`
    ].join('\n');

    if (waBtn) {
      waBtn.href = `https://wa.me/?text=${encodeURIComponent(shareMsg)}`;
    }
    if (smsBtn) {
      smsBtn.href = `sms:?body=${encodeURIComponent(shareMsg)}`;
    }
    if (copyBtn) {
      copyBtn.onclick = () => {
        if (navigator.clipboard) {
          navigator.clipboard.writeText(shareMsg).then(() => {
            if (typeof showToast === 'function') showToast('Emergency details copied to clipboard.', 'success');
          });
        }
      };
    }
  }

  function renderSosContacts(contacts) {
    const el = document.getElementById('sosContactsList');
    if (!el) return;

    if (!contacts || contacts.length === 0) {
      el.innerHTML = '<div class="alert alert-light border small mb-0">No saved emergency contacts found. Add one in your Patient Dashboard.</div>';
      return;
    }

    el.innerHTML = contacts.map(c => `
      <div class="d-flex justify-content-between align-items-center p-2 border rounded-3 bg-white">
        <div>
          <div class="fw-bold small text-dark">${escapeHtml(c.name)} ${c.is_primary ? '<span class="badge bg-primary-subtle text-primary">Primary</span>' : ''}</div>
          <div class="text-muted" style="font-size: 0.78rem;">${escapeHtml(c.relationship || 'Family')} &bull; ${escapeHtml(c.phone)}</div>
        </div>
        <a href="tel:${escapeHtml(c.phone)}" class="btn btn-sm btn-outline-danger fw-semibold">
          <i class="bi bi-telephone-fill me-1"></i> Call
        </a>
      </div>
    `).join('');
  }

  function renderSosHospitals(hospitals) {
    const container = document.getElementById('sosHospitalsList');
    if (!container) return;

    if (!hospitals || hospitals.length === 0) {
      container.innerHTML = '<p class="text-muted small">No nearby hospitals cached.</p>';
      return;
    }

    container.innerHTML = hospitals.map(h => `
      <div class="sos-hospital-card mb-2">
        <div class="d-flex justify-content-between align-items-start">
          <div>
            <div class="fw-bold text-dark" style="font-size: 0.92rem;">${escapeHtml(h.name)}</div>
            <div class="text-muted small">${escapeHtml(h.locality || 'Siliguri')} &bull; <span class="badge bg-danger-subtle text-danger">24/7 Emergency</span></div>
          </div>
          <span class="badge bg-light text-dark border">~${h.distance_km || '1.5'} km</span>
        </div>
        <div class="d-flex gap-2 mt-2">
          <a href="tel:${escapeHtml(h.emergency_contact || h.phone || '112')}" class="btn btn-sm btn-danger px-3 fw-semibold">
            <i class="bi bi-telephone-fill me-1"></i> Call ${escapeHtml(h.emergency_contact || h.phone || '112')}
          </a>
          <a href="https://www.openstreetmap.org/?mlat=${h.lat}&mlon=${h.lng}#map=16/${h.lat}/${h.lng}" target="_blank" rel="noopener" class="btn btn-sm btn-outline-secondary px-2">
            <i class="bi bi-cursor-fill me-1"></i> Map
          </a>
        </div>
      </div>
    `).join('');
  }

  function renderSosMedicalId(card) {
    const el = document.getElementById('sosMedicalCardQuick');
    if (!el) return;

    el.innerHTML = `
      <div class="row g-2 text-white" style="font-size: 0.82rem;">
        <div class="col-6"><strong>Name:</strong> ${escapeHtml(card.patient_name || card.full_name || 'Patient')}</div>
        <div class="col-6"><strong>Blood Group:</strong> <span class="badge bg-danger">${escapeHtml(card.blood_group || 'Not Specified')}</span></div>
        <div class="col-6"><strong>Emergency Contact:</strong> ${escapeHtml(card.emergency_contact_phone || card.emergency_contact || 'Not Added')}</div>
        <div class="col-6"><strong>Allergies:</strong> ${escapeHtml((card.allergies || ['None Reported']).join(', '))}</div>
        <div class="col-12"><strong>Conditions:</strong> ${escapeHtml((card.chronic_conditions || ['None']).join(', '))}</div>
        <div class="col-12"><strong>Medications:</strong> ${escapeHtml((card.active_medications || ['None']).join(', '))}</div>
        <div class="col-12 text-white-50"><strong>Notes:</strong> ${escapeHtml(card.emergency_notes || '')}</div>
      </div>
    `;
  }

  function populateMedicalCardModal(card) {
    const nameEl = document.getElementById('medCardName');
    const bloodEl = document.getElementById('medCardBloodGroup');
    const phoneEl = document.getElementById('medCardEmergencyPhone');
    const allergiesEl = document.getElementById('medCardAllergies');
    const medsEl = document.getElementById('medCardMeds');
    const conditionsEl = document.getElementById('medCardConditions');

    if (nameEl) nameEl.textContent = card.patient_name || card.full_name || 'Patient';
    if (bloodEl) bloodEl.textContent = card.blood_group || 'Not Specified';
    if (phoneEl) phoneEl.textContent = `${card.emergency_contact_name || 'Contact'}: ${card.emergency_contact_phone || card.emergency_contact || 'None'}`;
    if (allergiesEl) allergiesEl.textContent = card.allergies && card.allergies.length ? card.allergies.join(', ') : 'No known drug allergies reported';
    if (medsEl) medsEl.textContent = card.active_medications && card.active_medications.length ? card.active_medications.join(', ') : 'None';
    if (conditionsEl) conditionsEl.textContent = card.chronic_conditions && card.chronic_conditions.length ? card.chronic_conditions.join(', ') : 'None reported';
  }

  // ---------------------------------------------------------------------------
  // Dashboard Emergency Contact Management (Add, Edit, Delete)
  // ---------------------------------------------------------------------------
  function initDashboardEmergencyContacts() {
    const listEl = document.getElementById('dashboardEmergencyContactsList');
    const formEl = document.getElementById('emergencyContactForm');
    if (!listEl && !formEl) return;

    async function loadContacts() {
      if (!listEl) return;
      try {
        const res = await fetch('/api/emergency-contacts');
        const data = await res.json();
        if (!data.success) return;
        const contacts = data.contacts || [];
        if (contacts.length === 0) {
          listEl.innerHTML = '<div class="text-muted small py-2">No emergency contacts saved yet. Add one below for SOS access.</div>';
          return;
        }
        listEl.innerHTML = contacts.map(c => `
          <div class="d-flex justify-content-between align-items-center p-2 border rounded-3 bg-light mb-2">
            <div>
              <div class="fw-bold small text-dark">${escapeHtml(c.name)} ${c.is_primary ? '<span class="badge bg-primary">Primary</span>' : ''}</div>
              <div class="text-muted" style="font-size: 0.78rem;">${escapeHtml(c.relationship)} &bull; ${escapeHtml(c.phone)}</div>
            </div>
            <div class="d-flex gap-1">
              <a href="tel:${escapeHtml(c.phone)}" class="btn btn-sm btn-outline-success py-0 px-2" title="Call"><i class="bi bi-telephone"></i></a>
              <button type="button" class="btn btn-sm btn-outline-primary py-0 px-2 btn-edit-ec" data-id="${c.id}" data-name="${escapeHtml(c.name)}" data-phone="${escapeHtml(c.phone)}" data-rel="${escapeHtml(c.relationship)}" data-primary="${c.is_primary ? '1' : '0'}" title="Edit"><i class="bi bi-pencil"></i></button>
              <button type="button" class="btn btn-sm btn-outline-danger py-0 px-2 btn-del-ec" data-id="${c.id}" title="Remove"><i class="bi bi-trash"></i></button>
            </div>
          </div>
        `).join('');

        listEl.querySelectorAll('.btn-edit-ec').forEach(btn => {
          btn.addEventListener('click', () => {
            document.getElementById('ecEditId').value = btn.dataset.id;
            document.getElementById('ecName').value = btn.dataset.name;
            document.getElementById('ecPhone').value = btn.dataset.phone;
            document.getElementById('ecRelation').value = btn.dataset.rel;
            document.getElementById('ecPrimary').checked = btn.dataset.primary === '1';
            document.getElementById('ecSaveBtn').textContent = 'Update Contact';
          });
        });

        listEl.querySelectorAll('.btn-del-ec').forEach(btn => {
          btn.addEventListener('click', async () => {
            const ok = window.medinearConfirm
              ? await window.medinearConfirm('Remove this emergency contact?', 'Remove Contact', 'Remove', 'btn-danger')
              : true;
            if (!ok) return;
            try {
              const res = await fetch(`/api/emergency-contacts/${btn.dataset.id}`, {
                method: 'DELETE',
                headers: { 'X-CSRFToken': getCsrfToken() }
              });
              const d = await res.json();
              if (res.ok && d.success) {
                if (typeof showToast === 'function') showToast('Emergency contact removed.', 'info');
                loadContacts();
              } else if (typeof showToast === 'function') {
                showToast(d.message || 'Could not remove contact.', 'warning');
              }
            } catch (err) {
              if (typeof showToast === 'function') showToast('Network error removing emergency contact.', 'error');
            }
          });
        });
      } catch (e) {
        console.error('Failed to load emergency contacts:', e);
      }
    }

    if (formEl) {
      formEl.addEventListener('submit', async (e) => {
        e.preventDefault();
        const editId = document.getElementById('ecEditId')?.value;
        const payload = {
          name: document.getElementById('ecName')?.value.trim(),
          phone: document.getElementById('ecPhone')?.value.trim(),
          relationship: document.getElementById('ecRelation')?.value.trim() || 'Family',
          is_primary: document.getElementById('ecPrimary')?.checked || false
        };

        const url = editId ? `/api/emergency-contacts/${editId}` : '/api/emergency-contacts';
        const method = editId ? 'PUT' : 'POST';

        try {
          const res = await fetch(url, {
            method,
            headers: {
              'Content-Type': 'application/json',
              'X-CSRFToken': getCsrfToken()
            },
            body: JSON.stringify(payload)
          });
          const data = await res.json();
          if (res.ok && data.success) {
            if (typeof showToast === 'function') showToast(data.message, 'success');
            formEl.reset();
            document.getElementById('ecEditId').value = '';
            document.getElementById('ecSaveBtn').textContent = 'Add Emergency Contact';
            loadContacts();
          } else {
            if (typeof showToast === 'function') showToast(data.message || 'Invalid emergency contact details.', 'warning');
          }
        } catch (err) {
          if (typeof showToast === 'function') showToast('Network error saving emergency contact.', 'error');
        }
      });
    }

    loadContacts();
  }

  document.addEventListener('DOMContentLoaded', initEmergencySos);
})();
