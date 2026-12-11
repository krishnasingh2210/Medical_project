/**
 * MediNear AI — Smart Healthcare & Doctor Finder
 * Global Client Script & Siliguri Location Detection Engine (main.js)
 */

/**
 * Global CSRF Token Extractor for AJAX fetch requests
 */
window.getCsrfToken = function() {
  const meta = document.querySelector('meta[name="csrf-token"]');
  return meta ? meta.getAttribute('content') : '';
};

// -----------------------------------------------------------------------------
// Siliguri Location & Geolocation Manager
// -----------------------------------------------------------------------------
const LOCATION_STORAGE_KEY = 'medinear_siliguri_location';
const PERMISSION_DENIED_FLAG = 'medinear_geo_denied';

const SILIGURI_DEFAULTS = {
  city: 'Siliguri',
  state: 'West Bengal',
  locality: 'Sevoke Road',
  lat: 26.7271,
  lng: 88.4312,
  radius: 10,
  is_detected: false,
  displayName: 'Sevoke Road, Siliguri'
};

const SILIGURI_LOCALITIES_LIST = [
  { name: 'Sevoke Road', lat: 26.7360, lng: 88.4325, desc: 'Commercial & Medical Hub' },
  { name: 'Hill Cart Road', lat: 26.7195, lng: 88.4240, desc: 'District Hospital & Central Siliguri' },
  { name: 'Pradhan Nagar', lat: 26.7320, lng: 88.4190, desc: 'Siliguri Junction & Clinics' },
  { name: 'Hakim Para', lat: 26.7120, lng: 88.4330, desc: 'Court More & Diagnostics Belt' },
  { name: 'Matigara', lat: 26.7145, lng: 88.3780, desc: 'Super-Specialty Hospitals (Neotia)' },
  { name: 'Salugara', lat: 26.7650, lng: 88.4680, desc: 'Northeast Corridor / Sevoke Rd' },
  { name: 'Bhaktinagar', lat: 26.7410, lng: 88.4520, desc: 'Checkpost & Eastern Clinics' },
  { name: 'Champasari', lat: 26.7510, lng: 88.4110, desc: 'Northwest & Sukna Foothills' },
  { name: 'Shiv Mandir', lat: 26.6980, lng: 88.3560, desc: 'NBMCH Medical College & NBU' },
  { name: 'Bagdogra', lat: 26.6930, lng: 88.3180, desc: 'Airport Corridor & Suburban Clinics' }
];

