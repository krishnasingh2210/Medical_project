/**
 * MediNear AI 5.0 — Real WebRTC Video Consultation Controller (video_consultation.js)
 * Implements real doctor-patient audio/video peer connection with STUN ICE servers,
 * WebSocket and HTTP polling dual-mode signaling, permission denial fallbacks,
 * in-call chat, and post-consultation digital prescription issuance.
 */

document.addEventListener('DOMContentLoaded', () => {
  initVideoConsultation();
});

function initVideoConsultation() {
  const roomId = window.MEDINEAR_ROOM_ID;
  const currentUserId = window.MEDINEAR_USER_ID;
  const userRole = window.MEDINEAR_USER_ROLE || 'patient';
  const csrfToken = document.querySelector('meta[name="csrf-token"]')?.getAttribute('content') || '';

  if (!roomId) {
    console.error("Missing video consultation room ID.");
    return;
  }

  // DOM Elements
  const localVideo = document.getElementById('localVideo');
  const remoteVideo = document.getElementById('remoteVideo');
  const remotePlaceholder = document.getElementById('remoteVideoPlaceholder');
  const statusBadge = document.getElementById('callStatusBadge');
  const timerBadge = document.getElementById('callTimerBadge');
  const permissionWarning = document.getElementById('mediaPermissionWarning');

  // Controls
  const btnToggleMic = document.getElementById('btnToggleMic');
  const btnToggleCam = document.getElementById('btnToggleCam');
  const btnToggleScreen = document.getElementById('btnToggleScreen');
  const btnEndCall = document.getElementById('btnEndCall');
  const btnToggleChat = document.getElementById('btnToggleChat');
  const btnPrescriptionPad = document.getElementById('btnPrescriptionPad');

  // Chat Elements
  const chatDrawer = document.getElementById('inCallChatDrawer');
  const chatMessagesList = document.getElementById('inCallChatMessages');
  const chatInput = document.getElementById('inCallChatInput');
  const btnSendChat = document.getElementById('btnSendInCallChat');

  // Prescription Elements (Doctor role)
  const prescriptionModal = document.getElementById('prescriptionModal');
  const prescriptionForm = document.getElementById('prescriptionForm');

  // WebRTC State
  let localStream = null;
  let peerConnection = null;
  let isAudioMuted = false;
  let isVideoMuted = false;
  let isScreenSharing = false;
  let screenStream = null;
  let socket = null;
  let callStartTime = null;
  let timerInterval = null;
  let lastSignalTimestamp = 0;
  let pollingInterval = null;

  const iceServers = window.MEDINEAR_ICE_SERVERS || [
    { urls: 'stun:stun.l.google.com:19302' },
    { urls: 'stun:stun1.l.google.com:19302' }
  ];

  // 1. Acquire Local Camera and Microphone
  startLocalMedia();

  async function startLocalMedia() {
    updateStatus('Requesting Camera & Mic...', 'warning');
    try {
      localStream = await navigator.mediaDevices.getUserMedia({
        video: { width: { ideal: 1280 }, height: { ideal: 720 } },
        audio: true
      });

      if (localVideo) {
        localVideo.srcObject = localStream;
      }
      if (permissionWarning) permissionWarning.classList.add('d-none');
      updateStatus('Media Connected. Joining Room...', 'info');

      // Initialize WebRTC and Signaling
      initSignaling();
    } catch (err) {
      console.warn("Camera/Mic access denied or unavailable:", err);
      if (permissionWarning) {
        permissionWarning.classList.remove('d-none');
      }
      updateStatus('Camera/Mic Disabled (Chat Active)', 'secondary');

      // Try Audio-only fallback
      try {
        localStream = await navigator.mediaDevices.getUserMedia({ audio: true });
        updateStatus('Audio Connected (Video Unavailable)', 'info');
      } catch (audioErr) {
        console.warn("Audio also unavailable. Fallback to text communication.");
      }

      initSignaling();
    }
  }

  // 2. Initialize Signaling (SocketIO + HTTP Polling Dual-Mode)
  function initSignaling() {
    let socketConnected = false;

    if (typeof io !== 'undefined') {
      try {
        socket = io({ transports: ['websocket', 'polling'] });

        socket.on('connect', () => {
          socketConnected = true;
          socket.emit('join_room', { room_id: roomId, user_id: currentUserId });
          updateStatus('Connected to Consultation Room', 'success');
        });

        socket.on('peer_joined', async (data) => {
          showNotification(`${data.role === 'doctor' ? 'Doctor' : 'Patient'} has entered the consultation room.`);
          createPeerConnection();
          // The peer who was in the room first sends the offer
          if (userRole === 'doctor' || userRole === 'admin') {
            await makeOffer();
          }
        });

        socket.on('webrtc_offer', async (data) => {
          if (!peerConnection) createPeerConnection();
          await peerConnection.setRemoteDescription(new RTCSessionDescription(data.offer));
          const answer = await peerConnection.createAnswer();
          await peerConnection.setLocalDescription(answer);
          socket.emit('webrtc_answer', { room_id: roomId, answer: answer });
        });

        socket.on('webrtc_answer', async (data) => {
          if (peerConnection) {
            await peerConnection.setRemoteDescription(new RTCSessionDescription(data.answer));
          }
        });

        socket.on('webrtc_ice_candidate', async (data) => {
          if (peerConnection && data.candidate) {
            try {
              await peerConnection.addIceCandidate(new RTCIceCandidate(data.candidate));
            } catch (e) {
              console.warn("Error adding ICE candidate:", e);
            }
          }
        });

        socket.on('peer_left', () => {
          showNotification('Remote participant has left the room.');
          if (remoteVideo) remoteVideo.srcObject = null;
          if (remotePlaceholder) remotePlaceholder.classList.remove('d-none');
          updateStatus('Waiting for participant to reconnect...', 'warning');
        });

        socket.on('room_chat_message', (msg) => {
          appendInCallChat(msg.sender_name, msg.text, msg.time);
        });

      } catch (err) {
        console.warn("SocketIO initialization failed, switching to HTTP signaling:", err);
      }
    }

    // Always keep HTTP polling as fallback/complement
    startHttpSignalingPolling();
  }

  // HTTP Polling Fallback
  function startHttpSignalingPolling() {
    if (pollingInterval) clearInterval(pollingInterval);
    pollingInterval = setInterval(async () => {
      try {
        const res = await fetch(`/api/video/room/${roomId}/signals?since=${lastSignalTimestamp}`);
        const data = await res.json();
        if (data.signals && data.signals.length > 0) {
          for (const sig of data.signals) {
            lastSignalTimestamp = Math.max(lastSignalTimestamp, sig.timestamp);
            handleHttpSignal(sig.payload);
          }
        }
      } catch (e) {
        // Silently tolerate transient polling drops
      }
    }, 2000);
  }

  async function sendHttpSignal(payload) {
    try {
      await fetch(`/api/video/room/${roomId}/signal`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRFToken': csrfToken
        },
        body: JSON.stringify({ payload: payload })
      });
    } catch (e) {
      console.warn("Error sending HTTP signal:", e);
    }
  }

  async function handleHttpSignal(payload) {
    if (!payload || !payload.type) return;

    if (payload.type === 'offer') {
      if (!peerConnection) createPeerConnection();
      await peerConnection.setRemoteDescription(new RTCSessionDescription(payload.offer));
      const answer = await peerConnection.createAnswer();
      await peerConnection.setLocalDescription(answer);
      sendSignal({ type: 'answer', answer: answer });
    } else if (payload.type === 'answer') {
      if (peerConnection) {
        await peerConnection.setRemoteDescription(new RTCSessionDescription(payload.answer));
      }
    } else if (payload.type === 'ice_candidate') {
      if (peerConnection && payload.candidate) {
        try {
          await peerConnection.addIceCandidate(new RTCIceCandidate(payload.candidate));
        } catch (e) {
          console.warn("Error adding ICE candidate:", e);
        }
      }
    }
  }

  function sendSignal(data) {
    // Send over socket if connected
    if (socket && socket.connected) {
      if (data.type === 'offer') socket.emit('webrtc_offer', { room_id: roomId, offer: data.offer });
      else if (data.type === 'answer') socket.emit('webrtc_answer', { room_id: roomId, answer: data.answer });
      else if (data.type === 'ice_candidate') socket.emit('webrtc_ice_candidate', { room_id: roomId, candidate: data.candidate });
    }
    // Also push to HTTP buffer for guaranteed delivery
    sendHttpSignal(data);
  }

  // 3. WebRTC Peer Connection Factory
  function createPeerConnection() {
    if (peerConnection) return peerConnection;

    peerConnection = new RTCPeerConnection({ iceServers: iceServers });

    // Add local tracks
    if (localStream) {
      localStream.getTracks().forEach(track => {
        peerConnection.addTrack(track, localStream);
      });
    }

    // ICE Candidate generation
    peerConnection.onicecandidate = (event) => {
      if (event.candidate) {
        sendSignal({ type: 'ice_candidate', candidate: event.candidate });
      }
    };

    // Remote Track received
    peerConnection.ontrack = (event) => {
      if (remoteVideo && event.streams && event.streams[0]) {
        remoteVideo.srcObject = event.streams[0];
        if (remotePlaceholder) remotePlaceholder.classList.add('d-none');
        updateStatus('Live Consultation Active', 'success');
        startCallTimer();
      }
    };

    // Connection State Change
    peerConnection.onconnectionstatechange = () => {
      const state = peerConnection.connectionState;
      if (state === 'connected') {
        updateStatus('Live Video Connected', 'success');
        startCallTimer();
      } else if (state === 'disconnected' || state === 'failed') {
        updateStatus('Connection Interrupted. Reconnecting...', 'warning');
      }
    };

    return peerConnection;
  }

  async function makeOffer() {
    const pc = createPeerConnection();
    const offer = await pc.createOffer();
    await pc.setLocalDescription(offer);
    sendSignal({ type: 'offer', offer: offer });
  }

  // 4. Call Media Controls (Mute, Camera, Screen Share)
  if (btnToggleMic) {
    btnToggleMic.addEventListener('click', () => {
      if (!localStream) return;
      isAudioMuted = !isAudioMuted;
      localStream.getAudioTracks().forEach(t => t.enabled = !isAudioMuted);
      btnToggleMic.classList.toggle('muted', isAudioMuted);
      btnToggleMic.innerHTML = isAudioMuted ? '<i class="bi bi-mic-mute-fill"></i>' : '<i class="bi bi-mic-fill"></i>';
      showNotification(isAudioMuted ? 'Microphone muted.' : 'Microphone unmuted.');
    });
  }

  if (btnToggleCam) {
    btnToggleCam.addEventListener('click', () => {
      if (!localStream) return;
      isVideoMuted = !isVideoMuted;
      localStream.getVideoTracks().forEach(t => t.enabled = !isVideoMuted);
      btnToggleCam.classList.toggle('muted', isVideoMuted);
      btnToggleCam.innerHTML = isVideoMuted ? '<i class="bi bi-camera-video-off-fill"></i>' : '<i class="bi bi-camera-video-fill"></i>';
      showNotification(isVideoMuted ? 'Camera disabled.' : 'Camera enabled.');
    });
  }

  if (btnToggleScreen) {
    btnToggleScreen.addEventListener('click', async () => {
      if (!isScreenSharing) {
        try {
          screenStream = await navigator.mediaDevices.getDisplayMedia({ video: true });
          const screenTrack = screenStream.getVideoTracks()[0];

          if (peerConnection) {
            const sender = peerConnection.getSenders().find(s => s.track.kind === 'video');
            if (sender) sender.replaceTrack(screenTrack);
          }

          if (localVideo) localVideo.srcObject = screenStream;
          isScreenSharing = true;
          btnToggleScreen.classList.add('btn-primary');
          showNotification('Screen sharing started.');

          screenTrack.onended = () => {
            stopScreenSharing();
          };
        } catch (e) {
          console.warn("Screen share cancelled:", e);
        }
      } else {
        stopScreenSharing();
      }
    });
  }

  function stopScreenSharing() {
    if (!isScreenSharing) return;
    if (screenStream) {
      screenStream.getTracks().forEach(t => t.stop());
    }
    if (localStream && peerConnection) {
      const videoTrack = localStream.getVideoTracks()[0];
      const sender = peerConnection.getSenders().find(s => s.track.kind === 'video');
      if (sender && videoTrack) sender.replaceTrack(videoTrack);
    }
    if (localVideo && localStream) localVideo.srcObject = localStream;
    isScreenSharing = false;
    btnToggleScreen?.classList.remove('btn-primary');
    showNotification('Screen sharing stopped.');
  }

  // End Call
  if (btnEndCall) {
    btnEndCall.addEventListener('click', async () => {
      const ok = window.medinearConfirm
        ? await window.medinearConfirm('Are you sure you want to exit the video consultation?', 'End Consultation', 'End Call', 'btn-danger')
        : true;
      if (ok) {
        terminateCall();
      }
    });
  }

  function terminateCall() {
    if (localStream) {
      localStream.getTracks().forEach(t => t.stop());
    }
    if (peerConnection) {
      peerConnection.close();
    }
    if (socket) {
      socket.emit('leave_room', { room_id: roomId });
      socket.disconnect();
    }
    if (pollingInterval) clearInterval(pollingInterval);
    if (timerInterval) clearInterval(timerInterval);

    window.location.href = '/health-hub?tab=consultations';
  }

  // 5. In-Call Chat Drawer
  if (btnToggleChat && chatDrawer) {
    btnToggleChat.addEventListener('click', () => {
      chatDrawer.classList.toggle('d-none');
    });
  }

  if (btnSendChat && chatInput) {
    const handleSend = () => {
      const text = chatInput.value.trim();
      if (!text) return;

      if (socket && socket.connected) {
        socket.emit('room_chat_message', { room_id: roomId, text: text });
      } else {
        // Fallback display
        appendInCallChat('You', text, new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }));
      }
      chatInput.value = '';
    };

    btnSendChat.addEventListener('click', handleSend);
    chatInput.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') {
        e.preventDefault();
        handleSend();
      }
    });
  }

  function appendInCallChat(sender, text, time) {
    if (!chatMessagesList) return;
    const msgEl = document.createElement('div');
    msgEl.className = 'p-2 rounded-3 bg-light mb-2 border';
    msgEl.style.fontSize = '0.84rem';
    msgEl.innerHTML = `
      <div class="d-flex justify-content-between text-muted mb-1" style="font-size: 0.72rem;">
        <strong>${escapeHtml(sender)}</strong>
        <span>${escapeHtml(time || '')}</span>
      </div>
      <div class="text-dark">${escapeHtml(text)}</div>
    `;
    chatMessagesList.appendChild(msgEl);
    chatMessagesList.scrollTop = chatMessagesList.scrollHeight;
  }

  // 6. Doctor Prescription Pad
  if (prescriptionForm) {
    prescriptionForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      const notes = document.getElementById('prescNotesInput')?.value || '';
      const rxText = document.getElementById('prescRxTextInput')?.value || '';

      const submitBtn = document.getElementById('btnSubmitPrescription');
      if (submitBtn) submitBtn.disabled = true;

      try {
        const res = await fetch(`/api/video/room/${roomId}/complete`, {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': csrfToken
          },
          body: JSON.stringify({
            notes: notes,
            prescription_text: rxText
          })
        });
        const data = await res.json();
        if (res.ok && data.success) {
          showNotification('Consultation marked completed. Digital prescription officially issued.');
          setTimeout(terminateCall, 700);
        } else {
          if (typeof showToast === 'function') showToast(data.message || 'Could not conclude consultation.', 'warning');
          if (submitBtn) submitBtn.disabled = false;
        }
      } catch (err) {
        if (typeof showToast === 'function') showToast('Network error finalizing consultation.', 'error');
        if (submitBtn) submitBtn.disabled = false;
      }
    });
  }

  // Utility Helpers
  function updateStatus(text, badgeClass = 'info') {
    if (statusBadge) {
      statusBadge.textContent = text;
      statusBadge.className = `badge bg-${badgeClass}`;
    }
  }

  function startCallTimer() {
    if (callStartTime) return;
    callStartTime = new Date();
    if (timerBadge) timerBadge.classList.remove('d-none');

    timerInterval = setInterval(() => {
      const now = new Date();
      const diffSec = Math.floor((now - callStartTime) / 1000);
      const m = String(Math.floor(diffSec / 60)).padStart(2, '0');
      const s = String(diffSec % 60).padStart(2, '0');
      if (timerBadge) timerBadge.textContent = `${m}:${s}`;
    }, 1000);
  }

  function showNotification(msg) {
    console.log(`[MediNear Video] ${msg}`);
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

