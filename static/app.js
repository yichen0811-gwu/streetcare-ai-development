const conversation = document.querySelector('#conversation');
const form = document.querySelector('#answerForm');
const voiceButton = document.querySelector('#voiceButton');
const accessGate = document.querySelector('#accessGate');
const accessForm = document.querySelector('#accessForm');
const accessPassword = document.querySelector('#accessPassword');
const accessError = document.querySelector('#accessError');
const appShell = document.querySelector('#appShell');

let sessionId = null;
let voiceEnabled = false;
let activeRecognition = null;
let keepListening = false;
let dictationBase = '';
let finalTranscript = '';
let activeUtterance = null;
let speechVoices = [];

const botAvatar = '<span class="mini-avatar" aria-hidden="true"><span class="bot-face"><i></i><i></i><b></b></span></span>';
const microphoneIcon = '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="9" y="3" width="6" height="11" rx="3"/><path d="M6.5 11.5a5.5 5.5 0 0 0 11 0M12 17v4m-3 0h6"/></svg>';
const stopIcon = '<svg viewBox="0 0 24 24" aria-hidden="true"><rect class="stop-shape" x="7" y="7" width="10" height="10" rx="2"/></svg>';
const microphoneButton = '<button type="button" class="mic" title="Start voice input" aria-label="Start voice input" aria-pressed="false">' + microphoneIcon + '</button>';

const wait = ms => new Promise(resolve => setTimeout(resolve, ms));

function now() {
  return new Intl.DateTimeFormat('en', {hour: 'numeric', minute: '2-digit'}).format(new Date());
}

function bubble(text, role = 'assistant') {
  const row = document.createElement('div');
  row.className = `message-row ${role === 'user' ? 'user-row' : ''}`;
  const avatar = role === 'assistant' ? botAvatar : '';
  row.innerHTML = `${avatar}<div class="message-stack"><span class="sender">${role === 'assistant' ? 'StreetCare Companion' : 'You'}</span><div class="bubble"></div><span class="message-time">${now()}</span></div>`;
  row.querySelector('.bubble').textContent = text;
  conversation.append(row);
  conversation.scrollTop = conversation.scrollHeight;
  if (role === 'assistant') speak(text);
}

function showTyping() {
  const row = document.createElement('div');
  row.className = 'message-row typing-row';
  row.innerHTML = `${botAvatar}<div class="bubble typing"><i></i><i></i><i></i></div>`;
  conversation.append(row);
  conversation.scrollTop = conversation.scrollHeight;
  return row;
}

async function agentSays(text) {
  const typing = showTyping();
  await wait(220);
  typing.remove();
  bubble(text);
}

function speak(text) {
  if (!voiceEnabled || !window.speechSynthesis) return;
  window.speechSynthesis.cancel();
  window.speechSynthesis.resume();
  const utterance = new SpeechSynthesisUtterance(text);
  activeUtterance = utterance;
  utterance.rate = 0.96;
  utterance.pitch = 1;
  utterance.volume = 1;
  utterance.lang = 'en-US';
  const preferredVoice = speechVoices.find(voice => voice.lang === 'en-US' && voice.localService)
    || speechVoices.find(voice => voice.lang.startsWith('en') && voice.localService)
    || speechVoices.find(voice => voice.lang.startsWith('en'));
  if (preferredVoice) utterance.voice = preferredVoice;
  utterance.onend = () => {
    if (activeUtterance === utterance) activeUtterance = null;
  };
  utterance.onerror = event => {
    if (activeUtterance === utterance) activeUtterance = null;
    if (event.error !== 'canceled' && event.error !== 'interrupted') {
      showAudioNotice('Speech could not play. Check the browser tab and system audio output.');
    }
  };
  setTimeout(() => {
    if (activeUtterance === utterance) window.speechSynthesis.speak(utterance);
  }, 60);
}

function loadSpeechVoices() {
  if (!window.speechSynthesis) return;
  speechVoices = window.speechSynthesis.getVoices();
}

function showAudioNotice(message) {
  let notice = document.querySelector('#audioNotice');
  if (!notice) {
    notice = document.createElement('div');
    notice.id = 'audioNotice';
    notice.className = 'audio-notice';
    document.querySelector('.chat-header').after(notice);
  }
  notice.textContent = message;
  notice.hidden = false;
  clearTimeout(showAudioNotice.timer);
  showAudioNotice.timer = setTimeout(() => { notice.hidden = true; }, 4500);
}

loadSpeechVoices();
if (window.speechSynthesis) window.speechSynthesis.onvoiceschanged = loadSpeechVoices;