window.MediNearLocation = {
  get: function() {
    try {
      const stored = localStorage.getItem(LOCATION_STORAGE_KEY);
      if (stored) {
        return Object.assign({}, SILIGURI_DEFAULTS, JSON.parse(stored));
      }
    } catch (e) {
      console.warn('Could not read location from localStorage:', e);
    }
    return Object.assign({}, SILIGURI_DEFAULTS);
  },

  set: function(data) {
    try {
      const current = this.get();
      const updated = Object.assign({}, current, data);
      localStorage.setItem(LOCATION_STORAGE_KEY, JSON.stringify(updated));
      this.updateUI(updated);
      window.dispatchEvent(new CustomEvent('medinear:locationChanged', { detail: updated }));
      return updated;
    } catch (e) {
      console.warn('Could not save location to localStorage:', e);
    }
  },

  setLocalityByName: function(localityName) {
    const match = SILIGURI_LOCALITIES_LIST.find(
      l => l.name.toLowerCase() === (localityName || '').toLowerCase()
    );
    if (match) {
      return this.set({
        locality: match.name,
        lat: match.lat,
        lng: match.lng,
        is_detected: false,
        displayName: `${match.name}, Siliguri`
      });
    } else {
      return this.set({
        locality: localityName,
        is_detected: false,
        displayName: `${localityName}, Siliguri`
      });
    }
  },

  setRadius: function(radiusKm) {
    const r = parseInt(radiusKm, 10) || 10;
    return this.set({ radius: r });
  },

  detect: function(onSuccess, onError) {
    if (!navigator.geolocation) {
      const secureOriginRequired = window.isSecureContext === false;
      const msg = secureOriginRequired
        ? 'Browser location requires a secure connection (HTTPS). Open MediNear over HTTPS or choose your Siliguri locality manually.'
        : 'Geolocation is not supported by your browser. Please select your Siliguri locality manually.';
      showToast(msg, 'warning', 6000);
      if (onError) onError({ code: 0, message: msg, secureOriginRequired });
      return;
    }

    // Set UI to loading state
    const detectBtns = document.querySelectorAll('.btn-detect-location, .btn-locate-me');
    detectBtns.forEach(btn => {
      btn.disabled = true;
      btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1" role="status"></span> Detecting...';
    });

    navigator.geolocation.getCurrentPosition(
      async (position) => {
        const lat = position.coords.latitude;
        const lng = position.coords.longitude;
        localStorage.removeItem(PERMISSION_DENIED_FLAG);

        // Call backend reverse geocoding to identify Siliguri locality
        let resolvedLocality = 'Siliguri';
        let displayName = `Siliguri (${lat.toFixed(5)}, ${lng.toFixed(5)})`;

        try {
          const resp = await fetch(`/api/reverse-geocode?lat=${lat}&lng=${lng}`);
          if (resp.ok) {
            const geodata = await resp.json();
            if (geodata.success) {
              resolvedLocality = geodata.locality || geodata.matched_locality || 'Siliguri';
              displayName = geodata.display_name || geodata.address || `Siliguri (${lat.toFixed(5)}, ${lng.toFixed(5)})`;
            }
          }
        } catch (err) {
          console.warn('Reverse geocode fetch failed, using coordinates:', err);
        }

        const newLoc = window.MediNearLocation.set({
          lat: lat,
          lng: lng,
          locality: resolvedLocality,
          city: 'Siliguri',
          is_detected: true,
          displayName: displayName
        });

        detectBtns.forEach(btn => {
          btn.disabled = false;
          btn.innerHTML = '<i class="bi bi-geo-alt-fill text-success"></i> Located';
        });

        showToast('📍 Location detected. Healthcare results updated!', 'success', 5000);
        if (onSuccess) onSuccess(newLoc);
      },
      (error) => {
        detectBtns.forEach(btn => {
          btn.disabled = false;
          btn.innerHTML = '<i class="bi bi-crosshair"></i> Detect My Location';
        });

        let userMsg = 'Could not access location. Please select your Siliguri locality manually.';
        if (error.code === error.PERMISSION_DENIED) {
          localStorage.setItem(PERMISSION_DENIED_FLAG, 'true');
          userMsg = 'Location permission was denied. You can still select your locality in Siliguri manually below.';
        } else if (error.code === error.POSITION_UNAVAILABLE) {
          userMsg = 'Location information is unavailable on your device. Please choose your locality manually.';
        } else if (error.code === error.TIMEOUT) {
          userMsg = 'Location request timed out. Please try again or select your locality manually.';
        }

        showToast(userMsg, 'warning', 6000);
        if (onError) onError(error);
      },
      {
        enableHighAccuracy: true,
        timeout: 10000,
        maximumAge: 60000
      }
    );
  },

  updateUI: function(loc) {
    if (!loc) loc = this.get();

    // 1. Update text displays
    document.querySelectorAll('.current-location-text').forEach(el => {
      el.textContent = loc.displayName || `${loc.locality}, ${loc.city}`;
    });

    document.querySelectorAll('.current-locality-badge').forEach(el => {
      el.textContent = loc.locality || 'Sevoke Road';
    });

    document.querySelectorAll('.current-city-text').forEach(el => {
      el.textContent = `${loc.city}, ${loc.state || 'West Bengal'}`;
    });

    // 2. Update form inputs
    const locInput = document.getElementById('searchLocationInput') || document.getElementById('cityFilter');
    if (locInput) {
      locInput.value = loc.is_detected ? `${loc.locality} (${loc.lat.toFixed(3)}, ${loc.lng.toFixed(3)})` : loc.locality;
    }

    // 3. Update hidden form coordinates
    document.querySelectorAll('input[name="lat"]').forEach(el => el.value = loc.lat || '');
    document.querySelectorAll('input[name="lng"]').forEach(el => el.value = loc.lng || '');
    document.querySelectorAll('input[name="radius"]').forEach(el => {
      if (el.tagName === 'INPUT' && el.type === 'hidden') el.value = loc.radius || 10;
    });

    // 4. Update radius select elements
    document.querySelectorAll('.radius-selector').forEach(sel => {
      if (sel.tagName === 'SELECT') sel.value = String(loc.radius || 10);
    });

    // 5. Update locality dropdowns
    document.querySelectorAll('.locality-dropdown-select').forEach(sel => {
      if (sel.tagName === 'SELECT') sel.value = loc.locality || 'Sevoke Road';
    });

    // 6. Highlight active locality buttons
    document.querySelectorAll('.btn-locality-pill').forEach(pill => {
      const pillName = pill.getAttribute('data-locality');
      if (pillName && pillName.toLowerCase() === (loc.locality || '').toLowerCase()) {
        pill.classList.add('active', 'btn-primary-teal');
        pill.classList.remove('btn-outline-secondary');
      } else {
        pill.classList.remove('active', 'btn-primary-teal');
        pill.classList.add('btn-outline-secondary');
      }
    });

    // 7. Update status indicator badge
    const statusBadge = document.getElementById('locationStatusIndicator');
    if (statusBadge) {
      if (loc.is_detected) {
        statusBadge.className = 'badge bg-success-subtle text-success border border-success-subtle';
        statusBadge.innerHTML = '<i class="bi bi-geo-alt-fill"></i> GPS Located';
      } else {
        statusBadge.className = 'badge bg-light text-muted border';
        statusBadge.innerHTML = '<i class="bi bi-pin-map"></i> Siliguri (Manual)';
      }
    }
  }
};

