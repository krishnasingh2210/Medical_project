/**
 * MediNear AI 5.0 — My Health Hub Interactive Client Controller (health_hub.js)
 * Manages all 6 modules: AI Companion, Medical Reports, Family Health,
 * Medicine Tracker, Video Consultations, and Health History.
 */

document.addEventListener('DOMContentLoaded', () => {
  initHealthHub();
});

function initHealthHub() {
  const csrfToken = document.querySelector('meta[name="csrf-token"]')?.getAttribute('content') || '';

  // ---------------------------------------------------------------------------
  // 1. Tab Navigation & URL Synchronization
  // ---------------------------------------------------------------------------
  document.querySelectorAll('#hubTabs button[data-bs-toggle="pill"]').forEach(btn => {
    btn.addEventListener('shown.bs.tab', (e) => {
      const tabName = e.target.getAttribute('data-tab');
      if (tabName) {
        const newUrl = new URL(window.location);
        newUrl.searchParams.set('tab', tabName);
        window.history.replaceState({}, '', newUrl);

        if (tabName === 'reports') {
          const markerSel = document.getElementById('trendBiomarkerSelect');
          loadReportTrends(markerSel ? markerSel.value : 'Total Cholesterol');
        } else if (tabName === 'history') {
          loadHealthHistory();
        }
      }
    });
  });

  const urlParams = new URLSearchParams(window.location.search);
  const requestedTab = urlParams.get('tab') || 'companion';
  const triggerTabBtn = document.querySelector(`#hubTabs button[data-tab="${requestedTab}"]`);
  if (triggerTabBtn) {
    const tab = new bootstrap.Tab(triggerTabBtn);
    tab.show();
    if (requestedTab === 'reports') {
      const markerSel = document.getElementById('trendBiomarkerSelect');
      loadReportTrends(markerSel ? markerSel.value : 'Total Cholesterol');
    } else if (requestedTab === 'history') {
      loadHealthHistory();
    }
  }

  // ---------------------------------------------------------------------------
  // 2. Module 1: AI Personal Health Companion (Voice + Multilingual Enabled)
  // ---------------------------------------------------------------------------
  const companionForm = document.getElementById('companionChatForm');
  const companionInput = document.getElementById('companionUserInput');
  const companionMessages = document.getElementById('companionMessages');
  const companionLangGroup = document.getElementById('companionLangGroup');
  const btnCompanionMic = document.getElementById('btnCompanionMic');
  const btnCompanionStopMic = document.getElementById('btnCompanionStopMic');
  const btnCompanionRetryMic = document.getElementById('btnCompanionRetryMic');
  const companionVoiceStatusBar = document.getElementById('companionVoiceStatusBar');
  const companionVoiceWave = document.getElementById('companionVoiceWave');
  const companionVoiceStatusText = document.getElementById('companionVoiceStatusText');
  const companionVoicePreviewHint = document.getElementById('companionVoicePreviewHint');
  const btnCompanionMuteVoice = document.getElementById('btnCompanionMuteVoice');
  const btnCompanionStopVoice = document.getElementById('btnCompanionStopVoice');

  let companionLang = 'en';
  let companionIsRecording = false;
  let companionVoiceEnabled = true;
  let companionRecognition = null;

  function getSpeechLocale(lang) {
    if (lang === 'hi') return 'hi-IN';
    if (lang === 'bn') return 'bn-IN';
    if (lang === 'hinglish') return 'en-IN';
    return 'en-IN';
  }

  function showCompanionVoiceStatus(msg, state = 'info', showPreviewHint = false) {
    if (!companionVoiceStatusBar || !companionVoiceStatusText) return;
    companionVoiceStatusBar.classList.remove('d-none', 'alert-light', 'alert-danger', 'alert-success', 'alert-info');
    if (state === 'error') {
      companionVoiceStatusBar.classList.add('alert-danger');
      if (btnCompanionRetryMic) btnCompanionRetryMic.classList.remove('d-none');
    } else if (state === 'listening') {
      companionVoiceStatusBar.classList.add('alert-info');
      if (btnCompanionRetryMic) btnCompanionRetryMic.classList.add('d-none');
    } else if (state === 'ready') {
      companionVoiceStatusBar.classList.add('alert-success');
      if (btnCompanionRetryMic) btnCompanionRetryMic.classList.add('d-none');
    } else {
      companionVoiceStatusBar.classList.add('alert-light');
    }
    companionVoiceStatusText.textContent = msg;
    if (companionVoicePreviewHint) {
      companionVoicePreviewHint.classList.toggle('d-none', !showPreviewHint);
    }
  }

  function stopCompanionTTS() {
    if (window.speechSynthesis) {
      window.speechSynthesis.cancel();
    }
    if (btnCompanionStopVoice) btnCompanionStopVoice.classList.add('d-none');
  }

  function speakCompanionText(text, lang = 'en') {
    if (!companionVoiceEnabled || !window.speechSynthesis) return;
    stopCompanionTTS();
    const cleanText = (text || '').replace(/<[^>]*>/g, ' ').replace(/\s+/g, ' ').trim();
    if (!cleanText) return;

    const utterance = new SpeechSynthesisUtterance(cleanText);
    utterance.lang = getSpeechLocale(lang);
    utterance.rate = 0.96;

    const voices = window.speechSynthesis.getVoices();
    const match = voices.find(v => v.lang && v.lang.toLowerCase().startsWith(utterance.lang.slice(0, 2).toLowerCase()));
    if (match) utterance.voice = match;

    utterance.onstart = () => {
      if (btnCompanionStopVoice) btnCompanionStopVoice.classList.remove('d-none');
    };
    utterance.onend = () => {
      if (btnCompanionStopVoice) btnCompanionStopVoice.classList.add('d-none');
    };
    utterance.onerror = () => {
      if (btnCompanionStopVoice) btnCompanionStopVoice.classList.add('d-none');
    };

    window.speechSynthesis.speak(utterance);
  }

  // Initialize Web Speech API for Companion
  const CompanionSpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (CompanionSpeechRec && btnCompanionMic) {
    companionRecognition = new CompanionSpeechRec();
    companionRecognition.continuous = false;
    companionRecognition.interimResults = true;

    companionRecognition.onstart = () => {
      companionIsRecording = true;
      btnCompanionMic.classList.add('btn-danger', 'text-white');
      btnCompanionMic.classList.remove('btn-outline-secondary');
      if (btnCompanionStopMic) btnCompanionStopMic.classList.remove('d-none');
      if (companionVoiceWave) companionVoiceWave.classList.remove('d-none');
      showCompanionVoiceStatus(`Listening (${getSpeechLocale(companionLang)})... Speak clearly.`, 'listening', false);
    };

    companionRecognition.onresult = (event) => {
      let transcript = '';
      let isFinal = false;
      for (let i = event.resultIndex; i < event.results.length; i++) {
        transcript += event.results[i][0].transcript;
        if (event.results[i].isFinal) isFinal = true;
      }
      if (companionInput && transcript.trim()) {
        companionInput.value = transcript.trim();
        if (isFinal) {
          showCompanionVoiceStatus('Speech recognized! You can edit the text below before clicking Ask AI.', 'ready', true);
          companionInput.focus();
        } else {
          showCompanionVoiceStatus(`Hearing: "${transcript.trim()}"`, 'listening', false);
        }
      }
    };

    companionRecognition.onerror = (event) => {
      stopCompanionRecordingUI();
      let errMsg = 'Could not recognize speech. Please try again or type your symptoms.';
      if (event.error === 'not-allowed' || event.error === 'service-not-allowed') {
        errMsg = 'Microphone permission denied. Please allow mic access or use text input.';
      } else if (event.error === 'no-speech') {
        errMsg = 'No speech detected. Click Retry and speak close to your microphone.';
      } else if (event.error === 'network') {
        errMsg = 'Speech service network error. Click Retry or continue typing.';
      }
      showCompanionVoiceStatus(errMsg, 'error', false);
    };

    companionRecognition.onend = () => {
      stopCompanionRecordingUI();
    };
  } else if (btnCompanionMic) {
    btnCompanionMic.title = 'Voice recognition unavailable in this browser — text chat fallback active';
    btnCompanionMic.addEventListener('click', () => {
      showCompanionVoiceStatus('Browser speech recognition is unavailable here. Please use the text box below.', 'error', false);
      if (companionInput) companionInput.focus();
    });
  }

  function startCompanionRecording() {
    if (!companionRecognition) return;
    stopCompanionTTS();
    companionRecognition.lang = getSpeechLocale(companionLang);
    try {
      companionRecognition.start();
    } catch (e) {
      showCompanionVoiceStatus('Microphone is busy. Click Retry to start again.', 'error', false);
    }
  }

  function stopCompanionRecordingUI() {
    companionIsRecording = false;
    if (btnCompanionMic) {
      btnCompanionMic.classList.remove('btn-danger', 'text-white');
      btnCompanionMic.classList.add('btn-outline-secondary');
    }
    if (btnCompanionStopMic) btnCompanionStopMic.classList.add('d-none');
    if (companionVoiceWave) companionVoiceWave.classList.add('d-none');
  }

  if (companionRecognition && btnCompanionMic) {
    btnCompanionMic.addEventListener('click', () => {
      if (companionIsRecording) {
        try { companionRecognition.stop(); } catch (e) {}
        stopCompanionRecordingUI();
      } else {
        startCompanionRecording();
      }
    });
  }

  if (btnCompanionStopMic) {
    btnCompanionStopMic.addEventListener('click', () => {
      if (companionRecognition) {
        try { companionRecognition.stop(); } catch (e) {}
      }
      stopCompanionRecordingUI();
      showCompanionVoiceStatus('Recording stopped. Edit recognized text below if needed and click Ask AI.', 'info', true);
    });
  }

  if (btnCompanionRetryMic) {
    btnCompanionRetryMic.addEventListener('click', () => {
      startCompanionRecording();
    });
  }

  if (btnCompanionMuteVoice) {
    btnCompanionMuteVoice.addEventListener('click', () => {
      companionVoiceEnabled = !companionVoiceEnabled;
      if (!companionVoiceEnabled) {
        stopCompanionTTS();
        btnCompanionMuteVoice.innerHTML = '<i class="bi bi-volume-mute-fill text-danger"></i> <span class="d-none d-md-inline">Voice Off</span>';
      } else {
        btnCompanionMuteVoice.innerHTML = '<i class="bi bi-volume-up-fill text-success"></i> <span class="d-none d-md-inline">Voice On</span>';
      }
    });
  }

  if (btnCompanionStopVoice) {
    btnCompanionStopVoice.addEventListener('click', stopCompanionTTS);
  }

  if (companionLangGroup) {
    companionLangGroup.querySelectorAll('.btn-lang').forEach(btn => {
      btn.addEventListener('click', () => {
        companionLangGroup.querySelectorAll('.btn-lang').forEach(b => b.classList.remove('active', 'btn-primary'));
        companionLangGroup.querySelectorAll('.btn-lang').forEach(b => b.classList.add('btn-outline-secondary'));
        btn.classList.add('active', 'btn-primary');
        btn.classList.remove('btn-outline-secondary');
        companionLang = btn.getAttribute('data-lang') || 'en';
      });
    });
  }

  // Suggested Prompts
  document.querySelectorAll('.prompt-chip-hub').forEach(chip => {
    chip.addEventListener('click', () => {
      const text = chip.getAttribute('data-prompt');
      if (text && companionInput) {
        companionInput.value = text;
        companionForm.dispatchEvent(new Event('submit'));
      }
    });
  });

  if (companionForm && companionInput && companionMessages) {
    companionForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      const message = companionInput.value.trim();
      if (!message) return;

      if (companionVoiceStatusBar) companionVoiceStatusBar.classList.add('d-none');

      // Append user bubble
      appendChatBubble('user', message);
      companionInput.value = '';
      companionMessages.scrollTop = companionMessages.scrollHeight;

      // Show typing indicator
      const typingEl = document.createElement('div');
      typingEl.className = 'chat-bubble ai typing-indicator-bubble text-muted';
      typingEl.innerHTML = '<span class="spinner-border spinner-border-sm me-2 text-primary"></span> MediNear AI analyzing health context...';
      companionMessages.appendChild(typingEl);
      companionMessages.scrollTop = companionMessages.scrollHeight;

      try {
        const res = await fetch('/api/health-companion/chat', {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': csrfToken
          },
          body: JSON.stringify({
            message: message,
            language: companionLang,
            family_member_id: document.getElementById('companionFamilySelect')?.value || null
          })
        });

        typingEl.remove();
        const data = await res.json();

        if (data.reply_text) {
          appendAiResponse(data);
          speakCompanionText(data.reply_text, companionLang);
        } else {
          appendChatBubble('ai', data.message || 'I could not process that request. Please try again.');
        }
      } catch (err) {
        typingEl.remove();
        appendChatBubble('ai', 'Error connecting to healthcare service. Please check your network.');
      }
    });
  }

  function appendChatBubble(sender, text) {
    const bubble = document.createElement('div');
    bubble.className = `chat-bubble ${sender}`;
    bubble.textContent = text;
    companionMessages.appendChild(bubble);
    companionMessages.scrollTop = companionMessages.scrollHeight;
  }

  function appendAiResponse(data) {
    const wrapper = document.createElement('div');
    wrapper.className = 'chat-bubble ai';

    // Emergency alert or AI engine provenance pill
    let emergencyAlertHtml = '';
    if (data.is_emergency) {
      emergencyAlertHtml = `
        <div class="alert alert-danger py-2 px-3 mb-2 rounded-3 border-danger fw-bold" style="font-size: 0.85rem;">
          <i class="bi bi-exclamation-octagon-fill text-danger me-1"></i> Acute Emergency Triage Triggered
        </div>
      `;
    } else if (data.response_source) {
      const isIntake = data.response_source === 'guided_symptom_intake';
      const sourceLabel = isIntake
        ? 'Symptom check-in'
        : data.is_fallback ? 'Clinical Rule-Based Fallback' : 'AI-Enhanced Guidance';
      const badgeCls = isIntake
        ? 'bg-info-subtle text-info border border-info-subtle'
        : data.is_fallback ? 'bg-light text-secondary border' : 'bg-primary-subtle text-primary border border-primary-subtle';
      emergencyAlertHtml = `
        <div class="mb-2">
          <span class="badge ${badgeCls}" style="font-size: 0.7rem;">
            <i class="bi ${isIntake ? 'bi-chat-dots' : data.is_fallback ? 'bi-shield-check' : 'bi-stars'} me-1"></i>${sourceLabel}
          </span>
        </div>
      `;
    }

    // Format text paragraphs
    const formattedText = data.reply_text.split('\n\n').map(p => `<p class="mb-2">${escapeHtml(p)}</p>`).join('');

    // Context used pills
    let contextHtml = '';
    if (data.patient_context && (data.patient_context.allergies?.length || data.patient_context.chronic_conditions?.length)) {
      contextHtml = `
        <div class="d-flex flex-wrap gap-1 mt-2 mb-2">
          ${(data.patient_context.allergies || []).map(a => `<span class="context-pill-badge"><i class="bi bi-shield-exclamation text-danger"></i> Allergy: ${escapeHtml(a)}</span>`).join('')}
          ${(data.patient_context.chronic_conditions || []).map(c => `<span class="context-pill-badge"><i class="bi bi-heart-pulse text-info"></i> Condition: ${escapeHtml(c)}</span>`).join('')}
        </div>
      `;
    }

    // Recommended doctors cards
    let doctorsHtml = '';
    if (data.doctors && data.doctors.length > 0) {
      doctorsHtml = `
        <div class="mt-3 pt-2 border-top">
          <div class="fw-bold text-dark mb-2" style="font-size: 0.82rem;">
            <i class="bi bi-person-badge-fill text-primary me-1"></i> Recommended Verified Practitioners in Siliguri:
          </div>
          <div class="row g-2">
            ${data.doctors.slice(0, 2).map(doc => `
              <div class="col-sm-6">
                <div class="p-2 border rounded-3 bg-light d-flex align-items-center justify-content-between gap-2">
                  <div>
                    <div class="fw-semibold text-dark" style="font-size: 0.84rem;">${escapeHtml(doc.name)}</div>
                    <div class="text-muted" style="font-size: 0.74rem;">${escapeHtml(doc.specialty)} &bull; ${escapeHtml(doc.locality || 'Siliguri')}</div>
                  </div>
                  <a href="/health-hub?tab=consultations&doctor_id=${doc.id}" class="btn btn-sm btn-outline-primary py-0 px-2" style="font-size: 0.75rem;">
                    Consult
                  </a>
                </div>
              </div>
            `).join('')}
          </div>
        </div>
      `;
    }

    // Medical disclaimer & TTS controls
    const disclaimerHtml = `
      <div class="mt-2 pt-2 border-top d-flex justify-content-between align-items-center flex-wrap gap-2">
        <div class="text-muted" style="font-size: 0.72rem; line-height: 1.3; flex: 1;">
          <i class="bi bi-info-circle me-1"></i> ${escapeHtml(data.disclaimer || '')}
        </div>
        <div class="d-flex gap-1">
          <button type="button" class="btn btn-sm btn-outline-primary py-0 px-2 btn-hub-speak" title="Listen via Text-to-Speech" style="font-size: 0.74rem;">
            <i class="bi bi-volume-up-fill"></i> Listen
          </button>
          <button type="button" class="btn btn-sm btn-outline-danger py-0 px-2 btn-hub-stop-speak" title="Stop Voice Playback" style="font-size: 0.74rem;">
            <i class="bi bi-stop-circle"></i> Stop
          </button>
        </div>
      </div>
    `;

    wrapper.innerHTML = emergencyAlertHtml + formattedText + contextHtml + doctorsHtml + disclaimerHtml;
    const speakBtn = wrapper.querySelector('.btn-hub-speak');
    const stopBtn = wrapper.querySelector('.btn-hub-stop-speak');
    if (speakBtn) speakBtn.addEventListener('click', () => speakCompanionText(data.reply_text, companionLang));
    if (stopBtn) stopBtn.addEventListener('click', stopCompanionTTS);
    companionMessages.appendChild(wrapper);
    companionMessages.scrollTop = companionMessages.scrollHeight;
  }

  // Profile Update Form
  const profileForm = document.getElementById('editHealthProfileForm');
  if (profileForm) {
    profileForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      const formData = new FormData(profileForm);
      const payload = {
        date_of_birth: formData.get('date_of_birth'),
        gender: formData.get('gender'),
        blood_group: formData.get('blood_group'),
        height_cm: formData.get('height_cm') ? parseFloat(formData.get('height_cm')) : null,
        weight_kg: formData.get('weight_kg') ? parseFloat(formData.get('weight_kg')) : null,
        allergies: (formData.get('allergies') || '').split(',').map(s => s.trim()).filter(Boolean),
        chronic_conditions: (formData.get('chronic_conditions') || '').split(',').map(s => s.trim()).filter(Boolean),
        current_medications: formData.get('current_medications'),
        past_surgeries: formData.get('past_surgeries'),
        emergency_contact_name: formData.get('emergency_contact_name'),
        emergency_contact_phone: formData.get('emergency_contact_phone'),
        emergency_contact_relation: formData.get('emergency_contact_relation')
      };

      try {
        const res = await fetch('/api/health-companion/profile/update', {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': csrfToken
          },
          body: JSON.stringify(payload)
        });
        const data = await res.json();
        if (data.success) {
          showToast('Health profile updated successfully.', 'success');
          const modal = bootstrap.Modal.getInstance(document.getElementById('editProfileModal'));
          if (modal) modal.hide();
          setTimeout(() => window.location.reload(), 800);
        } else {
          showToast(data.message || 'Update failed.', 'danger');
        }
      } catch (err) {
        showToast('Network error updating profile.', 'danger');
      }
    });
  }

  // ---------------------------------------------------------------------------
  // 3. Module 2: Medical Reports Analyzer & Uploader
  // ---------------------------------------------------------------------------
  const uploadReportForm = document.getElementById('uploadReportForm');
  if (uploadReportForm) {
    uploadReportForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      const fileInput = document.getElementById('reportFileInput');
      if (!fileInput || !fileInput.files.length) {
        showToast('Please select a PDF or image medical report file.', 'warning');
        return;
      }

      const file = fileInput.files[0];
      if (file.size > 10 * 1024 * 1024) {
        showToast('File size exceeds the 10MB limit.', 'warning');
        return;
      }

      const submitBtn = document.getElementById('btnSubmitReportUpload');
      if (submitBtn) {
        submitBtn.disabled = true;
        submitBtn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span> Analyzing via PyMuPDF/OCR...';
      }

      const formData = new FormData(uploadReportForm);
      try {
        const res = await fetch('/api/reports/upload', {
          method: 'POST',
          headers: {
            'X-CSRFToken': csrfToken
          },
          body: formData
        });
        const data = await res.json();
        if (data.success) {
          const count = data.report?.total_tests_count ?? 0;
          if (count > 0) {
            showToast(`Analyzed report: ${count} biomarker parameter(s) extracted.`, 'success');
          } else {
            showToast('Report uploaded, but no standard tabular lab values were recognized. Check the file preview in Analysis.', 'warning', 6000);
          }
          const modal = bootstrap.Modal.getInstance(document.getElementById('uploadReportModal'));
          if (modal) modal.hide();
          setTimeout(() => {
            const newUrl = new URL(window.location);
            newUrl.searchParams.set('tab', 'reports');
            window.location.href = newUrl.toString();
          }, 900);
        } else {
          showToast(data.message || 'Upload analysis failed.', 'danger');
          if (submitBtn) {
            submitBtn.disabled = false;
            submitBtn.innerHTML = '<i class="bi bi-cloud-arrow-up-fill me-1"></i> Upload &amp; Analyze';
          }
        }
      } catch (err) {
        showToast('Server connection error while analyzing report.', 'danger');
        if (submitBtn) {
          submitBtn.disabled = false;
          submitBtn.innerHTML = '<i class="bi bi-cloud-arrow-up-fill me-1"></i> Upload &amp; Analyze';
        }
      }
    });
  }

  // View Report Details Modal trigger
  document.querySelectorAll('.btn-view-report-detail').forEach(btn => {
    btn.addEventListener('click', async () => {
      const reportId = btn.getAttribute('data-report-id');
      if (!reportId) return;

      const modalTitle = document.getElementById('reportDetailModalTitle');
      const modalBody = document.getElementById('reportDetailModalBody');
      if (modalTitle) modalTitle.textContent = 'Loading Report...';
      if (modalBody) modalBody.innerHTML = '<div class="text-center py-5"><div class="spinner-border text-primary"></div><p class="mt-2 text-muted">Retrieving diagnostic parameters...</p></div>';

      const modal = new bootstrap.Modal(document.getElementById('reportDetailModal'));
      modal.show();

      try {
        const res = await fetch(`/api/reports/${reportId}`);
        const data = await res.json();
        if (data.success && data.report) {
          renderReportDetailModal(data.report);
        } else {
          if (modalBody) modalBody.innerHTML = `<div class="alert alert-danger">${data.message || 'Report not found.'}</div>`;
        }
      } catch (err) {
        if (modalBody) modalBody.innerHTML = '<div class="alert alert-danger">Error retrieving report details.</div>';
      }
    });
  });

  function renderReportDetailModal(rep) {
    const modalTitle = document.getElementById('reportDetailModalTitle');
    const modalBody = document.getElementById('reportDetailModalBody');
    if (modalTitle) modalTitle.textContent = rep.report_title;

    let resultsRows = '';
    if (rep.results && rep.results.length > 0) {
      resultsRows = rep.results.map(r => {
        let pillClass = 'status-pill normal';
        if (r.status === 'HIGH') pillClass = 'status-pill high';
        else if (r.status === 'LOW') pillClass = 'status-pill low';
        else if (r.status === 'CRITICAL') pillClass = 'status-pill critical';

        return `
          <tr>
            <td>
              <div class="fw-semibold text-dark">${escapeHtml(r.test_name)}</div>
              <div class="text-muted" style="font-size: 0.74rem;">${escapeHtml(r.terminology_explanation || '')}</div>
            </td>
            <td><strong>${escapeHtml(r.value_text)}</strong> ${escapeHtml(r.unit || '')}</td>
            <td><span class="${pillClass}">${escapeHtml(r.status)}</span></td>
            <td class="text-muted" style="font-size: 0.82rem;">${escapeHtml(r.reference_text || '-')}</td>
            <td class="text-muted" style="font-size: 0.78rem;">${escapeHtml(r.clinical_note || '')}</td>
          </tr>
        `;
      }).join('');
    } else {
      resultsRows = '<tr><td colspan="5" class="text-center py-3 text-muted">No standardized laboratory values extracted. Original report preserved.</td></tr>';
    }

    if (modalBody) {
      modalBody.innerHTML = `
        <div class="p-3 bg-light rounded-3 mb-3 border">
          <div class="row g-2" style="font-size: 0.85rem;">
            <div class="col-sm-6"><strong>Patient:</strong> ${escapeHtml(rep.patient_name)}</div>
            <div class="col-sm-6"><strong>Report Date:</strong> ${escapeHtml(rep.report_date || 'N/A')}</div>
            <div class="col-sm-6"><strong>Laboratory:</strong> ${escapeHtml(rep.laboratory_name)}</div>
            <div class="col-sm-6"><strong>OCR Engine:</strong> <span class="badge bg-secondary">${escapeHtml(rep.ocr_engine)}</span></div>
          </div>
        </div>

        <div class="alert alert-info py-2 px-3 mb-3 border-info" style="font-size: 0.85rem;">
          <div class="fw-bold mb-1"><i class="bi bi-stars text-primary me-1"></i> AI Diagnostic Summary:</div>
          <p class="mb-0 text-dark">${escapeHtml(rep.ai_summary || 'Summary unavailable.')}</p>
        </div>

        <div class="table-responsive mb-3 border rounded-3">
          <table class="table table-hover align-middle mb-0" style="font-size: 0.84rem;">
            <thead class="table-light">
              <tr>
                <th>Test Parameter</th>
                <th>Result</th>
                <th>Status</th>
                <th>Reference Range</th>
                <th>Clinical Note</th>
              </tr>
            </thead>
            <tbody>
              ${resultsRows}
            </tbody>
          </table>
        </div>

        <div class="d-flex justify-content-between align-items-center flex-wrap gap-2 pt-2 border-top mb-2">
          <div class="d-flex gap-2 flex-wrap">
            <a href="/reports/file/${rep.id}" target="_blank" class="btn btn-sm btn-outline-dark">
              <i class="bi bi-file-earmark-arrow-down me-1"></i> View Original File
            </a>
            <button type="button" class="btn btn-sm btn-outline-primary" id="btnReanalyzeReport" data-report-id="${rep.id}">
              <i class="bi bi-arrow-clockwise me-1"></i> Re-Analyze File
            </button>
            <button type="button" class="btn btn-sm btn-outline-danger" id="btnDeleteReport" data-report-id="${rep.id}">
              <i class="bi bi-trash3 me-1"></i> Delete
            </button>
          </div>
          <button type="button" class="btn btn-sm btn-primary" onclick="window.print()">
            <i class="bi bi-printer me-1"></i> Print Summary
          </button>
        </div>

        ${rep.extracted_text_preview ? `
          <details class="mt-2 bg-light border rounded-3 p-2">
            <summary class="small fw-semibold text-secondary" style="cursor: pointer;">
              <i class="bi bi-file-text me-1"></i> View Raw Extracted OCR / PDF Text
            </summary>
            <pre class="mb-0 mt-2 p-2 bg-white border rounded small" style="max-height: 180px; overflow-y: auto; white-space: pre-wrap; font-size: 0.76rem;">${escapeHtml(rep.extracted_text_preview)}</pre>
          </details>
        ` : ''}
      `;

      const reanalyzeBtn = document.getElementById('btnReanalyzeReport');
      if (reanalyzeBtn) {
        reanalyzeBtn.addEventListener('click', async () => {
          reanalyzeBtn.disabled = true;
          reanalyzeBtn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span> Re-analyzing...';
          try {
            const r = await fetch(`/api/reports/${rep.id}/reanalyze`, {
              method: 'POST',
              headers: { 'X-CSRFToken': csrfToken }
            });
            const j = await r.json();
            if (j.success && j.report) {
              showToast(j.message || 'Report re-analyzed.', 'success');
              renderReportDetailModal(j.report);
            } else {
              showToast(j.message || 'Re-analysis failed.', 'danger');
            }
          } catch (err) {
            showToast('Network error during re-analysis.', 'danger');
          }
        });
      }

      const deleteBtn = document.getElementById('btnDeleteReport');
      if (deleteBtn) {
        deleteBtn.addEventListener('click', async () => {
          const ok = window.medinearConfirm
            ? await window.medinearConfirm('Delete this medical report permanently?', 'Delete Medical Report', 'Delete', 'btn-danger')
            : true;
          if (!ok) return;
          deleteBtn.disabled = true;
          try {
            const r = await fetch(`/api/reports/${rep.id}`, {
              method: 'DELETE',
              headers: { 'X-CSRFToken': csrfToken }
            });
            const j = await r.json();
            if (j.success) {
              showToast('Report deleted.', 'info');
              setTimeout(() => {
                const newUrl = new URL(window.location);
                newUrl.searchParams.set('tab', 'reports');
                window.location.href = newUrl.toString();
              }, 500);
            } else {
              showToast(j.message || 'Could not delete report.', 'danger');
              deleteBtn.disabled = false;
            }
          } catch (err) {
            showToast('Network error deleting report.', 'danger');
            deleteBtn.disabled = false;
          }
        });
      }
    }
  }

  // Report Trends Chart (Chart.js)
  let trendChartInstance = null;
  const trendSelect = document.getElementById('trendBiomarkerSelect');
  if (trendSelect) {
    trendSelect.addEventListener('change', () => {
      loadReportTrends(trendSelect.value);
    });
  }

  async function loadReportTrends(markerName = 'Total Cholesterol') {
    const canvas = document.getElementById('reportTrendCanvas');
    if (!canvas || typeof Chart === 'undefined') return;

    try {
      const res = await fetch(`/api/reports/compare?test_name=${encodeURIComponent(markerName)}`);
      const data = await res.json();
      if (!data.trends || data.trends.length === 0) {
        if (trendChartInstance) {
          trendChartInstance.destroy();
          trendChartInstance = null;
        }
        return;
      }

      const labels = data.trends.map(t => t.date);
      const values = data.trends.map(t => t.measured_value);
      const unit = data.trends[0]?.unit || '';

      if (trendChartInstance) {
        trendChartInstance.destroy();
      }

      trendChartInstance = new Chart(canvas, {
        type: 'line',
        data: {
          labels: labels,
          datasets: [{
            label: `${markerName} (${unit})`,
            data: values,
            borderColor: '#0284c7',
            backgroundColor: 'rgba(2, 132, 199, 0.1)',
            fill: true,
            tension: 0.3,
            pointBackgroundColor: '#0284c7',
            pointRadius: 5
          }]
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          plugins: {
            legend: { display: true, position: 'top' },
            tooltip: {
              callbacks: {
                label: (ctx) => `${ctx.dataset.label}: ${ctx.raw} ${unit}`
              }
            }
          },
          scales: {
            y: {
              beginAtZero: false,
              title: { display: true, text: unit }
            }
          }
        }
      });
    } catch (e) {
      console.warn('Could not load biomarker trends chart:', e);
    }
  }

  // ---------------------------------------------------------------------------
  // 4. Module 3: Family Health Management
  // ---------------------------------------------------------------------------
  const addFamilyForm = document.getElementById('addFamilyMemberForm');
  if (addFamilyForm) {
    addFamilyForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      const formData = new FormData(addFamilyForm);
      const payload = {
        name: formData.get('name'),
        relationship: formData.get('relationship'),
        gender: formData.get('gender'),
        date_of_birth: formData.get('date_of_birth'),
        blood_group: formData.get('blood_group'),
        emergency_phone: formData.get('emergency_phone'),
        allergies: (formData.get('allergies') || '').split(',').map(s => s.trim()).filter(Boolean),
        chronic_conditions: (formData.get('chronic_conditions') || '').split(',').map(s => s.trim()).filter(Boolean),
        notes: formData.get('notes')
      };

      try {
        const res = await fetch('/api/family/members/add', {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': csrfToken
          },
          body: JSON.stringify(payload)
        });
        const data = await res.json();
        if (data.success) {
          showToast('Family member profile created.', 'success');
          const modal = bootstrap.Modal.getInstance(document.getElementById('addFamilyMemberModal'));
          if (modal) modal.hide();
          setTimeout(() => {
            const newUrl = new URL(window.location);
            newUrl.searchParams.set('tab', 'family');
            window.location.href = newUrl.toString();
          }, 800);
        } else {
          showToast(data.message || 'Creation failed.', 'danger');
        }
      } catch (err) {
        showToast('Network error adding family member.', 'danger');
      }
    });
  }

  // Delete family member
  document.querySelectorAll('.btn-delete-family-member').forEach(btn => {
    btn.addEventListener('click', async () => {
      const memberId = btn.getAttribute('data-member-id');
      const memberName = btn.getAttribute('data-member-name') || 'this member';
      if (!memberId) return;

      const ok = window.medinearConfirm
        ? await window.medinearConfirm(
            `Are you sure you want to remove ${memberName} from your family healthcare group? All associated records will be detached.`,
            'Remove Family Member',
            'Remove',
            'btn-danger'
          )
        : true;
      if (!ok) return;

      try {
        const res = await fetch(`/api/family/members/${memberId}/delete`, {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': csrfToken
          }
        });
        const data = await res.json();
        if (data.success) {
          showToast('Family profile removed.', 'info');
          setTimeout(() => window.location.reload(), 600);
        } else {
          showToast(data.message || 'Delete operation failed.', 'danger');
        }
      } catch (err) {
        showToast('Network error deleting family profile.', 'danger');
      }
    });
  });

  // Toggle family permissions
  document.querySelectorAll('.family-perm-switch').forEach(toggle => {
    toggle.addEventListener('change', async () => {
      const memberId = toggle.getAttribute('data-member-id');
      const permKey = toggle.getAttribute('data-perm');
      const isChecked = toggle.checked;

      const payload = {};
      payload[permKey] = isChecked;

      try {
        const res = await fetch(`/api/family/members/${memberId}/permissions`, {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': csrfToken
          },
          body: JSON.stringify(payload)
        });
        const data = await res.json();
        if (data.success) {
          showToast('Access permissions updated.', 'success');
        } else {
          showToast(data.message || 'Permission update failed.', 'warning');
          toggle.checked = !isChecked;
        }
      } catch (err) {
        showToast('Network error updating permissions.', 'danger');
        toggle.checked = !isChecked;
      }
    });
  });

  // ---------------------------------------------------------------------------
  // 5. Module 4: Smart Medicine Reminder
  // ---------------------------------------------------------------------------
  // Action buttons: Taken / Skipped
  document.querySelectorAll('.btn-dose-action').forEach(btn => {
    btn.addEventListener('click', async () => {
      const doseId = btn.getAttribute('data-dose-id');
      const action = btn.getAttribute('data-action');
      if (!doseId || !action) return;

      btn.disabled = true;
      try {
        const res = await fetch(`/api/reminders/doses/${doseId}/status`, {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': csrfToken
          },
          body: JSON.stringify({ action: action })
        });
        const data = await res.json();
        if (data.success) {
          showToast(data.message || `Dose marked as ${action}.`, 'success');
          // Update UI card directly
          const card = document.getElementById(`doseCard-${doseId}`);
          if (card) {
            if (action === 'TAKEN') {
              card.className = 'dose-slot-card taken';
              card.querySelector('.dose-status-badge').innerHTML = '<span class="badge bg-success"><i class="bi bi-check2-circle"></i> Taken</span>';
            } else if (action === 'SKIPPED') {
              card.className = 'dose-slot-card missed';
              card.querySelector('.dose-status-badge').innerHTML = '<span class="badge bg-secondary">Skipped</span>';
            }
          }
          if (data.is_refill_needed) {
            showToast(`Refill alert: ${data.remaining_quantity} doses remaining.`, 'warning');
          }
        } else {
          showToast(data.message || 'Could not update dose.', 'danger');
          btn.disabled = false;
        }
      } catch (err) {
        showToast('Network error updating medication dose.', 'danger');
        btn.disabled = false;
      }
    });
  });

  // Add new medicine schedule form
  const addScheduleForm = document.getElementById('addMedicineScheduleForm');
  if (addScheduleForm) {
    addScheduleForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      const formData = new FormData(addScheduleForm);
      const payload = {
        medicine_name: formData.get('medicine_name'),
        dosage: formData.get('dosage'),
        instructions: formData.get('instructions'),
        start_date: formData.get('start_date'),
        end_date: formData.get('end_date') || null,
        schedule_morning: formData.get('schedule_morning') === 'on',
        morning_time: formData.get('morning_time') || '08:00',
        schedule_afternoon: formData.get('schedule_afternoon') === 'on',
        afternoon_time: formData.get('afternoon_time') || '13:00',
        schedule_night: formData.get('schedule_night') === 'on',
        night_time: formData.get('night_time') || '20:30',
        total_quantity: parseInt(formData.get('total_quantity') || '30'),
        refill_threshold: parseInt(formData.get('refill_threshold') || '5'),
        family_member_id: formData.get('family_member_id') ? parseInt(formData.get('family_member_id')) : null
      };

      try {
        const res = await fetch('/api/reminders/schedules/add', {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': csrfToken
          },
          body: JSON.stringify(payload)
        });
        const data = await res.json();
        if (data.success) {
          showToast('Medication schedule configured.', 'success');
          const modal = bootstrap.Modal.getInstance(document.getElementById('addScheduleModal'));
          if (modal) modal.hide();
          setTimeout(() => {
            const newUrl = new URL(window.location);
            newUrl.searchParams.set('tab', 'reminders');
            window.location.href = newUrl.toString();
          }, 800);
        } else {
          showToast(data.message || 'Schedule configuration failed.', 'danger');
        }
      } catch (err) {
        showToast('Network error saving medication schedule.', 'danger');
      }
    });
  }

  // ---------------------------------------------------------------------------
  // 6. Module 5: Video Consultation Booking
  // ---------------------------------------------------------------------------
  const bookVideoForm = document.getElementById('bookVideoConsultationForm');
  if (bookVideoForm) {
    bookVideoForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      const formData = new FormData(bookVideoForm);
      const payload = {
        doctor_id: parseInt(formData.get('doctor_id')),
        appointment_date: formData.get('appointment_date'),
        time_slot: formData.get('time_slot'),
        symptoms: formData.get('symptoms'),
        family_member_id: formData.get('family_member_id') ? parseInt(formData.get('family_member_id')) : null
      };

      const btn = document.getElementById('btnSubmitBookVideo');
      if (btn) btn.disabled = true;

      try {
        const res = await fetch('/api/video/consultations/book', {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': csrfToken
          },
          body: JSON.stringify(payload)
        });
        const data = await res.json();
        if (data.success) {
          showToast('Video consultation scheduled. Room generated.', 'success');
          const modal = bootstrap.Modal.getInstance(document.getElementById('bookVideoModal'));
          if (modal) modal.hide();
          setTimeout(() => {
            window.location.href = `/video/room/${data.session.room_id}`;
          }, 900);
        } else {
          showToast(data.message || 'Consultation booking failed.', 'danger');
          if (btn) btn.disabled = false;
        }
      } catch (err) {
        showToast('Network error booking video consultation.', 'danger');
        if (btn) btn.disabled = false;
      }
    });
  }

  // ---------------------------------------------------------------------------
  // 7. Module 6: Health History Timeline
  // ---------------------------------------------------------------------------
  async function loadHealthHistory() {
    const timelineEl = document.getElementById('healthHistoryTimeline');
    if (!timelineEl) return;

    try {
      const res = await fetch('/api/health-history');
      const data = await res.json();
      if (!data.events || data.events.length === 0) {
        timelineEl.innerHTML = '<div class="text-center py-4 text-muted"><i class="bi bi-calendar-x fs-3 d-block mb-2"></i>No recorded health milestones yet.</div>';
        return;
      }

      timelineEl.innerHTML = data.events.map(ev => {
        let badgeColor = 'bg-primary';
        let icon = 'bi-circle-fill';
        if (ev.type === 'report') { badgeColor = 'bg-info'; icon = 'bi-file-earmark-medical'; }
        else if (ev.type === 'consultation') { badgeColor = 'bg-danger'; icon = 'bi-camera-video'; }
        else if (ev.type === 'prescription') { badgeColor = 'bg-success'; icon = 'bi-prescription2'; }
        else if (ev.type === 'dose') { badgeColor = 'bg-warning text-dark'; icon = 'bi-capsule'; }

        return `
          <div class="timeline-item">
            <div class="timeline-dot"><i class="bi ${icon} text-primary" style="font-size: 0.6rem;"></i></div>
            <div class="card p-3 border shadow-sm rounded-3">
              <div class="d-flex justify-content-between align-items-center mb-1">
                <span class="badge ${badgeColor}">${escapeHtml(ev.category || ev.type)}</span>
                <span class="text-muted" style="font-size: 0.78rem;">${escapeHtml(ev.date || '')}</span>
              </div>
              <h6 class="fw-bold mb-1">${escapeHtml(ev.title)}</h6>
              <p class="text-secondary mb-0" style="font-size: 0.85rem;">${escapeHtml(ev.description || '')}</p>
            </div>
          </div>
        `;
      }).join('');
    } catch (e) {
      console.warn('Could not load health history:', e);
    }
  }

  // Helper utility functions
  function showToast(msg, type = 'info') {
    let container = document.getElementById('hubToastContainer');
    if (!container) {
      container = document.createElement('div');
      container.id = 'hubToastContainer';
      container.className = 'toast-container position-fixed bottom-0 end-0 p-3';
      container.style.zIndex = '1090';
      document.body.appendChild(container);
    }

    const toastEl = document.createElement('div');
    toastEl.className = `toast align-items-center text-bg-${type} border-0 show shadow-lg mb-2`;
    toastEl.setAttribute('role', 'alert');
    toastEl.innerHTML = `
      <div class="d-flex">
        <div class="toast-body">${escapeHtml(msg)}</div>
        <button type="button" class="btn-close btn-close-white me-2 m-auto" data-bs-dismiss="toast"></button>
      </div>
    `;
    container.appendChild(toastEl);
    setTimeout(() => {
      toastEl.classList.remove('show');
      toastEl.remove();
    }, 4500);
  }

  function escapeHtml(str) {
    if (!str) return '';
    return String(str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#039;');
  }
}