voiceButton.onclick = () => {
  voiceEnabled = !voiceEnabled;
  voiceButton.setAttribute('aria-pressed', String(voiceEnabled));
  voiceButton.innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 10v4h4l5 4V6L8 10H4Z"/><path class="sound-wave" d="M16 9c1.4 1.7 1.4 4.3 0 6m2.5-8.5c3 3 3 8 0 11"/></svg><span class="desktop-label">Read aloud${voiceEnabled ? ' · On' : ''}</span>`;
  if (voiceEnabled) {
    loadSpeechVoices();
    showAudioNotice('Read aloud is on. Future assistant messages will be spoken.');
    speak('Read aloud is on.');
  } else if (window.speechSynthesis) {
    window.speechSynthesis.cancel();
    activeUtterance = null;
    showAudioNotice('Read aloud is off.');
  }
};

async function api(path, options = {}) {
  const response = await fetch(path, {
    headers: {'Content-Type': 'application/json'},
    ...options,
  });
  const body = await response.json();
  if (!response.ok) throw new Error(body.detail || 'Something went wrong');
  return body;
}

function updateProgress(data) {
  // Progress remains in API responses but is intentionally not shown in the chat UI.
}

function unlockAccess() {
  document.body.classList.remove('access-locked');
  accessGate.hidden = true;
  appShell.removeAttribute('aria-hidden');
}

async function initializeAccess() {
  try {
    const status = await api('/api/v1/demo/status');
    if (status.authenticated) {
      unlockAccess();
      await showWelcome();
      return;
    }
    accessPassword.focus();
  } catch (_) {
    accessError.textContent = 'The demo is unavailable right now. Please try again shortly.';
  }
}

accessForm.onsubmit = async event => {
  event.preventDefault();
  accessError.textContent = '';
  const submitButton = accessForm.querySelector('button');
  submitButton.disabled = true;
  try {
    await api('/api/v1/demo/login', {
      method: 'POST',
      body: JSON.stringify({password: accessPassword.value}),
    });
    accessPassword.value = '';
    unlockAccess();
    await showWelcome();
  } catch (error) {
    accessError.textContent = error.message;
    accessPassword.select();
  } finally {
    submitButton.disabled = false;
  }
};

async function showWelcome() {
  conversation.innerHTML = '';
  await agentSays("Hi, I’m the StreetCare Companion. I’ll help you capture a recent outreach interaction — just like a short conversation.");
  await agentSays('It usually takes a few minutes. Share only what feels appropriate, and you can skip optional questions.');
  form.innerHTML = '<span class="start-note">Use test information only. This prototype is not approved for real outreach records.</span><button class="start" type="submit">Start conversation&nbsp; →</button>';
  form.onsubmit = async event => {
    event.preventDefault();
    form.innerHTML = '';
    const data = await api('/api/v1/sessions', {
      method: 'POST',
      body: JSON.stringify({timezone: Intl.DateTimeFormat().resolvedOptions().timeZone}),
    });
    sessionId = data.session_id;
    renderState(data);
  };
}

function inputFor(question) {
  if (question.type === 'multi_select' || question.type === 'single_select') {
    const otherField = question.options.includes('Other')
      ? '<div id="otherWrap" class="other-wrap" hidden><label for="otherAnswer">Please describe Other</label><input id="otherAnswer" type="text" placeholder="Add a short description…"></div>'
      : '';
    return `<div class="options">${question.options.map(option => `<button type="button" class="option" data-value="${option}">${option}</button>`).join('')}</div><div class="field spoken-choice"><input id="answer" type="text" placeholder="Or type / speak your choices…"></div>${otherField}`;
  }
  if (question.type === 'textarea' || question.type === 'location') {
    return `<div class="field"><textarea id="answer" rows="1" ${question.required ? 'required' : ''} placeholder="Type or speak your reply…"></textarea></div>`;
  }
  const type = ['email', 'tel', 'date', 'time'].includes(question.type) ? question.type : 'text';
  const defaultDate = question.type === 'date' ? `value="${new Date().toISOString().slice(0, 10)}"` : '';
  return `<div class="field"><input id="answer" type="${type}" ${question.required ? 'required' : ''} ${defaultDate} placeholder="Type or speak your reply…"></div>`;
}