// -----------------------------------------------------------------------------
// DOM Initialization
// -----------------------------------------------------------------------------
document.addEventListener('DOMContentLoaded', () => {
  initNavbarScroll();
  initLocationSystem();
  initFavoriteButtons();
  initRadiusSelectors();
});

/**
 * Navbar subtle shadow on scroll
 */
function initNavbarScroll() {
  const navbar = document.getElementById('mainNavbar');
  if (!navbar) return;

  window.addEventListener('scroll', () => {
    if (window.scrollY > 20) {
      navbar.classList.add('shadow-sm');
    } else {
      navbar.classList.remove('shadow-sm');
    }
  });
}

/**
 * Toast Notification Dispatcher
 */
function showToast(message, type = 'info', duration = 4500) {
  const container = document.getElementById('toastContainer');
  if (!container) return;

  const iconMap = {
    success: 'bi-check-circle-fill text-success',
    info: 'bi-info-circle-fill text-primary',
    warning: 'bi-exclamation-triangle-fill text-warning',
    error: 'bi-x-circle-fill text-danger'
  };

  const toast = document.createElement('div');
  toast.className = `medinear-toast toast-${type}`;
  toast.setAttribute('role', 'alert');
  toast.innerHTML = `
    <i class="bi ${iconMap[type] || iconMap.info} fs-5 flex-shrink-0"></i>
    <div class="flex-grow-1" style="font-size: 0.9rem; font-weight: 500;">${message}</div>
    <button type="button" class="btn-close ms-2" style="font-size: 0.75rem;" aria-label="Close"></button>
  `;

  const closeBtn = toast.querySelector('.btn-close');
  closeBtn.addEventListener('click', () => {
    toast.style.opacity = '0';
    toast.style.transform = 'translateX(40px)';
    setTimeout(() => toast.remove(), 250);
  });

  container.appendChild(toast);

  if (duration > 0) {
    setTimeout(() => {
      if (toast.parentElement) {
        toast.style.opacity = '0';
        toast.style.transform = 'translateX(40px)';
        setTimeout(() => toast.remove(), 250);
      }
    }, duration);
  }
}

/**
 * Accessible Bootstrap 5 Confirmation & Prompt Modals (replaces native alert/confirm/prompt)
 */
window.medinearAlert = function(message, type = 'info') {
  if (typeof showToast === 'function') {
    showToast(String(message || ''), type, 4500);
  }
};

window.medinearConfirm = function(message, title = 'Please Confirm', confirmLabel = 'Confirm', confirmClass = 'btn-primary-teal') {
  return new Promise((resolve) => {
    if (!window.bootstrap || !document.body) {
      resolve(true);
      return;
    }
    const existing = document.getElementById('medinearGlobalConfirmModal');
    if (existing) existing.remove();
    const wrapper = document.createElement('div');
    wrapper.innerHTML = `
      <div class="modal fade" id="medinearGlobalConfirmModal" tabindex="-1" aria-hidden="true">
        <div class="modal-dialog modal-dialog-centered">
          <div class="modal-content border-0 shadow-lg rounded-4">
            <div class="modal-header py-3 px-4 border-bottom">
              <h5 class="modal-title fw-bold" id="mnConfirmTitle"></h5>
              <button type="button" class="btn-close" data-bs-dismiss="modal" aria-label="Close"></button>
            </div>
            <div class="modal-body p-4" id="mnConfirmBody"></div>
            <div class="modal-footer border-0 px-4 pb-4 pt-0">
              <button type="button" class="btn btn-light" data-bs-dismiss="modal">Cancel</button>
              <button type="button" class="btn ${confirmClass}" id="mnConfirmOkBtn">${confirmLabel}</button>
            </div>
          </div>
        </div>
      </div>`;
    const modalEl = wrapper.firstElementChild;
    document.body.appendChild(modalEl);
    modalEl.querySelector('#mnConfirmTitle').textContent = title;
    modalEl.querySelector('#mnConfirmBody').textContent = String(message || '');
    const modal = new bootstrap.Modal(modalEl);
    let settled = false;
    modalEl.querySelector('#mnConfirmOkBtn').addEventListener('click', () => {
      settled = true;
      modal.hide();
      resolve(true);
    });
    modalEl.addEventListener('hidden.bs.modal', () => {
      if (!settled) resolve(false);
      modalEl.remove();
    });
    modal.show();
  });
};

