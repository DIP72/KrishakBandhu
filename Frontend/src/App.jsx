import { useState, useEffect, useRef } from 'react';
import './index.css';
import {
  LANGUAGES,
  TRANSLATIONS,
  DATA_CONSENT_TEXT,
  formatWeatherSpeech,
  formatMandiSpeech,
  formatDiseaseSpeech
} from './translations';

const API_BASE =
  import.meta.env.VITE_API_BASE ||
  (import.meta.env.DEV ? 'http://localhost:8000/api' : '/api');

export default function App() {
  const [activeTab, setActiveTab] = useState('assistant');
  const [language, setLanguage] = useState('bn-IN');
  const t = TRANSLATIONS[language] || TRANSLATIONS['en-IN'];

  const SOLUTIONS = [
    { id: 'assistant', icon: '🎙️', title: t.solAssistant, summary: t.solAssistantDesc },
    { id: 'schemes', icon: '🏛️', title: t.solSchemes, summary: t.solSchemesDesc },
    { id: 'disease', icon: '🌿', title: t.solDisease, summary: t.solDiseaseDesc },
    { id: 'weather', icon: '🌦️', title: t.solWeather, summary: t.solWeatherDesc },
    { id: 'mandi', icon: '🛒', title: t.solMandi || 'Vegetable & Mandi Prices (OGD)', summary: t.solMandiDesc || 'Check real Agmarknet / data.gov.in wholesale prices for vegetables and crops.' },
    { id: 'helpline', icon: '📞', title: t.solHelpline, summary: t.solHelplineDesc }
  ];
  const [consentGiven, setConsentGiven] = useState(false);

  // Voice Assistant
  const WELCOME_MESSAGES = {
    'bn-IN': 'নমস্কার! সরকারি কৃষি প্রকল্প (PM-KISAN, CM-KISAN, PMFBY, KCC), আবহাওয়া বা মান্ডির দাম সম্পর্কে বাংলায় জিজ্ঞাসা করুন।',
    'or-IN': 'ନମସ୍କାର! ସରକାରୀ କୃଷି ଯୋଜନା (PM-KISAN, CM-KISAN, PMFBY, KCC), ପାଣିପାଗ କିମ୍ବା ମଣ୍ଡି ଦର ବିଷୟରେ ଓଡ଼ିଆରେ ପଚାରନ୍ତୁ।',
    'hi-IN': 'नमस्ते! सरकारी कृषि योजनाओं (PM-KISAN, CM-KISAN, PMFBY, KCC), मौसम या मंडी भाव के बारे में हिंदी में पूछें।',
    'en-IN': 'Namaskar! Ask me about government agricultural schemes (PM-KISAN, CM-KISAN, PMFBY, KCC), weather, or mandi prices.',
    'te-IN': 'నమస్కారం! ప్రభుత్వ వ్యవసాయ పథకాలు, వాతావరణం లేదా మండి ధరల గురించి తెలుగులో అడగండి.',
    'mr-IN': 'नमस्कार! सरकारी कृषी योजना, हवामान किंवा मंडी भावाबद्दल मराठीत विचारा.'
  };

  const [messages, setMessages] = useState([
    {
      sender: 'bot',
      isWelcome: true,
      text: WELCOME_MESSAGES['bn-IN'],
      source: 'https://agricoop.nic.in',
      date: '2026-12-13'
    }
  ]);

  useEffect(() => {
    setMessages((prev) =>
      prev.map((msg) =>
        msg.isWelcome
          ? { ...msg, text: WELCOME_MESSAGES[language] || WELCOME_MESSAGES['en-IN'] }
          : msg
      )
    );
  }, [language]);
  const [input, setInput] = useState('');
  const [listening, setListening] = useState(false);
  const [voiceEnabled, setVoiceEnabled] = useState(true);
  const [speakingIdx, setSpeakingIdx] = useState(null);
  const recognitionRef = useRef(null);
  const currentAudioRef = useRef(null);

  // Schemes & News
  const [schemes, setSchemes] = useState([]);
  const [news, setNews] = useState([]);

  // Auth (Login / Signup)
  const [user, setUser] = useState(() => {
    try {
      const saved = localStorage.getItem('kb_user');
      return saved ? JSON.parse(saved) : null;
    } catch {
      return null;
    }
  });
  const [showAuthModal, setShowAuthModal] = useState(false);
  const [authMode, setAuthMode] = useState('login');
  const [authForm, setAuthForm] = useState({
    name: '',
    phone: '',
    password: '',
    district: '',
    preferred_crop: ''
  });
  const [authError, setAuthError] = useState('');
  const [mySchemes, setMySchemes] = useState([]);
  const [savedQa, setSavedQa] = useState([]);
  const [scanHistory, setScanHistory] = useState([]);
  const [scanNote, setScanNote] = useState('');
  const [showSaveConsent, setShowSaveConsent] = useState(false);
  const [pendingSaveFn, setPendingSaveFn] = useState(null);

  // Leaf Disease Detection
  const [leafFile, setLeafFile] = useState(null);
  const [leafPreview, setLeafPreview] = useState('');
  const [leafCrop, setLeafCrop] = useState('auto');
  const [diseaseResult, setDiseaseResult] = useState(null);
  const [diseaseError, setDiseaseError] = useState('');
  const [analyzingLeaf, setAnalyzingLeaf] = useState(false);

  // Weather
  const [weatherArea, setWeatherArea] = useState(() => {
    try {
      const saved = JSON.parse(localStorage.getItem('kb_user') || 'null');
      return saved?.district || 'odisha';
    } catch {
      return 'odisha';
    }
  });
  const [weatherSearch, setWeatherSearch] = useState('');
  const [showCitySuggestions, setShowCitySuggestions] = useState(false);
  const [weather, setWeather] = useState(null);

  // OGD Mandi / Fruit & Vegetable Prices
  const [mandiQuery, setMandiQuery] = useState('');
  const [mandiCategory, setMandiCategory] = useState('All');
  const [mandiData, setMandiData] = useState({ source: '', records: [] });

  const INDIA_CITIES = [
    'Bhubaneswar', 'Cuttack', 'Puri', 'Sambalpur', 'Rourkela',
    'Berhampur', 'Balasore', 'Baripada', 'Bhadrak', 'Jharsuguda',
    'Koraput', 'Angul', 'Kendrapara', 'Jajpur', 'Nayagarh',
    'Bargarh', 'Kalahandi', 'Bolangir', 'Delhi', 'Mumbai', 'Kolkata'
  ];

  const heroRef = useRef(null);
  const workspaceRef = useRef(null);
  const speechRequestIdRef = useRef(0);
  const ttsAbortRef = useRef(null);

  const scrollToWorkspace = (tabId) => {
    if (tabId) setActiveTab(tabId);
    workspaceRef.current?.scrollIntoView({ behavior: 'smooth' });
  };

  const stopSpeaking = (bumpId = true) => {
    if (bumpId) speechRequestIdRef.current += 1;
    if (ttsAbortRef.current) {
      ttsAbortRef.current.abort();
      ttsAbortRef.current = null;
    }
    if (currentAudioRef.current) {
      currentAudioRef.current.pause();
      currentAudioRef.current.currentTime = 0;
      currentAudioRef.current = null;
    }
    if ('speechSynthesis' in window) {
      window.speechSynthesis.cancel();
    }
    setSpeakingIdx(null);
  };

  const speakText = async (text, langCode, idx = null, force = false) => {
    if (!text) return;
    if (!force && !voiceEnabled) return;

    // Toggle off if clicking the currently playing message button
    if (force && idx !== null && speakingIdx === idx) {
      stopSpeaking();
      return;
    }

    stopSpeaking(true);
    const requestId = speechRequestIdRef.current;
    const controller = new AbortController();
    ttsAbortRef.current = controller;
    setSpeakingIdx(idx);

    // Try backend TTS first (Gnani Timbre or edge-tts) for ALL selected languages including Odia
    try {
      const res = await fetch(`${API_BASE}/voice/tts`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text, language: langCode }),
        signal: controller.signal
      });
      if (requestId !== speechRequestIdRef.current) return;
      if (res.ok) {
        const blob = await res.blob();
        if (requestId !== speechRequestIdRef.current) return;
        const url = URL.createObjectURL(blob);
        const audio = new Audio(url);
        stopSpeaking(false);
        setSpeakingIdx(idx);
        currentAudioRef.current = audio;
        audio.onended = () => {
          URL.revokeObjectURL(url);
          if (currentAudioRef.current === audio) currentAudioRef.current = null;
          setSpeakingIdx(null);
        };
        audio.onerror = () => {
          URL.revokeObjectURL(url);
          setSpeakingIdx(null);
        };
        await audio.play();
        return;
      }
    } catch {
      if (requestId !== speechRequestIdRef.current) return;
      // Fallback to browser speechSynthesis below
    }

    if (requestId !== speechRequestIdRef.current) return;

    if ('speechSynthesis' in window) {
      let voices = window.speechSynthesis.getVoices();
      if (voices.length === 0) {
        await new Promise((resolve) => {
          window.speechSynthesis.onvoiceschanged = () => resolve();
          setTimeout(resolve, 400);
        });
        voices = window.speechSynthesis.getVoices();
      }
      if (requestId !== speechRequestIdRef.current) return;

      window.speechSynthesis.cancel();
      const matchedVoice =
        voices.find((v) => v.lang.toLowerCase() === langCode.toLowerCase()) ||
        voices.find((v) => v.lang.toLowerCase().startsWith(langCode.split('-')[0])) ||
        voices.find((v) => v.lang.toLowerCase().includes('in')) ||
        voices[0];

      const utterance = new SpeechSynthesisUtterance(text);
      if (matchedVoice) utterance.voice = matchedVoice;
      utterance.lang = langCode;
      utterance.rate = 0.95;
      utterance.onend = () => {
        if (requestId === speechRequestIdRef.current) setSpeakingIdx(null);
      };
      utterance.onerror = () => {
        if (requestId === speechRequestIdRef.current) setSpeakingIdx(null);
      };
      window.speechSynthesis.speak(utterance);
    } else {
      setSpeakingIdx(null);
    }
  };

  const authHeaders = () => {
    const token = localStorage.getItem('kb_token');
    return token ? { Authorization: `Bearer ${token}` } : {};
  };

  const loadUserRecords = async () => {
    const token = localStorage.getItem('kb_token');
    if (!token) return;
    try {
      const [sRes, qRes, lRes] = await Promise.all([
        fetch(`${API_BASE}/user/schemes`, { headers: authHeaders() }),
        fetch(`${API_BASE}/user/qa`, { headers: authHeaders() }),
        fetch(`${API_BASE}/user/scans`, { headers: authHeaders() })
      ]);
      if (sRes.ok) setMySchemes((await sRes.json()).saved || []);
      if (qRes.ok) setSavedQa((await qRes.json()).items || []);
      if (lRes.ok) setScanHistory((await lRes.json()).items || []);
    } catch {
      // Ignore transient errors
    }
  };

  useEffect(() => {
    if (user) {
      loadUserRecords();
      if (user.district) setWeatherArea(user.district);
    } else {
      setMySchemes([]);
      setSavedQa([]);
      setScanHistory([]);
    }
  }, [user?.id]);

  const withSaveConsent = (actionFn) => {
    if (!user) {
      setAuthMode('login');
      setShowAuthModal(true);
      return;
    }
    if (!user.data_consent) {
      setPendingSaveFn(() => actionFn);
      setShowSaveConsent(true);
      return;
    }
    actionFn();
  };

  const acceptSaveConsent = async () => {
    try {
      const res = await fetch(`${API_BASE}/auth/consent`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...authHeaders() },
        body: JSON.stringify({ consent: true })
      });
      if (res.ok) {
        const updated = { ...user, data_consent: true };
        localStorage.setItem('kb_user', JSON.stringify(updated));
        setUser(updated);
        setShowSaveConsent(false);
        if (pendingSaveFn) {
          const fn = pendingSaveFn;
          setPendingSaveFn(null);
          fn();
        }
      }
    } catch {
      setShowSaveConsent(false);
    }
  };

  const sendMessage = async (textToSend) => {
    const query = (textToSend ?? input).trim();
    if (!query) return;

    setMessages((prev) => [...prev, { sender: 'user', text: query }]);
    setInput('');

    try {
      const res = await fetch(`${API_BASE}/ask`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...authHeaders() },
        body: JSON.stringify({ question: query, language })
      });
      const data = await res.json();
      const botMsg = {
        sender: 'bot',
        question: query,
        text: data.answer,
        source: data.source_url,
        date: data.last_verified,
        unsure: data.unsure
      };
      setMessages((prev) => [...prev, botMsg]);
      speakText(data.answer, language, messages.length + 1, false);
    } catch {
      setMessages((prev) => [
        ...prev,
        { sender: 'bot', text: 'Cannot reach backend server. Please call Kisan Call Centre: 1800-180-1551.' }
      ]);
    }
  };

  const startMicRecordingFallback = async () => {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const recorder = new MediaRecorder(stream);
      const chunks = [];
      recorder.ondataavailable = (ev) => {
        if (ev.data.size > 0) chunks.push(ev.data);
      };
      recorder.onstop = async () => {
        stream.getTracks().forEach((tr) => tr.stop());
        setListening(false);
        const blob = new Blob(chunks, { type: 'audio/webm' });
        const formData = new FormData();
        formData.append('file', blob, 'voice.webm');
        formData.append('language', language);
        try {
          const res = await fetch(`${API_BASE}/voice/stt`, { method: 'POST', body: formData });
          const data = await res.json();
          if (res.ok && data.transcript) {
            setInput((prev) => (prev ? `${prev} ${data.transcript}` : data.transcript));
          } else {
            alert(data.detail || 'Could not transcribe voice. Please check your mic or type your question.');
          }
        } catch {
          alert('Cannot reach backend STT service. Please type your question.');
        }
      };
      recognitionRef.current = { stop: () => recorder.stop() };
      recorder.start();
      setListening(true);
      setTimeout(() => {
        if (recorder.state === 'recording') recorder.stop();
      }, 8000);
    } catch {
      setListening(false);
      alert('Microphone permission denied or unavailable.');
    }
  };

  const toggleListening = () => {
    if (!consentGiven) {
      setConsentGiven(true);
    }
    if (listening && recognitionRef.current) {
      recognitionRef.current.stop();
      setListening(false);
      return;
    }

    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRecognition) {
      startMicRecordingFallback();
      return;
    }

    const recognition = new SpeechRecognition();
    recognition.lang = language;
    recognition.interimResults = true;
    recognition.maxAlternatives = 1;

    let gotResult = false;
    let latestTranscript = '';

    recognition.onstart = () => setListening(true);
    recognition.onend = () => {
      setListening(false);
      if (gotResult && latestTranscript.trim()) {
        setInput(latestTranscript.trim());
      }
    };
    recognition.onerror = (ev) => {
      setListening(false);
      if (ev.error === 'not-allowed') {
        alert('Microphone access denied. Please allow microphone permission in your browser.');
      } else if (ev.error === 'audio-capture') {
        alert('No microphone detected. Please connect a microphone and try again.');
      } else if (
        ev.error === 'language-not-supported' ||
        ev.error === 'service-not-allowed' ||
        ev.error === 'network'
      ) {
        startMicRecordingFallback();
      }
    };
    recognition.onresult = (e) => {
      gotResult = true;
      const transcript = Array.from(e.results)
        .map((r) => r[0].transcript)
        .join('')
        .trim();
      latestTranscript = transcript;
      setInput(transcript);
    };

    recognitionRef.current = recognition;
    recognition.start();
  };

  const handleAuthSubmit = async (e) => {
    e.preventDefault();
    setAuthError('');
    const endpoint = authMode === 'login' ? '/auth/login' : '/auth/signup';
    const payload =
      authMode === 'login'
        ? { phone: authForm.phone, password: authForm.password }
        : authForm;

    try {
      const res = await fetch(`${API_BASE}${endpoint}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });
      const data = await res.json();
      if (!res.ok) {
        setAuthError(data.detail || 'Authentication failed.');
        return;
      }
      localStorage.setItem('kb_token', data.token);
      localStorage.setItem('kb_user', JSON.stringify(data.user));
      setUser(data.user);
      setShowAuthModal(false);
      setAuthForm({
        name: '',
        phone: '',
        password: '',
        district: '',
        preferred_crop: ''
      });
      if (data.user?.district) setWeatherArea(data.user.district);
    } catch {
      setAuthError('Cannot reach backend server.');
    }
  };

  const handleLogout = () => {
    localStorage.removeItem('kb_token');
    localStorage.removeItem('kb_user');
    setUser(null);
  };

  const handleLeafSelect = (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setLeafFile(file);
    setLeafPreview(URL.createObjectURL(file));
    setDiseaseResult(null);
    setDiseaseError('');
  };

  const analyzeLeaf = async () => {
    if (!leafFile) return;
    setAnalyzingLeaf(true);
    setDiseaseError('');
    try {
      const formData = new FormData();
      formData.append('file', leafFile);
      formData.append('crop', leafCrop);
      formData.append('language', language);
      const res = await fetch(`${API_BASE}/detect-disease`, {
        method: 'POST',
        body: formData
      });
      const data = await res.json();
      if (!res.ok) {
        setDiseaseError(data.detail || 'Could not process image. Try a JPG or PNG leaf photo.');
        return;
      }
      setDiseaseResult(data);
      if (voiceEnabled && data?.disease) {
        speakText(formatDiseaseSpeech(data, language), language, 'disease', false);
      }
    } catch {
      setDiseaseError('Could not reach backend server. Make sure FastAPI is running on port 8000.');
    } finally {
      setAnalyzingLeaf(false);
    }
  };

  useEffect(() => {
    if (activeTab === 'schemes') {
      if (schemes.length === 0) {
        fetch(`${API_BASE}/schemes`)
          .then((r) => r.json())
          .then(setSchemes)
          .catch(() => {});
      }
      if (news.length === 0) {
        fetch(`${API_BASE}/news`)
          .then((r) => r.json())
          .then(setNews)
          .catch(() => {});
      }
    }
  }, [activeTab, schemes.length, news.length]);

  useEffect(() => {
    if (activeTab === 'mandi' && mandiData.records.length === 0) {
      fetch(`${API_BASE}/mandi-prices?state=Odisha`)
        .then((r) => r.json())
        .then(setMandiData)
        .catch(() => {});
    }
  }, [activeTab, mandiData.records.length]);

  const MANDI_LOCAL_ALIASES = {
    bhindi: 'ladies finger', okra: 'ladies finger', rice: 'paddy', moong: 'green gram',
    chilli: 'green chilli', potala: 'pointed gourd', parwal: 'pointed gourd', karela: 'bitter gourd',
    lauki: 'bottle gourd', palak: 'spinach', টমেটো: 'tomato', পেঁয়াজ: 'onion', আলু: 'potato',
    বেগুন: 'brinjal', আম: 'mango', কলা: 'banana', আপেল: 'apple', পেঁপে: 'papaya',
    ଟମାଟୋ: 'tomato', ପିଆଜ: 'onion', ଆଳୁ: 'potato', ବାଇଗଣ: 'brinjal', ଆମ୍ବ: 'mango', କଦଳୀ: 'banana', ସେଓ: 'apple',
    टमाटर: 'tomato', प्याज: 'onion', आलू: 'potato', आम: 'mango', केला: 'banana', सेब: 'apple'
  };

  const filteredMandiRecords = (mandiData.records || []).filter((m) => {
    const catOk = mandiCategory === 'All' || (m.category || '').toLowerCase() === mandiCategory.toLowerCase();
    if (!catOk) return false;
    const rawQ = mandiQuery.trim().toLowerCase();
    if (!rawQ) return true;
    const q = MANDI_LOCAL_ALIASES[rawQ] || rawQ;
    return (
      (m.commodity || '').toLowerCase().includes(q) ||
      (m.variety || '').toLowerCase().includes(q) ||
      (m.market || '').toLowerCase().includes(q) ||
      (m.district || '').toLowerCase().includes(q)
    );
  }).sort((a, b) => {
    const pref = (user?.preferred_crop || '').trim().toLowerCase();
    if (!pref) return 0;
    const aMatch = (a.commodity || '').toLowerCase().includes(pref) ? 1 : 0;
    const bMatch = (b.commodity || '').toLowerCase().includes(pref) ? 1 : 0;
    return bMatch - aMatch;
  });

  useEffect(() => {
    if (activeTab !== 'weather') return;
    let cancelled = false;
    fetch(`${API_BASE}/weather?area=${encodeURIComponent(weatherArea)}`)
      .then((r) => r.json())
      .then((data) => {
        if (cancelled) return;
        setWeather(data);
        if (voiceEnabled && data?.area) {
          speakText(formatWeatherSpeech(data, language), language, 'weather', false);
        }
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [activeTab, weatherArea]);

  return (
    <div className="page-wrapper">
      {/* HERO SECTION */}
      <section className="hero-section" ref={heroRef}>
        <div className="hero-overlay" />
        <nav className="top-nav">
          <div className="brand">🌾 KrishakBandhu</div>
          <div className="nav-links">
            <button className="nav-link-btn" onClick={() => heroRef.current?.scrollIntoView({ behavior: 'smooth' })}>
              {t.navHome}
            </button>
            <button className={`nav-link-btn ${activeTab === 'assistant' ? 'active' : ''}`} onClick={() => scrollToWorkspace('assistant')}>
              {t.navAI}
            </button>
            <button className={`nav-link-btn ${activeTab === 'schemes' ? 'active' : ''}`} onClick={() => scrollToWorkspace('schemes')}>
              {t.navSchemes}
            </button>
            <button className={`nav-link-btn ${activeTab === 'weather' ? 'active' : ''}`} onClick={() => scrollToWorkspace('weather')}>
              {t.navWeather}
            </button>
            <button className={`nav-link-btn ${activeTab === 'helpline' ? 'active' : ''}`} onClick={() => scrollToWorkspace('helpline')}>
              {t.navHelpline}
            </button>
          </div>
          <div className="nav-actions">
            <select
              className="lang-pill"
              value={language}
              onChange={(e) => setLanguage(e.target.value)}
              aria-label="Select Language"
            >
              {LANGUAGES.map((l) => (
                <option key={l.code} value={l.code}>{l.label}</option>
              ))}
            </select>
            {language !== 'en-IN' && (
              <button
                className="nav-call-btn"
                onClick={() => setLanguage('en-IN')}
                title="Switch back to English"
              >
                EN
              </button>
            )}
            <a href="tel:18001801551" className="nav-call-btn">📞 1800-180-1551</a>
            {user ? (
              <button className="nav-call-btn" onClick={handleLogout} title="Click to logout">
                👤 {user.name} (Logout)
              </button>
            ) : (
              <button className="nav-call-btn" onClick={() => setShowAuthModal(true)}>
                👤 {t.loginSignup}
              </button>
            )}
          </div>
        </nav>

        <div className="hero-content">
          <h1>
            {t.heroTitle1} <br />
            <span className="serif-italic">{t.heroTitle2}</span>
          </h1>
          <p className="hero-sub">{t.heroSub}</p>
          <div className="hero-ctas">
            <button className="cta-lime" onClick={() => scrollToWorkspace('assistant')}>
              {t.startVoice} <span className="arrow-circle">↗</span>
            </button>
            <a href="tel:18001801551" className="cta-glass">
              {t.callKCC}
            </a>
          </div>
        </div>

        <div className="hero-footer">
          <button className="scroll-link" onClick={() => scrollToWorkspace()}>
            SCROLL ↓
          </button>
          <div className="trust-rating">
            <span className="star">★</span> <strong>4.9</strong>
            <span className="divider">•</span>
            <span>{t.farmersLabel}</span>
          </div>
        </div>
      </section>

      {/* TRUSTED SOURCES STRIP */}
      <section className="trusted-strip">
        <span className="trusted-label">{t.trustedLabel}</span>
        <div className="trusted-logos">
          <a href="https://pmkisan.gov.in/" target="_blank" rel="noreferrer" className="portal-box">📜 PM-KISAN ↗</a>
          <a href="https://cmkisan.odisha.gov.in/" target="_blank" rel="noreferrer" className="portal-box">🌾 CM-KISAN Odisha ↗</a>
          <a href="https://pmfby.gov.in/" target="_blank" rel="noreferrer" className="portal-box">🛡️ PMFBY ↗</a>
          <a href="https://www.myscheme.gov.in/schemes/kcc" target="_blank" rel="noreferrer" className="portal-box">💳 Kisan Credit Card ↗</a>
          <a href="https://soilhealth.dac.gov.in/" target="_blank" rel="noreferrer" className="portal-box">🧪 Soil Health Card ↗</a>
          <a href="https://pmksy.gov.in/" target="_blank" rel="noreferrer" className="portal-box">💧 PMKSY ↗</a>
        </div>
      </section>

      {/* PRIVACY CONSENT BANNER */}
      {!consentGiven && (
        <div className="consent-bar">
          <p>{t.consentText}</p>
          <button className="cta-lime small" onClick={() => setConsentGiven(true)}>{t.agreeBtn}</button>
        </div>
      )}

      {/* PERSONALISED FARMER BAR (only shown when signed in) */}
      {user && (
        <div className="consent-bar" style={{ background: '#eef8c8', borderColor: '#c5e83a' }}>
          <div>
            <strong>🌾 Welcome, {user.name}</strong>
            {user.district && <> • 📍 {user.district}</>}
            {user.preferred_crop && <> • 🌱 {user.preferred_crop}</>}
          </div>
          <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap' }}>
            <button className="nav-link-btn active" onClick={() => scrollToWorkspace('weather')}>My District Weather</button>
            <button className="nav-link-btn active" onClick={() => scrollToWorkspace('mandi')}>My Crop Price</button>
            <button className="nav-link-btn active" onClick={() => scrollToWorkspace('schemes')}>My Schemes ({mySchemes.length})</button>
          </div>
        </div>
      )}

      {/* SOLUTIONS & INTERACTIVE WORKSPACE */}
      <section className="solutions-section" ref={workspaceRef}>
        <div className="section-header">
          <div>
            <span className="eyebrow">• {t.eyebrow}</span>
            <h2>
              {t.sectionTitle1} <br />
              <span className="serif-italic">{t.sectionTitle2}</span>
            </h2>
          </div>
          <p className="section-desc">{t.sectionDesc}</p>
        </div>

        <div className="solutions-grid">
          <div className="accordion-list">
            {SOLUTIONS.map((item) => {
              const isActive = activeTab === item.id;
              return (
                <div
                  key={item.id}
                  className={`accordion-item ${isActive ? 'active' : ''}`}
                  onClick={() => setActiveTab(item.id)}
                >
                  <div className="accordion-head">
                    <div className="accordion-title-wrap">
                      <span className="icon-badge">{item.icon}</span>
                      <h3>{item.title}</h3>
                    </div>
                    <span className="plus-minus">{isActive ? '−' : '+'}</span>
                  </div>
                  {isActive && <p className="accordion-body">{item.summary}</p>}
                </div>
              );
            })}
          </div>

          <div className="interactive-panel">
            {activeTab === 'assistant' && (
              <div className="panel-inner">
                <div className="panel-top">
                  <h3>🎙️ Voice Q&amp;A ({LANGUAGES.find((l) => l.code === language)?.label})</h3>
                  <label className="voice-toggle">
                    <input
                      type="checkbox"
                      checked={voiceEnabled}
                      onChange={(e) => {
                        setVoiceEnabled(e.target.checked);
                        if (!e.target.checked) stopSpeaking();
                      }}
                    />
                    {t.voiceReply}
                  </label>
                </div>

                <div className="chat-box">
                  {messages.map((m, idx) => (
                    <div key={idx} className={`chat-msg ${m.sender}`}>
                      <div>
                        <p>{m.text}</p>
                        {m.source && (
                          <small className="source-tag">
                            Source: <a href={m.source} target="_blank" rel="noreferrer">{m.source}</a> {m.date ? `• Verified: ${m.date}` : ''}
                          </small>
                        )}
                        {m.unsure && (
                          <div style={{ marginTop: '0.45rem' }}>
                            <a href="tel:18001801551" className="kcc-btn-inline">📞 Call Expert (1800-180-1551)</a>
                          </div>
                        )}
                      </div>
                      {m.sender === 'bot' && (
                        <div style={{ display: 'flex', flexDirection: 'column', gap: '0.25rem' }}>
                          <button
                            className="speak-btn"
                            onClick={() => speakText(m.text, language, idx, true)}
                            title={speakingIdx === idx ? 'Stop' : 'Listen'}
                          >
                            {speakingIdx === idx ? '⏹️' : '🔊'}
                          </button>
                          {!m.isWelcome && m.question && (
                            <button
                              className="speak-btn"
                              title="Save Q&A to Profile"
                              onClick={() =>
                                withSaveConsent(async () => {
                                  const res = await fetch(`${API_BASE}/user/qa`, {
                                    method: 'POST',
                                    headers: { 'Content-Type': 'application/json', ...authHeaders() },
                                    body: JSON.stringify({
                                      question: m.question,
                                      answer: m.text,
                                      language,
                                      source_url: m.source || ''
                                    })
                                  });
                                  if (res.ok) setSavedQa((await res.json()).items || []);
                                })
                              }
                            >
                              💾
                            </button>
                          )}
                        </div>
                      )}
                    </div>
                  ))}
                </div>

                <div className="chat-controls">
                  <button className={`mic-btn ${listening ? 'listening' : ''}`} onClick={toggleListening}>
                    {listening ? '🛑 Stop' : '🎤 Speak'}
                  </button>
                  <input
                    type="text"
                    placeholder={listening ? `Listening (${language})... speak now` : 'Ask about PM-KISAN, CM-KISAN, PMFBY, KCC...'}
                    value={input}
                    onChange={(e) => setInput(e.target.value)}
                    onKeyDown={(e) => e.key === 'Enter' && sendMessage()}
                  />
                  <button className="cta-lime small" onClick={() => sendMessage()}>Send</button>
                </div>

                {user && savedQa.length > 0 && (
                  <div className="mini-card" style={{ marginTop: '0.5rem' }}>
                    <h4>💾 Saved Questions &amp; Answers ({savedQa.length})</h4>
                    {savedQa.map((item) => (
                      <div key={item.id} style={{ borderTop: '1px solid #eef0ec', paddingTop: '0.5rem', marginTop: '0.4rem' }}>
                        <p><strong>Q:</strong> {item.question}</p>
                        <p><strong>A:</strong> {item.answer}</p>
                        <div style={{ display: 'flex', gap: '0.5rem', alignItems: 'center', marginTop: '0.25rem' }}>
                          <button
                            type="button"
                            className="cta-lime small"
                            onClick={() => speakText(item.answer, item.language || language, `saved-${item.id}`, true)}
                          >
                            {speakingIdx === `saved-${item.id}` ? '⏹️ Stop' : '🔊 Replay Answer'}
                          </button>
                          <button
                            type="button"
                            className="link-btn"
                            onClick={async () => {
                              const res = await fetch(`${API_BASE}/user/qa/${item.id}`, {
                                method: 'DELETE',
                                headers: authHeaders()
                              });
                              if (res.ok) setSavedQa((await res.json()).items || []);
                            }}
                          >
                            Delete
                          </button>
                          <small className="source-tag">{item.saved_at}</small>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}

            {activeTab === 'schemes' && (
              <div className="panel-inner">
                <h3>📰 Latest Crop &amp; Agriculture News</h3>
                <div className="mini-grid">
                  {news.map((n, idx) => (
                    <div key={idx} className="mini-card">
                      <span className="badge info">{n.source}</span>
                      <h4>{n.title}</h4>
                      {n.description && <p>{n.description}...</p>}
                      <small className="source-tag">
                        <a href={n.link} target="_blank" rel="noreferrer">Read full article ↗</a> • {n.pubDate}
                      </small>
                    </div>
                  ))}
                </div>

                <h3 style={{ marginTop: '1rem' }}>🏛️ Verified Government Schemes &amp; Document Checklist</h3>
                <div className="mini-grid">
                  {schemes.map((s, idx) => {
                    const savedEntry = mySchemes.find((ms) => ms.scheme_id === s.id);
                    const isSaved = Boolean(savedEntry);
                    const checkedDocs = savedEntry?.checked_docs || [];
                    return (
                      <div key={s.id || idx} className="mini-card">
                        <div className="panel-top">
                          <span className="badge info">{s.level || 'central'}</span>
                          <button
                            type="button"
                            className="link-btn"
                            onClick={() =>
                              withSaveConsent(async () => {
                                const res = await fetch(`${API_BASE}/user/schemes/toggle`, {
                                  method: 'POST',
                                  headers: { 'Content-Type': 'application/json', ...authHeaders() },
                                  body: JSON.stringify({ scheme_id: s.id })
                                });
                                if (res.ok) setMySchemes((await res.json()).saved || []);
                              })
                            }
                          >
                            {isSaved ? '✅ Saved in My Schemes' : '📌 Save to My Schemes'}
                          </button>
                        </div>
                        <h4>{s.scheme}</h4>
                        <p>{s.content?.slice(0, 160)}...</p>
                        <p style={{ fontSize: '0.8rem', color: '#1b5e20', fontWeight: 600 }}>
                          {s.qualification_note || 'You may qualify — confirm eligibility and documents on the official portal.'}
                        </p>
                        {s.documents_required?.length > 0 && (
                          <div style={{ marginTop: '0.35rem', borderTop: '1px solid #f1f5f9', paddingTop: '0.35rem' }}>
                            <strong style={{ fontSize: '0.82rem' }}>Documents Checklist:</strong>
                            {s.documents_required.map((doc) => {
                              const checked = checkedDocs.includes(doc);
                              return (
                                <label key={doc} style={{ display: 'flex', gap: '0.4rem', alignItems: 'flex-start', fontSize: '0.8rem', marginTop: '0.2rem', cursor: 'pointer' }}>
                                  <input
                                    type="checkbox"
                                    checked={checked}
                                    onChange={() =>
                                      withSaveConsent(async () => {
                                        const res = await fetch(`${API_BASE}/user/schemes/doc`, {
                                          method: 'POST',
                                          headers: { 'Content-Type': 'application/json', ...authHeaders() },
                                          body: JSON.stringify({ scheme_id: s.id, document: doc })
                                        });
                                        if (res.ok) setMySchemes((await res.json()).saved || []);
                                      })
                                    }
                                  />
                                  <span style={{ textDecoration: checked ? 'line-through' : 'none', color: checked ? '#6b7280' : '#182218' }}>{doc}</span>
                                </label>
                              );
                            })}
                          </div>
                        )}
                        <small className="source-tag">
                          Source: <a href={s.source_url} target="_blank" rel="noreferrer">{s.source_url}</a> • Verified: {s.last_verified}
                        </small>
                      </div>
                    );
                  })}
                </div>
              </div>
            )}

            {activeTab === 'disease' && (
              <div className="panel-inner">
                <h3>🌿 Leaf Disease Detection (ML)</h3>
                <div className="upload-box">
                  <select className="lang-pill dark" value={leafCrop} onChange={(e) => setLeafCrop(e.target.value)}>
                    <option value="auto">Auto-Detect Plant / Tree (AI)</option>
                    <option value="Mango Tree">Mango Tree</option>
                    <option value="Banana Plant">Banana Plant</option>
                    <option value="Rice / Paddy">Rice / Paddy</option>
                    <option value="Neem Tree">Neem Tree</option>
                    <option value="Coconut Palm">Coconut Palm</option>
                    <option value="Guava Tree">Guava Tree</option>
                    <option value="Papaya Tree">Papaya Tree</option>
                    <option value="Lemon / Citrus / Orange Tree">Lemon / Citrus / Orange</option>
                    <option value="Banyan Tree">Banyan Tree</option>
                    <option value="Peepal Tree">Peepal Tree</option>
                    <option value="Tulsi (Holy Basil)">Tulsi (Holy Basil)</option>
                    <option value="Rose Plant">Rose Plant</option>
                    <option value="Wheat">Wheat</option>
                    <option value="Tomato Plant">Tomato</option>
                    <option value="Potato Plant">Potato</option>
                    <option value="Brinjal / Eggplant">Brinjal / Eggplant</option>
                    <option value="Chilli / Bell Pepper">Chilli / Bell Pepper</option>
                    <option value="Okra (Bhindi)">Okra (Bhindi)</option>
                    <option value="Corn / Maize">Corn / Maize</option>
                    <option value="Apple Tree">Apple Tree</option>
                  </select>
                  <label className="file-upload-zone">
                    <input type="file" accept="image/*" onChange={handleLeafSelect} />
                    <span className="file-upload-icon">📷</span>
                    <span className="file-upload-title">
                      {leafFile ? leafFile.name : 'Choose a Leaf Photo'}
                    </span>
                    <span className="file-upload-sub">
                      {leafFile ? 'Click to change photo' : 'Supports JPG, PNG, WEBP (up to 15 MB)'}
                    </span>
                  </label>
                  {leafPreview && (
                    <img src={leafPreview} alt="Uploaded leaf preview" className="leaf-preview" />
                  )}
                  <button
                    className="cta-lime small"
                    onClick={analyzeLeaf}
                    disabled={!leafFile || analyzingLeaf}
                  >
                    {analyzingLeaf ? 'Analyzing...' : 'Analyze Leaf'}
                  </button>
                  {diseaseError && <p className="auth-error">{diseaseError}</p>}
                </div>

                {diseaseResult && (
                  <div className="mini-card">
                    <div className="panel-top">
                      <h4>🌱 {diseaseResult.plant_or_tree || diseaseResult.crop} — {diseaseResult.disease}</h4>
                      <span className="badge info">
                        {diseaseResult.confidence_label || (diseaseResult.known_well ? 'Possible Match' : 'Uncertain — Call Helpline')}
                      </span>
                    </div>
                    <p style={{ background: '#fff7ed', border: '1px solid #fed7aa', padding: '0.55rem 0.75rem', borderRadius: '8px', fontSize: '0.86rem' }}>
                      <strong>⚠️ {diseaseResult.helpline_notice || diseaseResult.disclaimer}</strong>
                    </p>
                    <p><strong>Plant / Tree:</strong> {diseaseResult.plant_or_tree || diseaseResult.crop} • <strong>Severity:</strong> {diseaseResult.severity}</p>
                    <p><strong>Guidance:</strong> {diseaseResult.treatment}</p>
                    <p><strong>Prevention:</strong> {diseaseResult.prevention}</p>
                    {diseaseResult.top_two?.length > 0 && (
                      <p>
                        <strong>Top-2 Possible Results:</strong>{' '}
                        {diseaseResult.top_two.map((p) => p.label).join(' | ')}
                      </p>
                    )}
                    <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap', marginTop: '0.4rem', alignItems: 'center' }}>
                      <button
                        type="button"
                        className="cta-lime small"
                        onClick={() => {
                          speakText(formatDiseaseSpeech(diseaseResult, language), language, 'disease', true);
                        }}
                      >
                        {speakingIdx === 'disease' ? '⏹️ Stop Voice' : '🔊 Speak Result'}
                      </button>
                      <a href="tel:18001801551" className="kcc-btn-inline">📞 Call Kisan Call Centre (1800-180-1551)</a>
                    </div>
                    <div style={{ display: 'flex', gap: '0.5rem', marginTop: '0.5rem', flexWrap: 'wrap' }}>
                      <input
                        type="text"
                        placeholder="Optional note (e.g. North plot, 2 leaves)..."
                        value={scanNote}
                        onChange={(e) => setScanNote(e.target.value)}
                        style={{ flex: 1, minWidth: '180px', padding: '0.45rem 0.75rem', borderRadius: '8px', border: '1px solid #d1d5db' }}
                      />
                      <button
                        type="button"
                        className="cta-lime small"
                        onClick={() =>
                          withSaveConsent(async () => {
                            const res = await fetch(`${API_BASE}/user/scans`, {
                              method: 'POST',
                              headers: { 'Content-Type': 'application/json', ...authHeaders() },
                              body: JSON.stringify({
                                plant_or_tree: diseaseResult.plant_or_tree || diseaseResult.crop,
                                possible_condition: diseaseResult.disease,
                                top_two: diseaseResult.top_two || [],
                                note: scanNote
                              })
                            });
                            if (res.ok) {
                              setScanHistory((await res.json()).items || []);
                              setScanNote('');
                            }
                          })
                        }
                      >
                        📝 Save Result (No Photo Stored)
                      </button>
                    </div>
                    <small className="source-tag">{diseaseResult.model}</small>
                  </div>
                )}

                {user && scanHistory.length > 0 && (
                  <div className="mini-card">
                    <h4>📋 My Leaf Scan History ({scanHistory.length})</h4>
                    {scanHistory.map((sc) => (
                      <div key={sc.id} style={{ borderTop: '1px solid #eef0ec', paddingTop: '0.45rem', marginTop: '0.35rem' }}>
                        <p><strong>{sc.date}</strong> — {sc.plant_or_tree}: {sc.possible_condition}</p>
                        {sc.note && <p style={{ fontSize: '0.82rem', color: '#4b5563' }}>Note: {sc.note}</p>}
                        <button
                          type="button"
                          className="link-btn"
                          onClick={async () => {
                            const res = await fetch(`${API_BASE}/user/scans/${sc.id}`, {
                              method: 'DELETE',
                              headers: authHeaders()
                            });
                            if (res.ok) setScanHistory((await res.json()).items || []);
                          }}
                        >
                          Delete
                        </button>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}

            {activeTab === 'weather' && (
              <div className="panel-inner">
                <div className="panel-top">
                  <h3>🌦️ Area Weather (OpenWeather / IMD)</h3>
                  <select className="lang-pill dark" value={weatherArea} onChange={(e) => setWeatherArea(e.target.value)}>
                    <option value="odisha">Bhubaneswar / Odisha</option>
                    <option value="puri">Puri / Coastal Odisha</option>
                    <option value="sambalpur">Sambalpur / Western Odisha</option>
                  </select>
                </div>
                <form
                  className="chat-controls"
                  style={{ position: 'relative' }}
                  onSubmit={(e) => {
                    e.preventDefault();
                    if (weatherSearch.trim()) {
                      setWeatherArea(weatherSearch.trim());
                      setShowCitySuggestions(false);
                    }
                  }}
                >
                  <input
                    type="text"
                    placeholder="Search any city or district (e.g. Cuttack, Balasore, Rourkela)..."
                    value={weatherSearch}
                    onFocus={() => setShowCitySuggestions(true)}
                    onBlur={() => setTimeout(() => setShowCitySuggestions(false), 180)}
                    onChange={(e) => {
                      setWeatherSearch(e.target.value);
                      setShowCitySuggestions(true);
                    }}
                  />
                  <button type="submit" className="cta-lime small">Search</button>
                  {showCitySuggestions && (
                    <div
                      style={{
                        position: 'absolute',
                        top: '105%',
                        left: 0,
                        right: 90,
                        background: '#ffffff',
                        border: '1px solid #d1d5db',
                        borderRadius: '12px',
                        maxHeight: '190px',
                        overflowY: 'auto',
                        zIndex: 50,
                        boxShadow: '0 8px 20px rgba(0,0,0,0.12)'
                      }}
                    >
                      {INDIA_CITIES.filter((c) =>
                        c.toLowerCase().includes(weatherSearch.toLowerCase())
                      ).map((city) => (
                        <div
                          key={city}
                          onMouseDown={() => {
                            setWeatherSearch(city);
                            setWeatherArea(city);
                            setShowCitySuggestions(false);
                          }}
                          style={{
                            padding: '0.55rem 0.9rem',
                            cursor: 'pointer',
                            borderBottom: '1px solid #f3f4f6',
                            fontSize: '0.9rem'
                          }}
                        >
                          📍 {city}
                        </div>
                      ))}
                    </div>
                  )}
                </form>
                {weather && (
                  <div className="mini-card">
                    <div className="panel-top">
                      <h4>{weather.area}</h4>
                      <button
                        type="button"
                        className="cta-lime small"
                        onClick={() => {
                          speakText(formatWeatherSpeech(weather, language), language, 'weather', true);
                        }}
                      >
                        {speakingIdx === 'weather' ? '⏹️ Stop Voice' : '🔊 Speak Weather'}
                      </button>
                    </div>
                    <p style={{ fontSize: '1.6rem', fontWeight: 700, color: '#1b5e20' }}>{weather.temp} — {weather.condition}</p>
                    <p>Humidity: {weather.humidity} • Wind: {weather.wind}</p>
                    <p><strong>Advisory:</strong> {weather.advisory}</p>
                    <small className="source-tag">Source: {weather.source} • Verified: {weather.last_verified}</small>
                  </div>
                )}
              </div>
            )}

            {activeTab === 'mandi' && (
              <div className="panel-inner">
                <div className="panel-top">
                  <h3>🛒 {t.solMandi || 'Fruits, Vegetables & Mandi Prices (OGD)'}</h3>
                  <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap', alignItems: 'center' }}>
                    <select className="lang-pill dark" value={mandiCategory} onChange={(e) => setMandiCategory(e.target.value)}>
                      <option value="All">All (Fruits &amp; Vegetables)</option>
                      <option value="Fruit">Fruits</option>
                      <option value="Vegetable">Vegetables</option>
                      <option value="Grain/Pulse">Grains &amp; Pulses</option>
                    </select>
                    {filteredMandiRecords.length > 0 && (
                      <button
                        type="button"
                        className="cta-lime small"
                        onClick={() => {
                          speakText(formatMandiSpeech(filteredMandiRecords[0], language), language, 'mandi', true);
                        }}
                      >
                        {speakingIdx === 'mandi' ? '⏹️ Stop Voice' : '🔊 Speak Price'}
                      </button>
                    )}
                  </div>
                </div>
                <div className="chat-controls">
                  <input
                    type="text"
                    placeholder="Search fruit, vegetable, or crop (e.g. Banana, Mango, Apple, Tomato, Onion)..."
                    value={mandiQuery}
                    onChange={(e) => setMandiQuery(e.target.value)}
                  />
                </div>
                <div className="mini-grid">
                  {filteredMandiRecords.map((m, idx) => (
                    <div key={idx} className="mini-card">
                      <span className="badge info">
                        {user?.preferred_crop && (m.commodity || '').toLowerCase().includes(user.preferred_crop.toLowerCase())
                          ? `⭐ Your Crop • ${m.market}`
                          : `${m.category || 'Mandi'} • ${m.market}`}
                      </span>
                      <h4>{m.commodity} ({m.variety || 'Local'})</h4>
                      <p style={{ fontSize: '1.15rem', fontWeight: 700, color: '#1b5e20' }}>
                        ₹{m.modal_price}/qtl (~₹{Math.round(Number(m.modal_price) / 100)}/kg)
                      </p>
                      <p>Min: ₹{m.min_price} • Max: ₹{m.max_price}</p>
                      <small className="source-tag">Source: {mandiData.source} • Date: {m.arrival_date}</small>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {activeTab === 'helpline' && (
              <div className="panel-inner">
                <h3>📞 Farmer Helpline Numbers</h3>
                <div className="mini-grid">
                  <div className="mini-card">
                    <h4>Kisan Call Centre (Toll-Free)</h4>
                    <p>24x7 agriculture expert support in Odia, Hindi &amp; English.</p>
                    <a href="tel:18001801551" className="cta-lime small">📞 Call 1800-180-1551</a>
                  </div>
                  <div className="mini-card">
                    <h4>PM-KISAN Helpline</h4>
                    <p>Support for PM-KISAN installment &amp; eKYC status.</p>
                    <a href="tel:155261" className="cta-lime small">📞 Call 155261</a>
                  </div>
                  <div className="mini-card">
                    <h4>Odisha Krushi Samrudhi</h4>
                    <p>State agriculture department helpline for Odisha farmers.</p>
                    <a href="tel:155333" className="cta-lime small">📞 Call 155333</a>
                  </div>
                  <div className="mini-card">
                    <h4>Disaster / Weather Emergency</h4>
                    <p>State emergency helpline for cyclones, floods &amp; drought.</p>
                    <a href="tel:1070" className="cta-lime small">📞 Call 1070</a>
                  </div>
                </div>
              </div>
            )}
          </div>
        </div>
      </section>

      <footer className="site-footer">
        <div className="footer-container">
          <div className="footer-grid">
            <div className="footer-brand">
              <h3>🌾 KrishakBandhu</h3>
              <p>
                Odia-first voice and AI advisory assistant helping farmers in Odisha
                understand government agricultural schemes, crop health, local weather,
                and mandi prices.
              </p>
              <div className="footer-badges">
                <span className="footer-badge">ଓଡ଼ିଆ • Odia</span>
                <span className="footer-badge">हिंदी • Hindi</span>
                <span className="footer-badge">English</span>
              </div>
            </div>

            <div className="footer-col">
              <h4>Services</h4>
              <ul>
                {SOLUTIONS.map((item) => (
                  <li key={item.id}>
                    <button
                      type="button"
                      className="footer-link-btn"
                      onClick={() => {
                        setActiveTab(item.id);
                        window.scrollTo({ top: 0, behavior: 'smooth' });
                      }}
                    >
                      {item.icon} {item.title}
                    </button>
                  </li>
                ))}
              </ul>
            </div>

            <div className="footer-col">
              <h4>Official Portals</h4>
              <ul>
                <li><a href="https://pmkisan.gov.in" target="_blank" rel="noreferrer">PM-KISAN Portal</a></li>
                <li><a href="https://cmkisan.odisha.gov.in" target="_blank" rel="noreferrer">CM-KISAN Odisha</a></li>
                <li><a href="https://pmfby.gov.in" target="_blank" rel="noreferrer">PMFBY Crop Insurance</a></li>
                <li><a href="https://fup.odisha.gov.in" target="_blank" rel="noreferrer">Krushak Odisha</a></li>
                <li><a href="https://agri.odisha.gov.in" target="_blank" rel="noreferrer">Odisha Agriculture Dept</a></li>
                <li><a href="https://soilhealth.dac.gov.in" target="_blank" rel="noreferrer">Soil Health Card</a></li>
              </ul>
            </div>

            <div className="footer-col">
              <h4>24×7 Farmer Helplines</h4>
              <ul className="footer-helplines">
                <li>
                  <span>Kisan Call Centre</span>
                  <a href="tel:18001801551">1800-180-1551</a>
                </li>
                <li>
                  <span>Odisha Krushi Samrudhi</span>
                  <a href="tel:155333">155333</a>
                </li>
                <li>
                  <span>PMFBY Crop Insurance</span>
                  <a href="tel:14447">14447</a>
                </li>
                <li>
                  <span>Disaster Emergency</span>
                  <a href="tel:1070">1070</a>
                </li>
              </ul>
            </div>
          </div>

          <div className="footer-bottom">
            <p className="footer-disclaimer">
              Disclaimer: Information shown is sourced from public government portals for farmer awareness. Always verify final eligibility, amounts, and deadlines on official portals.
            </p>
            <p className="footer-copy">
              © 2026 KrishakBandhu • Built for Farmers of Odisha (HackOdisha 6.0)
            </p>
          </div>
        </div>
      </footer>

      {showAuthModal && (
        <div className="modal-backdrop" onClick={() => setShowAuthModal(false)}>
          <div className="auth-modal" onClick={(e) => e.stopPropagation()}>
            <div className="panel-top">
              <h3>{authMode === 'login' ? '👤 Farmer Login' : '🌾 Farmer Sign Up'}</h3>
              <button className="speak-btn" onClick={() => setShowAuthModal(false)}>✕</button>
            </div>
            <form className="auth-form" onSubmit={handleAuthSubmit}>
              {authMode === 'signup' && (
                <>
                  <input
                    type="text"
                    placeholder="Full Name"
                    required
                    value={authForm.name}
                    onChange={(e) => setAuthForm({ ...authForm, name: e.target.value })}
                  />
                  <input
                    type="text"
                    placeholder="District (e.g. Cuttack)"
                    required
                    value={authForm.district}
                    onChange={(e) => setAuthForm({ ...authForm, district: e.target.value })}
                  />
                  <input
                    type="text"
                    placeholder="Crop you grow (e.g. Paddy, Tomato, Mango)"
                    required
                    value={authForm.preferred_crop}
                    onChange={(e) => setAuthForm({ ...authForm, preferred_crop: e.target.value })}
                  />
                </>
              )}
              <input
                type="tel"
                placeholder="Phone Number"
                required
                value={authForm.phone}
                onChange={(e) => setAuthForm({ ...authForm, phone: e.target.value })}
              />
              <input
                type="password"
                placeholder="Password"
                required
                value={authForm.password}
                onChange={(e) => setAuthForm({ ...authForm, password: e.target.value })}
              />
              {authError && <p className="auth-error">{authError}</p>}
              <button type="submit" className="cta-lime">
                {authMode === 'login' ? 'Login' : 'Create Account'}
              </button>
            </form>
            <p className="auth-switch">
              {authMode === 'login' ? 'New farmer? ' : 'Already registered? '}
              <button
                type="button"
                className="link-btn"
                onClick={() => {
                  setAuthMode(authMode === 'login' ? 'signup' : 'login');
                  setAuthError('');
                }}
              >
                {authMode === 'login' ? 'Sign Up' : 'Login'}
              </button>
            </p>
          </div>
        </div>
      )}
      {showSaveConsent && (
        <div className="modal-backdrop" onClick={() => setShowSaveConsent(false)}>
          <div className="auth-modal" onClick={(e) => e.stopPropagation()}>
            <div className="panel-top">
              <h3>🔒 {(DATA_CONSENT_TEXT[language] || DATA_CONSENT_TEXT['en-IN']).title}</h3>
              <button className="speak-btn" onClick={() => setShowSaveConsent(false)}>✕</button>
            </div>
            <p style={{ fontSize: '0.92rem', color: '#374151' }}>
              {(DATA_CONSENT_TEXT[language] || DATA_CONSENT_TEXT['en-IN']).body}
            </p>
            <div style={{ display: 'flex', gap: '0.5rem', justifyContent: 'flex-end' }}>
              <button type="button" className="link-btn" onClick={() => setShowSaveConsent(false)}>Cancel</button>
              <button type="button" className="cta-lime small" onClick={acceptSaveConsent}>
                {(DATA_CONSENT_TEXT[language] || DATA_CONSENT_TEXT['en-IN']).agree}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
