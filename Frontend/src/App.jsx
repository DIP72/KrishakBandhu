import { useState, useEffect, useRef } from 'react';
import './index.css';

const API_BASE = 'http://localhost:8000/api';

const LANGUAGES = [
  { code: 'or-IN', label: 'ଓଡ଼ିଆ (Odia)' },
  { code: 'hi-IN', label: 'हिन्दी (Hindi)' },
  { code: 'en-IN', label: 'English' }
];

const SOLUTIONS = [
  {
    id: 'assistant',
    icon: '🎙️',
    title: 'Odia-First Voice Assistant',
    summary: 'Ask farming scheme questions by voice or text in Odia, Hindi, or English. Answers come only from verified scheme documents.'
  },
  {
    id: 'schemes',
    icon: '🏛️',
    title: 'Verified Government Schemes',
    summary: 'Browse PM-KISAN, CM-KISAN Odisha, PMFBY, Kisan Credit Card, Soil Health Card, and PMKSY with official source links.'
  },
  {
    id: 'disease',
    icon: '🌿',
    title: 'Leaf Disease Detection (ML)',
    summary: 'Upload a photo of a crop leaf or stem to screen for common diseases and get preliminary treatment & prevention guidance.'
  }
];

export default function App() {
  const [activeTab, setActiveTab] = useState('assistant');
  const [language, setLanguage] = useState('or-IN');
  const [consentGiven, setConsentGiven] = useState(false);

  // Voice Assistant
  const [messages, setMessages] = useState([
    {
      sender: 'bot',
      text: 'ନମସ୍କାର! ସରକାରୀ କୃଷି ଯୋଜନା (PM-KISAN, CM-KISAN, PMFBY, KCC) ବିଷୟରେ ପଚାରନ୍ତୁ।',
      source: 'https://agricoop.nic.in',
      date: '2026-12-13'
    }
  ]);
  const [input, setInput] = useState('');
  const [listening, setListening] = useState(false);
  const [voiceEnabled, setVoiceEnabled] = useState(true);
  const recognitionRef = useRef(null);

  // Schemes
  const [schemes, setSchemes] = useState([]);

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
  const [authForm, setAuthForm] = useState({ name: '', phone: '', password: '', state: 'Odisha' });
  const [authError, setAuthError] = useState('');

  // Leaf Disease Detection
  const [leafFile, setLeafFile] = useState(null);
  const [leafPreview, setLeafPreview] = useState('');
  const [diseaseResult, setDiseaseResult] = useState(null);
  const [analyzingLeaf, setAnalyzingLeaf] = useState(false);

  const workspaceRef = useRef(null);

  const scrollToWorkspace = (tabId) => {
    if (tabId) setActiveTab(tabId);
    workspaceRef.current?.scrollIntoView({ behavior: 'smooth' });
  };

  const speakText = (text, langCode) => {
    if (!voiceEnabled || !('speechSynthesis' in window)) return;
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = langCode;
    utterance.rate = 0.95;
    window.speechSynthesis.speak(utterance);
  };

  const sendMessage = async (textToSend) => {
    const query = (textToSend ?? input).trim();
    if (!query) return;

    setMessages((prev) => [...prev, { sender: 'user', text: query }]);
    setInput('');

    try {
      const res = await fetch(`${API_BASE}/ask`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ question: query, language })
      });
      const data = await res.json();
      setMessages((prev) => [
        ...prev,
        {
          sender: 'bot',
          text: data.answer,
          source: data.source_url,
          date: data.last_verified,
          unsure: data.unsure
        }
      ]);
      speakText(data.answer, language);
    } catch {
      setMessages((prev) => [
        ...prev,
        { sender: 'bot', text: 'Cannot reach backend server. Please call Kisan Call Centre: 1800-180-1551.' }
      ]);
    }
  };

  const toggleListening = () => {
    if (!consentGiven) {
      alert('Please accept the privacy consent first to use the microphone.');
      return;
    }
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRecognition) {
      alert('Speech recognition is not supported in this browser. Please use Chrome or Edge.');
      return;
    }
    if (listening && recognitionRef.current) {
      recognitionRef.current.stop();
      setListening(false);
      return;
    }

    const recognition = new SpeechRecognition();
    recognition.lang = language;
    recognition.interimResults = false;
    recognition.onstart = () => setListening(true);
    recognition.onend = () => setListening(false);
    recognition.onerror = () => setListening(false);
    recognition.onresult = (e) => sendMessage(e.results[0][0].transcript);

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
      setAuthForm({ name: '', phone: '', password: '', state: 'Odisha' });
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
  };

  const analyzeLeaf = async () => {
    if (!leafFile) return;
    setAnalyzingLeaf(true);
    try {
      const formData = new FormData();
      formData.append('file', leafFile);
      const res = await fetch(`${API_BASE}/detect-disease`, {
        method: 'POST',
        body: formData
      });
      const data = await res.json();
      setDiseaseResult(data);
    } catch {
      alert('Could not reach backend server. Make sure FastAPI is running on port 8000.');
    } finally {
      setAnalyzingLeaf(false);
    }
  };

  useEffect(() => {
    if (activeTab === 'schemes' && schemes.length === 0) {
      fetch(`${API_BASE}/schemes`)
        .then((r) => r.json())
        .then(setSchemes)
        .catch(() => {});
    }
  }, [activeTab, schemes.length]);

  return (
    <div className="page-wrapper">
      {/* HERO SECTION */}
      <section className="hero-section">
        <div className="hero-overlay" />
        <nav className="top-nav">
          <div className="brand">🌾 KrishakBandhu</div>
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
            <a href="tel:18001801551" className="nav-call-btn">📞 1800-180-1551</a>
            {user ? (
              <button className="nav-call-btn" onClick={handleLogout} title="Click to logout">
                👤 {user.name} (Logout)
              </button>
            ) : (
              <button className="nav-call-btn" onClick={() => setShowAuthModal(true)}>
                👤 Login / Sign Up
              </button>
            )}
          </div>
        </nav>

        <div className="hero-content">
          <h1>
            Smart Farming for <br />
            <span className="serif-italic">Future Generations</span>
          </h1>
          <p className="hero-sub">
            Odia-first voice assistant helping farmers in Odisha understand verified
            government agricultural schemes with official sources.
          </p>
          <div className="hero-ctas">
            <button className="cta-lime" onClick={() => scrollToWorkspace('assistant')}>
              Start Voice Assistant <span className="arrow-circle">↗</span>
            </button>
            <a href="tel:18001801551" className="cta-glass">
              Call Kisan Call Centre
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
            <span>Odisha Farmers</span>
          </div>
        </div>
      </section>

      {/* TRUSTED SOURCES STRIP */}
      <section className="trusted-strip">
        <span className="trusted-label">Verified data from<br />official portals</span>
        <div className="trusted-logos">
          <span>📜 PM-KISAN</span>
          <span>🌾 CM-KISAN Odisha</span>
          <span>🛡️ PMFBY</span>
          <span>💳 Kisan Credit Card</span>
          <span>🧪 Soil Health Card</span>
          <span>💧 PMKSY</span>
        </div>
      </section>

      {/* PRIVACY CONSENT BANNER */}
      {!consentGiven && (
        <div className="consent-bar">
          <p>
            <strong>Privacy &amp; Consent:</strong> We only use your microphone for voice questions. No personal data is stored.
          </p>
          <button className="cta-lime small" onClick={() => setConsentGiven(true)}>I Agree</button>
        </div>
      )}

      {/* SOLUTIONS & INTERACTIVE WORKSPACE */}
      <section className="solutions-section" ref={workspaceRef}>
        <div className="section-header">
          <div>
            <span className="eyebrow">• About KrishakBandhu</span>
            <h2>
              Verified Scheme Answers <br />
              <span className="serif-italic">In Your Language</span>
            </h2>
          </div>
          <p className="section-desc">
            Every answer is grounded in verified government scheme documents and shows its official source link and last-verified date.
          </p>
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
                    <input type="checkbox" checked={voiceEnabled} onChange={(e) => setVoiceEnabled(e.target.checked)} />
                    Voice Reply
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
                        <button className="speak-btn" onClick={() => speakText(m.text, language)} title="Listen">🔊</button>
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
                    placeholder="Ask about PM-KISAN, CM-KISAN, PMFBY, KCC..."
                    value={input}
                    onChange={(e) => setInput(e.target.value)}
                    onKeyDown={(e) => e.key === 'Enter' && sendMessage()}
                  />
                  <button className="cta-lime small" onClick={() => sendMessage()}>Send</button>
                </div>
              </div>
            )}

            {activeTab === 'schemes' && (
              <div className="panel-inner">
                <h3>🏛️ Verified Government Schemes</h3>
                <div className="mini-grid">
                  {schemes.map((s, idx) => (
                    <div key={s.id || idx} className="mini-card">
                      <span className="badge info">{s.level || 'central'}</span>
                      <h4>{s.scheme}</h4>
                      <p>{s.content?.slice(0, 180)}...</p>
                      <small className="source-tag">
                        Source: <a href={s.source_url} target="_blank" rel="noreferrer">{s.source_url}</a> • Verified: {s.last_verified}
                      </small>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {activeTab === 'disease' && (
              <div className="panel-inner">
                <h3>🌿 Leaf Disease Detection (ML)</h3>
                <div className="upload-box">
                  <input
                    type="file"
                    accept="image/*"
                    onChange={handleLeafSelect}
                  />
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
                </div>

                {diseaseResult && (
                  <div className="mini-card">
                    <div className="panel-top">
                      <h4>{diseaseResult.disease}</h4>
                      <span className="badge info">
                        {Math.round((diseaseResult.confidence || 0) * 100)}% confidence
                      </span>
                    </div>
                    <p><strong>Crop:</strong> {diseaseResult.crop} • <strong>Severity:</strong> {diseaseResult.severity}</p>
                    <p><strong>Treatment:</strong> {diseaseResult.treatment}</p>
                    <p><strong>Prevention:</strong> {diseaseResult.prevention}</p>
                    <small className="source-tag">{diseaseResult.disclaimer}</small>
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      </section>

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
                    placeholder="State (e.g. Odisha)"
                    value={authForm.state}
                    onChange={(e) => setAuthForm({ ...authForm, state: e.target.value })}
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
    </div>
  );
}