window.medinearPrompt = function(message, defaultValue = '', title = 'Enter Details') {
  return new Promise((resolve) => {
    if (!window.bootstrap || !document.body) {
      resolve(defaultValue || null);
      return;
    }
    const existing = document.getElementById('medinearGlobalPromptModal');
    if (existing) existing.remove();
    const wrapper = document.createElement('div');
    wrapper.innerHTML = `
      <div class="modal fade" id="medinearGlobalPromptModal" tabindex="-1" aria-hidden="true">
        <div class="modal-dialog modal-dialog-centered">
          <div class="modal-content border-0 shadow-lg rounded-4">
            <div class="modal-header py-3 px-4 border-bottom">
              <h5 class="modal-title fw-bold" id="mnPromptTitle"></h5>
              <button type="button" class="btn-close" data-bs-dismiss="modal" aria-label="Close"></button>
            </div>
            <div class="modal-body p-4">
              <label class="form-label fw-semibold small text-dark" id="mnPromptLabel" for="mnPromptInput"></label>
              <input type="text" class="form-control" id="mnPromptInput">
            </div>
            <div class="modal-footer border-0 px-4 pb-4 pt-0">
              <button type="button" class="btn btn-light" data-bs-dismiss="modal">Cancel</button>
              <button type="button" class="btn btn-primary-teal" id="mnPromptOkBtn">Submit</button>
            </div>
          </div>
        </div>
      </div>`;
    const modalEl = wrapper.firstElementChild;
    document.body.appendChild(modalEl);
    modalEl.querySelector('#mnPromptTitle').textContent = title;
    modalEl.querySelector('#mnPromptLabel').textContent = String(message || '');
    const inputEl = modalEl.querySelector('#mnPromptInput');
    inputEl.value = defaultValue || '';
    const modal = new bootstrap.Modal(modalEl);
    let settled = false;
    const submitVal = () => {
      settled = true;
      const val = inputEl.value;
      modal.hide();
      resolve(val);
    };
    modalEl.querySelector('#mnPromptOkBtn').addEventListener('click', submitVal);
    inputEl.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') {
        e.preventDefault();
        submitVal();
      }
    });
    modalEl.addEventListener('hidden.bs.modal', () => {
      if (!settled) resolve(null);
      modalEl.remove();
    });
    modal.show();
    setTimeout(() => inputEl.focus(), 180);
  });
};

/**
 * Initializes location triggers, pills, and change location modal
 */
