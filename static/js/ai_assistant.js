/**
 * MediNear AI 2.0 — Voice AI Health Assistant & Specialty Triage (ai_assistant.js)
 * Features:
 * - Web Speech API Speech-to-Text (English, Hindi, Bengali)
 * - Animated Voice Listening Soundwave
 * - Web SpeechSynthesis Text-to-Speech (with Replay & Mute controls)
 * - Clinical non-diagnostic triage and Siliguri specialist matching
 */

document.addEventListener('DOMContentLoaded', () => {
  initAiAssistant();
});

function initAiAssistant() {
  const form = document.getElementById('aiChatInputForm');
  const input = document.getElementById('aiUserInput');
  const chatFlow = document.getElementById('chatMessagesFlow');
  const typingIndicator = document.getElementById('aiTypingIndicator');
  const clearBtn = document.getElementById('btnClearChat');
  const langToggleGroup = document.getElementById('langToggleGroup');
  const promptsTray = document.getElementById('suggestedPromptsTray');
  const btnVoiceInput = document.getElementById('btnVoiceInput');
  const voiceWaveContainer = document.getElementById('voiceWaveContainer');
  const aiVoiceWaveBars = document.getElementById('aiVoiceWaveBars');
  const aiVoiceStatusText = document.getElementById('aiVoiceStatusText');
  const aiVoiceEditHint = document.getElementById('aiVoiceEditHint');
  const btnStopRecording = document.getElementById('btnStopRecording');
  const btnRetryVoice = document.getElementById('btnRetryVoice');
  const btnMuteVoice = document.getElementById('btnMuteVoice');
  const btnStopVoice = document.getElementById('btnStopVoice');

  let currentLang = 'en'; // 'en', 'hi', 'hinglish', or 'bn'
  let isRecording = false;
  let isVoiceMuted = false;
  let recognition = null;

  function getRecognitionLocale(lang) {
    if (lang === 'hi') return 'hi-IN';
    if (lang === 'bn') return 'bn-IN';
    return 'en-IN';
  }

  // Setup Web Speech Recognition
  const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (SpeechRecognition) {
    recognition = new SpeechRecognition();
    recognition.continuous = false;
    recognition.interimResults = true;

    recognition.onstart = () => {
      isRecording = true;
      if (btnVoiceInput) {
        btnVoiceInput.classList.add('recording');
        btnVoiceInput.setAttribute('title', 'Listening... Click to stop');
      }
      if (voiceWaveContainer) voiceWaveContainer.classList.remove('d-none');
      if (aiVoiceWaveBars) aiVoiceWaveBars.classList.remove('d-none');
      if (btnStopRecording) btnStopRecording.classList.remove('d-none');
      if (btnRetryVoice) btnRetryVoice.classList.add('d-none');
      if (aiVoiceEditHint) aiVoiceEditHint.classList.add('d-none');
      if (aiVoiceStatusText) {
        aiVoiceStatusText.className = 'text-danger fw-bold small';
        aiVoiceStatusText.textContent = `Listening (${getRecognitionLocale(currentLang)})... Speak your symptoms clearly`;
      }
    };

    recognition.onresult = (event) => {
      let transcript = '';
      let isFinal = false;
      for (let i = event.resultIndex; i < event.results.length; i++) {
        transcript += event.results[i][0].transcript;
        if (event.results[i].isFinal) isFinal = true;
      }
      if (input && transcript.trim()) {
        input.value = transcript.trim();
        if (isFinal) {
          if (aiVoiceStatusText) {
            aiVoiceStatusText.className = 'text-success fw-bold small';
            aiVoiceStatusText.textContent = 'Speech recognized! Review or edit below before sending.';
          }
          if (aiVoiceEditHint) aiVoiceEditHint.classList.remove('d-none');
          input.focus();
        } else if (aiVoiceStatusText) {
          aiVoiceStatusText.textContent = `Recognizing: "${transcript.trim()}"`;
        }
      }
    };

    recognition.onerror = (event) => {
      console.warn('Speech recognition error:', event.error);
      stopRecording(false);
      if (voiceWaveContainer) voiceWaveContainer.classList.remove('d-none');
      if (aiVoiceWaveBars) aiVoiceWaveBars.classList.add('d-none');
      if (btnStopRecording) btnStopRecording.classList.add('d-none');
      if (btnRetryVoice) btnRetryVoice.classList.remove('d-none');
      if (aiVoiceStatusText) {
        aiVoiceStatusText.className = 'text-danger fw-bold small';
        if (event.error === 'not-allowed' || event.error === 'service-not-allowed') {
          aiVoiceStatusText.textContent = 'Microphone permission denied. Enable mic permission or type your symptoms.';
        } else if (event.error === 'no-speech') {
          aiVoiceStatusText.textContent = 'No speech detected. Click Retry and speak near your mic.';
        } else {
          aiVoiceStatusText.textContent = 'Speech recognition failed. Click Retry or continue typing.';
        }
      }
    };

    recognition.onend = () => {
      stopRecording(true);
    };
  } else {
    if (btnVoiceInput) {
      btnVoiceInput.setAttribute('title', 'Voice input unavailable in this browser — text chat active.');
      btnVoiceInput.addEventListener('click', () => {
        if (voiceWaveContainer) voiceWaveContainer.classList.remove('d-none');
        if (aiVoiceWaveBars) aiVoiceWaveBars.classList.add('d-none');
        if (btnStopRecording) btnStopRecording.classList.add('d-none');
        if (aiVoiceStatusText) {
          aiVoiceStatusText.className = 'text-warning-emphasis fw-bold small';
          aiVoiceStatusText.textContent = 'Speech recognition is unavailable in this browser. Text chat fallback is active.';
        }
        if (input) input.focus();
      });
    }
  }

  function startRecording() {
    if (!recognition) return;
    stopVoicePlayback();
    recognition.lang = getRecognitionLocale(currentLang);
    try {
      recognition.start();
    } catch (e) {
      console.warn('Recognition start error:', e);
    }
  }

  function stopRecording(keepPreviewVisible = true) {
    isRecording = false;
    if (btnVoiceInput) {
      btnVoiceInput.classList.remove('recording');
      btnVoiceInput.setAttribute('title', 'Speak your symptoms (Voice AI)');
    }
    if (aiVoiceWaveBars) aiVoiceWaveBars.classList.add('d-none');
    if (btnStopRecording) btnStopRecording.classList.add('d-none');
    if (!keepPreviewVisible && voiceWaveContainer) {
      voiceWaveContainer.classList.add('d-none');
    }
    if (recognition) {
      try { recognition.stop(); } catch (e) {}
    }
  }

  if (recognition && btnVoiceInput) {
    btnVoiceInput.addEventListener('click', () => {
      if (isRecording) {
        stopRecording(true);
      } else {
        startRecording();
      }
    });
  }

  if (btnStopRecording) {
    btnStopRecording.addEventListener('click', () => {
      stopRecording(true);
      if (aiVoiceStatusText) {
        aiVoiceStatusText.className = 'text-primary fw-bold small';
        aiVoiceStatusText.textContent = 'Recording stopped. Edit recognized text below if needed and click Send.';
      }
      if (aiVoiceEditHint) aiVoiceEditHint.classList.remove('d-none');
    });
  }

  if (btnRetryVoice) {
    btnRetryVoice.addEventListener('click', () => {
      startRecording();
    });
  }

  function stopVoicePlayback() {
    if (window.speechSynthesis) {
      window.speechSynthesis.cancel();
    }
    if (btnStopVoice) btnStopVoice.classList.add('d-none');
  }

  if (btnStopVoice) {
    btnStopVoice.addEventListener('click', stopVoicePlayback);
  }

  // Voice Mute Toggle
  if (btnMuteVoice) {
    btnMuteVoice.addEventListener('click', () => {
      isVoiceMuted = !isVoiceMuted;
      if (isVoiceMuted) {
        stopVoicePlayback();
        btnMuteVoice.innerHTML = '<i class="bi bi-volume-mute-fill text-danger"></i>';
        btnMuteVoice.setAttribute('title', 'Voice Muted (Click to Unmute)');
      } else {
        btnMuteVoice.innerHTML = '<i class="bi bi-volume-up-fill text-success"></i>';
        btnMuteVoice.setAttribute('title', 'Voice Active (Click to Mute)');
      }
    });
  }

  // Text-To-Speech Synthesis function
  function speakResponseText(text, lang = 'en') {
    if (isVoiceMuted || !window.speechSynthesis) return;

    stopVoicePlayback();
    const cleanText = (text || '').replace(/<[^>]*>/g, ' ').replace(/\s+/g, ' ').trim();
    if (!cleanText) return;

    const utterance = new SpeechSynthesisUtterance(cleanText);
    utterance.rate = 0.95;
    utterance.pitch = 1.0;
    utterance.lang = getRecognitionLocale(lang);

    const voices = window.speechSynthesis.getVoices();
    const matchedVoice = voices.find(v => v.lang && v.lang.toLowerCase().startsWith(utterance.lang.slice(0, 2).toLowerCase()));
    if (matchedVoice) {
      utterance.voice = matchedVoice;
    }

    utterance.onstart = () => {
      if (btnStopVoice) btnStopVoice.classList.remove('d-none');
    };
    utterance.onend = () => {
      if (btnStopVoice) btnStopVoice.classList.add('d-none');
    };
    utterance.onerror = () => {
      if (btnStopVoice) btnStopVoice.classList.add('d-none');
    };

    window.speechSynthesis.speak(utterance);
  }

  // Language toggle handling
  if (langToggleGroup) {
    langToggleGroup.querySelectorAll('.lang-btn').forEach(btn => {
      btn.addEventListener('click', () => {
        langToggleGroup.querySelectorAll('.lang-btn').forEach(b => b.classList.remove('active'));
        btn.classList.add('active');
        currentLang = btn.getAttribute('data-lang') || 'en';
        updatePromptsLanguage(currentLang);
      });
    });
  }

  function updatePromptsLanguage(lang) {
    if (!promptsTray || !input) return;

    if (lang === 'hi') {
      input.placeholder = "अपने लक्षण बोलें या टाइप करें (उदा. 'मुझे तीन दिन से बुखार है')...";
      promptsTray.innerHTML = `
        <span class="text-muted fw-semibold me-1" style="font-size: 0.78rem;">सुझाव:</span>
        <button type="button" class="prompt-chip" data-prompt="सिलीगुड़ी में त्वचा विशेषज्ञ (Dermatologist) खोजें">
          <i class="bi bi-hand-dots"></i> त्वचा विशेषज्ञ (Dermatologist)
        </button>
        <button type="button" class="prompt-chip" data-prompt="दांत के दर्द के लिए डेंटिस्ट खोजें">
          <i class="bi bi-bandaid"></i> डेंटिस्ट खोजें
        </button>
        <button type="button" class="prompt-chip" data-prompt="सिलीगुड़ी में 24/7 आपातकालीन अस्पताल">
          <i class="bi bi-hospital"></i> 24/7 अस्पताल (NBMCH)
        </button>
        <button type="button" class="prompt-chip" data-prompt="सीने में तेज दर्द और सांस लेने में तकलीफ">
          <i class="bi bi-exclamation-triangle-fill text-danger"></i> आपातकालीन छाती दर्द
        </button>
        <button type="button" class="prompt-chip" data-prompt="दो दिन से बुखार और सिरदर्द">
          <i class="bi bi-thermometer-half"></i> सामान्य चिकित्सक
        </button>
      `;
    } else if (lang === 'bn') {
      input.placeholder = "আপনার উপসর্গ বলুন বা টাইপ করুন (উদা. 'জ্বর ও কাশি')...";
      promptsTray.innerHTML = `
        <span class="text-muted fw-semibold me-1" style="font-size: 0.78rem;">পরামর্শ:</span>
        <button type="button" class="prompt-chip" data-prompt="শিলিগুড়িতে ত্বকের ডাক্তার (Dermatologist) খুঁজুন">
          <i class="bi bi-hand-dots"></i> চর্মরোগ বিশেষজ্ঞ
        </button>
        <button type="button" class="prompt-chip" data-prompt="দাঁতের ব্যথার জন্য ডেন্টিস্ট">
          <i class="bi bi-bandaid"></i> ডেন্টিস্ট
        </button>
        <button type="button" class="prompt-chip" data-prompt="শিলিগুড়িতে ২৪/৭ জরুরি হাসপাতাল">
          <i class="bi bi-hospital"></i> ২৪/৭ হাসপাতাল
        </button>
      `;
    } else {
      input.placeholder = "Speak or type symptoms (e.g. 'fever for three days and weakness')...";
      promptsTray.innerHTML = `
        <span class="text-muted fw-semibold me-1" style="font-size: 0.78rem;">Suggested:</span>
        <button type="button" class="prompt-chip" data-prompt="Find a dermatologist near me">
          <i class="bi bi-hand-dots"></i> Find a Dermatologist
        </button>
        <button type="button" class="prompt-chip" data-prompt="Emergency hospital near Matigara">
          <i class="bi bi-hospital"></i> Emergency Hospital
        </button>
        <button type="button" class="prompt-chip" data-prompt="Child doctor near Sevoke Road">
          <i class="bi bi-heart-pulse"></i> Child Doctor (Pediatrician)
        </button>
        <button type="button" class="prompt-chip" data-prompt="I have sudden acute chest pain and shortness of breath">
          <i class="bi bi-exclamation-triangle-fill text-danger"></i> Emergency Chest Pain
        </button>
        <button type="button" class="prompt-chip" data-prompt="24x7 pharmacy in Siliguri with paracetamol">
          <i class="bi bi-capsule"></i> 24x7 Pharmacy
        </button>
      `;
    }

    attachPromptChipListeners();
  }

  function attachPromptChipListeners() {
    if (!promptsTray) return;
    promptsTray.querySelectorAll('.prompt-chip').forEach(chip => {
      chip.addEventListener('click', () => {
        const promptText = chip.getAttribute('data-prompt');
        if (input && promptText) {
          input.value = promptText;
          form.dispatchEvent(new Event('submit'));
        }
      });
    });
  }

  attachPromptChipListeners();

  // Clear Chat
  if (clearBtn) {
    clearBtn.addEventListener('click', () => {
      window.speechSynthesis && window.speechSynthesis.cancel();
      chatFlow.innerHTML = `
        <div class="chat-bubble-wrap chat-bubble-ai">
          <div class="chat-avatar-icon ai"><i class="bi bi-stars"></i></div>
          <div class="chat-bubble-content">
            <p class="mb-2 fw-semibold text-dark">Conversation cleared.</p>
            <p class="mb-0 text-secondary">How can I assist your Siliguri healthcare navigation today? You can speak or type your symptoms.</p>
          </div>
        </div>
      `;
    });
  }

  // Form submission
  if (form) {
    form.addEventListener('submit', async (e) => {
      e.preventDefault();
      const userText = (input.value || '').trim();
      if (!userText) return;

      appendUserBubble(userText);
      input.value = '';

      if (typingIndicator) typingIndicator.classList.remove('d-none');
      scrollChatToBottom();

      const loc = window.MediNearLocation ? window.MediNearLocation.get() : { locality: 'Siliguri', lat: null, lng: null };

      try {
        const response = await fetch('/api/ai-chat', {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': window.getCsrfToken ? window.getCsrfToken() : ''
          },
          body: JSON.stringify({
            message: userText,
            language: currentLang,
            user_lat: loc.lat || null,
            user_lng: loc.lng || null,
            locality: loc.locality || 'Siliguri'
          })
        });

        if (!response.ok) {
          throw new Error(`HTTP error! status: ${response.status}`);
        }

        const data = await response.json();

        setTimeout(() => {
          if (typingIndicator) typingIndicator.classList.add('d-none');
          appendAssistantBubble(data);
          scrollChatToBottom();
          speakResponseText(data.reply_text, currentLang);
        }, 350);

      } catch (err) {
        console.warn('Backend /api/ai-chat error, executing safe fallback engine:', err);
        setTimeout(() => {
          if (typingIndicator) typingIndicator.classList.add('d-none');
          const fallbackData = getOfflineTriageResponse(userText, currentLang);
          appendAssistantBubble(fallbackData);
          scrollChatToBottom();
          speakResponseText(fallbackData.reply_text, currentLang);
        }, 350);
      }
    });
  }

  function appendUserBubble(text) {
    const bubble = document.createElement('div');
    bubble.className = 'chat-bubble-wrap chat-bubble-user';
    bubble.innerHTML = `
      <div class="chat-avatar-icon user"><i class="bi bi-person-fill"></i></div>
      <div class="chat-bubble-content">
        <p class="mb-0">${escapeHtml(text)}</p>
      </div>
    `;
    chatFlow.appendChild(bubble);
  }

  function appendAssistantBubble(data) {
    const bubble = document.createElement('div');
    bubble.className = 'chat-bubble-wrap chat-bubble-ai';

    let extraHtml = '';

    // Emergency red-flag alert
    if (data.is_emergency) {
      extraHtml += `
        <div class="red-flag-warning mt-3">
          <div class="d-flex align-items-center gap-2 mb-1 fw-bold text-danger">
            <i class="bi bi-exclamation-triangle-fill fs-5"></i>
            <span>URGENT MEDICAL ADVISORY</span>
          </div>
          <div style="font-size: 0.88rem;">${data.emergency_note || 'These symptoms may require immediate acute medical evaluation. Please do not wait for an online appointment.'}</div>
          <div class="mt-3 d-flex gap-2 flex-wrap">
            <a href="tel:108" class="btn btn-danger btn-sm"><i class="bi bi-telephone-fill"></i> Call Ambulance 108</a>
            <a href="/hospitals" class="btn btn-outline-danger btn-sm"><i class="bi bi-hospital"></i> Locate Siliguri Emergency Hospitals</a>
          </div>
        </div>
      `;
    }

    // Recommended specialty card
    if (data.recommended_specialty) {
      extraHtml += `
        <div class="ai-recommendation-card mt-3">
          <div>
            <div class="text-uppercase text-muted fw-bold" style="font-size: 0.72rem;">Suggested Medical Specialty</div>
            <div class="fw-bold text-dark fs-6">${data.recommended_specialty}</div>
            <div class="text-muted small">${data.specialty_reason || 'Matches your described health concern'}</div>
          </div>
          <a href="/doctors?specialty=${encodeURIComponent(data.recommended_specialty)}" class="btn btn-primary-teal btn-sm text-nowrap">
            <i class="bi bi-search"></i> View Doctors
          </a>
        </div>
      `;
    }

    // Matched Doctor in Siliguri
    if (data.doctor) {
      const doc = data.doctor;
      const distBadge = doc.distance_km ? `<span class="badge bg-light text-primary border"><i class="bi bi-geo-alt"></i> ~${parseFloat(doc.distance_km).toFixed(1)} km</span>` : '';
      extraHtml += `
        <div class="border rounded-3 p-3 bg-white shadow-sm mt-3">
          <div class="d-flex justify-content-between align-items-start mb-2">
            <div>
              <span class="badge bg-primary-subtle text-primary mb-1">${doc.specialty}</span>
              <h6 class="fw-bold text-dark mb-0">${doc.name}</h6>
              <div class="text-muted small">${doc.clinic}, ${doc.locality}, Siliguri</div>
            </div>
            ${distBadge}
          </div>
          <div class="d-flex align-items-center justify-content-between pt-2 border-top mt-2">
            <span class="text-muted small">Fee: <strong class="text-dark">${doc.fee || '₹500'}</strong></span>
            <div class="d-flex gap-2">
              <a href="${doc.directions_url}" target="_blank" rel="noopener noreferrer" class="btn btn-outline-secondary btn-sm py-1 px-2">
                <i class="bi bi-cursor-fill"></i> Route
              </a>
              <a href="/doctor/${doc.id}" class="btn btn-primary-teal btn-sm py-1 px-2">
                Book Slot
              </a>
            </div>
          </div>
        </div>
      `;
    }

    // Disclaimer note
    if (data.disclaimer) {
      extraHtml += `
        <div class="text-muted mt-2 pt-2 border-top small" style="font-size: 0.75rem;">
          <i class="bi bi-info-circle"></i> ${data.disclaimer}
        </div>
      `;
    }

    bubble.innerHTML = `
      <div class="chat-avatar-icon ai"><i class="bi bi-stars"></i></div>
      <div class="chat-bubble-content">
        <div class="d-flex justify-content-between align-items-start gap-2">
          <p class="mb-1 text-dark flex-grow-1">${data.reply_text}</p>
          <div class="d-flex gap-1">
            <button type="button" class="btn-speak-bubble" title="Replay voice audio">
              <i class="bi bi-volume-up"></i>
            </button>
            <button type="button" class="btn-speak-bubble text-danger btn-stop-bubble" title="Stop voice playback">
              <i class="bi bi-stop-circle"></i>
            </button>
          </div>
        </div>
        ${extraHtml}
      </div>
    `;

    // Attach replay & stop voice handlers
    const speakBtn = bubble.querySelector('.btn-speak-bubble');
    if (speakBtn) {
      speakBtn.addEventListener('click', () => {
        speakResponseText(data.reply_text, currentLang);
      });
    }
    const stopBubbleBtn = bubble.querySelector('.btn-stop-bubble');
    if (stopBubbleBtn) {
      stopBubbleBtn.addEventListener('click', stopVoicePlayback);
    }

    chatFlow.appendChild(bubble);
  }

  function scrollChatToBottom() {
    chatFlow.scrollTop = chatFlow.scrollHeight;
  }

  function escapeHtml(string) {
    const div = document.createElement('div');
    div.innerText = string;
    return div.innerHTML;
  }

  function getOfflineTriageResponse(text, lang) {
    const lower = text.toLowerCase();

    if (lower.includes('chest pain') || lower.includes('heart attack') || lower.includes('shortness of breath') || lower.includes('छाती') || lower.includes('सांस')) {
      return {
        reply_text: lang === 'hi'
          ? "चेतावनी: सीने में तेज दर्द या सांस लेने में गंभीर तकलीफ आपातकालीन चिकित्सा स्थिति का संकेत हो सकती है।"
          : "Urgent: Acute chest pain, heaviness, or sudden shortness of breath can indicate a critical cardiovascular or pulmonary emergency.",
        recommended_specialty: "Cardiologist",
        specialty_reason: "Cardiovascular emergency evaluation required",
        is_emergency: true,
        emergency_note: "Please contact emergency response (108 / 112) or reach your nearest 24/7 hospital in Siliguri immediately.",
        disclaimer: "Informational assistance only. Does not diagnose or prescribe."
      };
    }

    if (lower.includes('skin') || lower.includes('acne') || lower.includes('rash') || lower.includes('hair') || lower.includes('dermatolog') || lower.includes('त्वचा')) {
      return {
        reply_text: lang === 'hi'
          ? "त्वचा से जुड़े लक्षणों के लिए डर्मेटोलॉजिस्ट (त्वचा विशेषज्ञ) से परामर्श करना उचित है।"
          : "For symptoms involving skin allergies, rash, itching, or hair concerns, consulting a Dermatologist in Siliguri is recommended.",
        recommended_specialty: "Dermatologist",
        specialty_reason: "Dermatology & Skin Disorders",
        is_emergency: false,
        disclaimer: "Informational assistance only. Does not diagnose or prescribe."
      };
    }

    if (lower.includes('tooth') || lower.includes('teeth') || lower.includes('gum') || lower.includes('dental') || lower.includes('दांत')) {
      return {
        reply_text: lang === 'hi'
          ? "दांतों या मसूड़ों के दर्द के लिए डेंटिस्ट (दंत चिकित्सक) की जाँच आवश्यक है।"
          : "For tooth pain, dental sensitivity, cavity or gum discomfort, a visit to a licensed Dentist in Siliguri is recommended.",
        recommended_specialty: "Dentist",
        specialty_reason: "Oral health & Dental Care",
        is_emergency: false,
        disclaimer: "Informational assistance only. Does not diagnose or prescribe."
      };
    }

    return {
      reply_text: lang === 'hi'
        ? "सामान्य लक्षणों (जैसे हल्का बुखार, कमजोरी, पेट दर्द) के लिए प्राथमिक परीक्षण हेतु जनरल फिजिशियन से शुरुआत करना सर्वोत्तम रहता है।"
        : "For general symptoms like fever, fatigue, or primary checkups, we recommend starting with a General Physician in Siliguri for comprehensive clinical evaluation.",
      recommended_specialty: "General Physician",
      specialty_reason: "Primary Care & Internal Medicine",
      is_emergency: false,
      disclaimer: "Informational assistance only. Does not diagnose or prescribe."
    };
  }

  // Quick Medical Report Upload directly from AI Assistant sidebar
  const quickReportForm = document.getElementById('aiQuickReportForm');
  const quickReportInput = document.getElementById('aiQuickReportInput');
  const quickReportBtn = document.getElementById('btnAiQuickReportUpload');
  if (quickReportForm && quickReportInput && chatFlow) {
    quickReportForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      if (!quickReportInput.files || !quickReportInput.files.length) {
        if (typeof showToast === 'function') showToast('Please choose a PDF or image lab report first.', 'warning');
        return;
      }
      const file = quickReportInput.files[0];
      const origHtml = quickReportBtn ? quickReportBtn.innerHTML : '';
      if (quickReportBtn) {
        quickReportBtn.disabled = true;
        quickReportBtn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span> Analyzing...';
      }

      appendUserBubble(`Uploaded medical report: ${file.name}`);
      scrollChatToBottom();

      const fd = new FormData();
      fd.append('report_file', file);
      fd.append('report_title', file.name.replace(/\.[^.]+$/, ''));
      fd.append('report_type', 'Blood Test');

      try {
        const csrfTok = window.getCsrfToken ? window.getCsrfToken() : (document.querySelector('meta[name="csrf-token"]')?.getAttribute('content') || '');
        const res = await fetch('/api/reports/upload', {
          method: 'POST',
          headers: csrfTok ? { 'X-CSRFToken': csrfTok } : {},
          body: fd
        });
        if (res.status === 401 || res.redirected) {
          appendAssistantBubble({
            reply_text: 'Please sign in to upload and securely save medical reports to your Health Hub.',
            recommended_specialty: 'General Physician',
            disclaimer: 'Authentication protects private medical records.'
          });
          return;
        }
        const data = await res.json();
        if (data.success && data.report) {
          const rep = data.report;
          const markerSummary = (rep.results || []).slice(0, 6).map(r => `${r.test_name}: ${r.value_text} ${r.unit || ''} (${r.status})`).join(' | ');
          appendAssistantBubble({
            reply_text: `Report Analyzed (${rep.total_tests_count} markers): ${rep.ai_summary || ''}${markerSummary ? ' | ' + markerSummary : ''}`,
            recommended_specialty: 'General Physician',
            specialty_reason: 'Consult a doctor to review any flagged lab parameters',
            disclaimer: 'Automated OCR/PDF biomarker extraction. Verify values with your laboratory printout and physician.'
          });
          quickReportForm.reset();
        } else {
          appendAssistantBubble({
            reply_text: data.message || 'Could not analyze that report file.',
            disclaimer: 'Try uploading a clear PDF, PNG, or JPG report under 10MB.'
          });
        }
      } catch (err) {
        appendAssistantBubble({
          reply_text: 'Network error analyzing report. Please try again from My Health Hub.',
          disclaimer: 'Informational guidance only.'
        });
      } finally {
        if (quickReportBtn) {
          quickReportBtn.disabled = false;
          quickReportBtn.innerHTML = origHtml;
        }
        scrollChatToBottom();
      }
    });
  }
}