async function renderQuestion(question, announce = true) {
  stopDictation();
  if (announce) await agentSays(question.prompt);
  const optionalButton = question.required
    ? ''
    : '<button type="button" class="skip skip-option" aria-label="Skip this optional question">Skip this question</button>';
  form.innerHTML = `${inputFor(question)}${optionalButton}${microphoneButton}<button class="send" aria-label="Send answer">↑</button><div class="error"></div>`;

  const selected = new Set();
  const updateOtherField = () => {
    const otherWrap = form.querySelector('#otherWrap');
    if (otherWrap) otherWrap.hidden = !selected.has('Other');
  };
  form.querySelectorAll('.option').forEach(button => {
    button.onclick = () => {
      if (question.type === 'single_select') {
        form.querySelectorAll('.option').forEach(item => item.classList.remove('selected'));
        selected.clear();
      }
      button.classList.toggle('selected');
      button.classList.contains('selected') ? selected.add(button.dataset.value) : selected.delete(button.dataset.value);
      updateOtherField();
    };
  });

  const spokenChoice = form.querySelector('.spoken-choice #answer');
  if (spokenChoice) {
    spokenChoice.addEventListener('input', () => {
      const matches = matchSpokenOptions(question.options, spokenChoice.value);
      matches.forEach(option => selected.add(option));
      form.querySelectorAll('.option').forEach(button => {
        button.classList.toggle('selected', selected.has(button.dataset.value));
      });
      updateOtherField();
      if (selected.has('Other')) {
        const otherAnswer = form.querySelector('#otherAnswer');
        const detail = extractOtherDetail(spokenChoice.value);
        if (otherAnswer && detail && !otherAnswer.value) otherAnswer.value = detail;
      }
    });
  }

  form.querySelector('.mic').onclick = toggleDictation;
  if (form.querySelector('.skip')) form.querySelector('.skip').onclick = () => submitAnswer('');
  form.onsubmit = event => {
    event.preventDefault();
    let answer;
    if (question.type === 'multi_select') answer = [...selected];
    else if (question.type === 'single_select') answer = [...selected][0];
    else answer = form.querySelector('#answer').value;
    submitAnswer(answer);
  };

  async function submitAnswer(answer) {
    stopDictation();
    const error = form.querySelector('.error');
    if (question.required && (!answer || answer.length === 0)) {
      error.textContent = 'Please share an answer before continuing.';
      return;
    }
    const otherText = form.querySelector('#otherAnswer')?.value.trim() || null;
    if (Array.isArray(answer) && answer.includes('Other') && !otherText) {
      error.textContent = 'Please add a short description for Other.';
      return;
    }
    const answerText = Array.isArray(answer) ? answer.join(', ') : (answer || 'I’ll skip this one.');
    const displayAnswer = otherText ? `${answerText} — ${otherText}` : answerText;
    bubble(displayAnswer, 'user');
    form.innerHTML = '';
    const validationTyping = showTyping();
    try {
      const data = await api(`/api/v1/sessions/${sessionId}/answers`, {
        method: 'POST',
        body: JSON.stringify({question_id: question.id, answer, other_text: otherText}),
      });
      validationTyping.remove();
      renderState(data);
    } catch (error) {
      validationTyping.remove();
      await agentSays(error.message);
      renderQuestion(question, false);
    }
  }
}

function matchSpokenOptions(options, transcript) {
  const normalize = value => value.toLowerCase().replace(/[^a-z0-9]+/g, ' ').replace(/\s+/g, ' ').trim();
  const text = ` ${normalize(transcript)} `;
  const aliases = {
    'Food & Water': ['food and water', 'food', 'water'],
    'Clothing': ['clothing', 'clothes', 'coat', 'socks'],
    'Hygiene supplies': ['hygiene supplies', 'hygiene', 'toiletries'],
    'Mentoring': ['mentoring', 'mentor'],
    'First aid': ['first aid'],
    'Conversation / wellbeing check': ['conversation', 'wellbeing check', 'well-being check', 'wellness check'],
    'Legal': ['legal'],
    'Medical': ['medical'],
    'Hygiene & Wellness': ['hygiene and wellness', 'hygiene', 'wellness'],
    'Food': ['food'],
    'Mental Health': ['mental health'],
    'Other': ['other', 'something else'],
    'Yes': ['yes', 'yeah', 'yep'],
    'No': ['no', 'nope'],
    'Unsure': ['unsure', 'not sure', 'maybe'],
    'Routine': ['routine'],
    'Soon': ['soon'],
    'Urgent': ['urgent'],
    'Immediate safety concern': ['immediate safety concern', 'immediate', 'emergency'],
  };
  return options.filter(option => (aliases[option] || [option]).some(alias => text.includes(` ${normalize(alias)} `)));
}