function initLocationSystem() {
  const loc = window.MediNearLocation.get();
  window.MediNearLocation.updateUI(loc);

  // 1. Detect My Location Buttons
  document.querySelectorAll('.btn-detect-location, .btn-locate-me').forEach(btn => {
    // The homepage hero button has its own handler so it can update its inline status.
    if (btn.id === 'heroDetectLocationBtn') return;
    btn.addEventListener('click', (e) => {
      e.preventDefault();
      window.MediNearLocation.detect();
    });
  });

  // 2. Locality Quick Pills
  document.querySelectorAll('.btn-locality-pill').forEach(pill => {
    pill.addEventListener('click', (e) => {
      e.preventDefault();
      const localityName = pill.getAttribute('data-locality');
      if (localityName) {
        window.MediNearLocation.setLocalityByName(localityName);
        showToast(`📍 Selected locality: ${localityName}, Siliguri`, 'info', 3000);
      }
    });
  });

  // 3. Locality Dropdown selects
  document.querySelectorAll('.locality-dropdown-select').forEach(sel => {
    sel.addEventListener('change', (e) => {
      const chosen = e.target.value;
      if (chosen) {
        window.MediNearLocation.setLocalityByName(chosen);
        showToast(`📍 Locality updated to ${chosen}`, 'info', 3000);
      }
    });
  });

  // 3b. Custom Locality Input inside #changeLocationModal
  const applyCustomBtn = document.getElementById('applyCustomLocalityBtn');
  const customLocalityInput = document.getElementById('modalCustomLocalityInput');
  if (applyCustomBtn && customLocalityInput) {
    applyCustomBtn.addEventListener('click', () => {
      const val = customLocalityInput.value.trim();
      if (!val) {
        showToast('Please enter a locality name in Siliguri.', 'warning', 3000);
        return;
      }
      window.MediNearLocation.setLocalityByName(val);
      showToast(`📍 Locality updated to ${val}, Siliguri`, 'success', 3000);
      customLocalityInput.value = '';
    });
  }

  // 4. Inject hidden coordinates into search forms
  document.querySelectorAll('form').forEach(form => {
    if (form.method.toUpperCase() === 'GET' && (form.action.includes('doctors') || form.action.includes('hospitals') || form.action.includes('pharmacies'))) {
      if (!form.querySelector('input[name="lat"]')) {
        const inputLat = document.createElement('input');
        inputLat.type = 'hidden';
        inputLat.name = 'lat';
        inputLat.value = loc.lat || '';
        form.appendChild(inputLat);
      }
      if (!form.querySelector('input[name="lng"]')) {
        const inputLng = document.createElement('input');
        inputLng.type = 'hidden';
        inputLng.name = 'lng';
        inputLng.value = loc.lng || '';
        form.appendChild(inputLng);
      }
      if (!form.querySelector('input[name="radius"]')) {
        const inputRadius = document.createElement('input');
        inputRadius.type = 'hidden';
        inputRadius.name = 'radius';
        inputRadius.value = loc.radius || 10;
        form.appendChild(inputRadius);
      }
    }
  });
}

/**
 * Initializes radius selector dropdowns and pills
 */
function initRadiusSelectors() {
  document.querySelectorAll('.radius-selector').forEach(sel => {
    sel.addEventListener('change', (e) => {
      const r = parseInt(e.target.value, 10);
      window.MediNearLocation.setRadius(r);
      showToast(`Search radius set to ${r} km around your location.`, 'info', 3000);
    });
  });

  document.querySelectorAll('.btn-radius-pill').forEach(btn => {
    btn.addEventListener('click', (e) => {
      e.preventDefault();
      const r = parseInt(btn.getAttribute('data-radius'), 10);
      window.MediNearLocation.setRadius(r);
      document.querySelectorAll('.btn-radius-pill').forEach(b => b.classList.remove('active', 'btn-primary-teal'));
      btn.classList.add('active', 'btn-primary-teal');
      showToast(`Search radius set to ${r} km`, 'info', 3000);
    });
  });
}

/**
 * Saved / Favorite Doctors in localStorage
 */
const FAVORITES_KEY = 'medinear_favorite_doctors';

function getFavoriteDoctors() {
  try {
    const raw = localStorage.getItem(FAVORITES_KEY);
    return raw ? JSON.parse(raw) : [];
  } catch (e) {
    return [];
  }
}

function toggleFavoriteDoctor(doctorId, doctorName) {
  let favs = getFavoriteDoctors();
  const idNum = parseInt(doctorId, 10);
  const existsIndex = favs.indexOf(idNum);

  if (existsIndex > -1) {
    favs.splice(existsIndex, 1);
    localStorage.setItem(FAVORITES_KEY, JSON.stringify(favs));
    showToast(`Removed ${doctorName || 'doctor'} from saved list.`, 'info');
    return false;
  } else {
    favs.push(idNum);
    localStorage.setItem(FAVORITES_KEY, JSON.stringify(favs));
    showToast(`Saved ${doctorName || 'doctor'} to your saved providers!`, 'success');
    return true;
  }
}

function initFavoriteButtons() {
  const favs = getFavoriteDoctors();
  document.querySelectorAll('.btn-favorite-heart').forEach(btn => {
    const docId = parseInt(btn.getAttribute('data-doctor-id'), 10);
    const docName = btn.getAttribute('data-doctor-name') || 'Doctor';
    if (favs.includes(docId)) {
      btn.classList.add('active');
      btn.innerHTML = '<i class="bi bi-heart-fill"></i>';
    }

    btn.addEventListener('click', (e) => {
      e.preventDefault();
      e.stopPropagation();
      const isSaved = toggleFavoriteDoctor(docId, docName);
      if (isSaved) {
        btn.classList.add('active');
        btn.innerHTML = '<i class="bi bi-heart-fill"></i>';
      } else {
        btn.classList.remove('active');
        btn.innerHTML = '<i class="bi bi-heart"></i>';
      }
    });
  });
}