function extractOtherDetail(transcript) {
  const match = transcript.match(/(?:other|something else)[:,\s-]*(.+)$/i);
  return match ? match[1].trim() : '';
}

function toggleDictation() {
  if (activeRecognition) {
    stopDictation();
    return;
  }
  startDictation();
}

function startDictation() {
  const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  const input = form.querySelector('#answer') || form.querySelector('#chat');
  const mic = form.querySelector('.mic');
  const status = form.querySelector('.error');
  if (!Recognition || !input) {
    alert('Live speech recognition is not supported in this browser. Try Chrome or type your answer.');
    return;
  }

  const recognition = new Recognition();
  activeRecognition = recognition;
  keepListening = true;
  dictationBase = input.value.trim();
  finalTranscript = '';
  recognition.lang = 'en-US';
  recognition.continuous = true;
  recognition.interimResults = true;

  mic.classList.add('listening');
  mic.innerHTML = stopIcon;
  mic.title = 'Stop voice input and edit transcript';
  mic.setAttribute('aria-label', 'Stop voice input');
  mic.setAttribute('aria-pressed', 'true');
  status.classList.add('dictation-status');
  status.textContent = 'Listening… Tap the red stop button when finished. You can edit the transcript before sending.';

  recognition.onresult = event => {
    let interimTranscript = '';
    for (let index = event.resultIndex; index < event.results.length; index += 1) {
      const text = event.results[index][0].transcript;
      if (event.results[index].isFinal) finalTranscript += `${text} `;
      else interimTranscript += text;
    }
    input.value = [dictationBase, finalTranscript.trim(), interimTranscript.trim()].filter(Boolean).join(' ');
    input.dispatchEvent(new Event('input', {bubbles: true}));
  };

  recognition.onerror = event => {
    if (event.error === 'not-allowed' || event.error === 'service-not-allowed') {
      keepListening = false;
      status.textContent = 'Microphone access was blocked. You can still type your response.';
    }
  };

  recognition.onend = () => {
    if (keepListening && activeRecognition === recognition) {
      setTimeout(() => {
        try { recognition.start(); } catch (_) { finishDictationUI(); }
      }, 180);
    } else {
      finishDictationUI();
    }
  };

  try {
    recognition.start();
    input.focus();
  } catch (_) {
    finishDictationUI();
  }
}

function stopDictation() {
  keepListening = false;
  const recognition = activeRecognition;
  activeRecognition = null;
  if (recognition) {
    recognition.onend = null;
    try { recognition.stop(); } catch (_) {}
  }
  finishDictationUI();
}

function finishDictationUI() {
  activeRecognition = null;
  const mic = form.querySelector('.mic');
  const status = form.querySelector('.error');
  if (mic) {
    mic.classList.remove('listening');
    mic.innerHTML = microphoneIcon;
    mic.title = 'Start voice input';
    mic.setAttribute('aria-label', 'Start voice input');
    mic.setAttribute('aria-pressed', 'false');
  }
  if (status?.classList.contains('dictation-status')) {
    status.classList.remove('dictation-status');
    status.textContent = 'Dictation stopped. Review or edit the transcript, then send.';
  }
}

async function renderConversation(data) {
  stopDictation();
  await agentSays('That covers the interaction log. Thank you for taking the time to share it.');
  const summary = document.createElement('div');
  summary.className = 'summary-card';
  summary.innerHTML = '<strong>Interaction summary</strong><pre></pre>';
  summary.querySelector('pre').textContent = data.summary;
  conversation.append(summary);
  await agentSays('Would you like to add any context or talk through anything else about the interaction?');
  form.innerHTML = `<div class="field"><textarea id="chat" rows="1" placeholder="Type or speak to continue…"></textarea></div>${microphoneButton}<button class="send" aria-label="Send message">↑</button><div class="error"></div>`;
  form.querySelector('.mic').onclick = toggleDictation;
  form.onsubmit = async event => {
    event.preventDefault();
    stopDictation();
    const input = form.querySelector('#chat');
    const message = input.value.trim();
    if (!message) return;
    bubble(message, 'user');
    input.value = '';
    const typing = showTyping();
    try {
      const result = await api(`/api/v1/sessions/${sessionId}/messages`, {
        method: 'POST',
        body: JSON.stringify({message}),
      });
      typing.remove();
      bubble(result.reply);
    } catch (error) {
      typing.remove();
      bubble(`I couldn't respond just now. ${error.message}`);
    }
  };
}

function renderState(data) {
  updateProgress(data);
  data.question ? renderQuestion(data.question) : renderConversation(data);
}

initializeAccess();
