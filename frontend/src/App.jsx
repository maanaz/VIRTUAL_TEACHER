import React, { useEffect, useRef, useState } from 'react';
const API = import.meta.env.VITE_API_URL || 'http://localhost:8000';

export default function App() {
  const [topic, setTopic] = useState('Introduction to Artificial Intelligence');
  const [level, setLevel] = useState('Beginner');
  const [session, setSession] = useState(null);
  const [phase, setPhase] = useState('IDLE');
  const [transcript, setTranscript] = useState([]);
  const [question, setQuestion] = useState('');
  const [busy, setBusy] = useState(false);
  const [questionSending, setQuestionSending] = useState(false);
  const [error, setError] = useState('');
  const [tavusUrl, setTavusUrl] = useState('');
  const [tavusActive, setTavusActive] = useState(false);
  const [speakingText, setSpeakingText] = useState('');
  const [isSpeaking, setIsSpeaking] = useState(false);
  const [spokenChars, setSpokenChars] = useState(0);
  const [model, setModel] = useState('—');
  const recognitionRef = useRef(null);
  const utteranceRef = useRef(null);
  const scrollRef = useRef(null);
  const speechTimerRef = useRef(null);
  const speechStartedAtRef = useRef(0);
  const speechDurationRef = useRef(0);
  const speechTextRef = useRef('');
  const spokenCharsRef = useRef(0);
  const tavusActiveRef = useRef(false);

  useEffect(() => { scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: 'smooth' }); }, [transcript]);

  const call = async (path, body) => {
    const res = await fetch(`${API}${path}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || 'Something went wrong');
    return data;
  };

  const refreshSession = async (id = session?.session_id) => {
    if (!id) return;
    const res = await fetch(`${API}/session/${id}`);
    if (res.ok) setSession(await res.json());
  };
  const add = (role, text) => setTranscript(old => [...old, { role, text, id: Date.now() + Math.random() }]);
  const updateSpokenChars = value => {
    spokenCharsRef.current = value;
    setSpokenChars(value);
  };

  function stopSpeech() {
    if ('speechSynthesis' in window) window.speechSynthesis.cancel();
    if (speechTimerRef.current) clearInterval(speechTimerRef.current);
    speechTimerRef.current = null;
    setIsSpeaking(false);
  }

  async function interruptAvatar(id) {
    if (!tavusActiveRef.current || !id) return true;
    try {
      const result = await call('/tavus/interrupt', { session_id: id });
      if (result.warning) {
        setError(`Tavus could not stop its current speech: ${result.warning}. Your question will still be sent.`);
      }
      return result.ok !== false;
    } catch (e) {
      // Keep the chat usable even if Tavus cannot stop the current audio.
      setError(`Tavus interruption failed: ${e.message}. Your question will still be sent to the teacher.`);
      return false;
    }
  }

  async function speak(text, finalPhase = 'TEACHING', sessionId = session?.session_id) {
    stopSpeech();
    speechTextRef.current = text;
    setSpeakingText(text);
    updateSpokenChars(0);
    setIsSpeaking(true);

    if (tavusActiveRef.current && sessionId) {
      try {
        // Gemini remains the only teacher brain. Tavus Echo speaks this exact text.
        await call('/tavus/speak', { session_id: sessionId, text });
        speechStartedAtRef.current = Date.now();
        // Echo-mode does not expose iframe speech-boundary events to this page.
        // Estimate progress so interruption resumes near the current sentence.
        speechDurationRef.current = Math.max(1400, (text.trim().length / 13.5) * 1000);
        speechTimerRef.current = setInterval(() => {
          const elapsed = Date.now() - speechStartedAtRef.current;
          const ratio = Math.min(1, elapsed / speechDurationRef.current);
          updateSpokenChars(Math.floor(text.length * ratio));
          if (ratio >= 1) {
            clearInterval(speechTimerRef.current);
            speechTimerRef.current = null;
            setIsSpeaking(false);
            setSpeakingText('');
            setPhase(finalPhase);
          }
        }, 120);
        return;
      } catch (e) {
        // If Tavus becomes unavailable, keep the class usable with browser TTS.
        setError(`${e.message}. Falling back to browser voice.`);
        tavusActiveRef.current = false;
        setTavusActive(false);
      }
    }

    if (!('speechSynthesis' in window)) {
      setIsSpeaking(false);
      setSpeakingText('');
      setPhase(finalPhase);
      return;
    }
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.rate = 0.96;
    utterance.pitch = 1.0;
    utterance.lang = 'en-US';
    utterance.onboundary = event => {
      if (event.name === 'word') updateSpokenChars(event.charIndex + (event.charLength || 0));
    };
    utterance.onend = () => {
      updateSpokenChars(text.length);
      setIsSpeaking(false);
      setSpeakingText('');
      setPhase(finalPhase);
    };
    utterance.onerror = () => {
      setIsSpeaking(false);
      setSpeakingText('');
      setPhase(finalPhase);
    };
    utteranceRef.current = utterance;
    window.speechSynthesis.speak(utterance);
  }

  async function startClass() {
    setBusy(true);
    setError('');
    setTranscript([]);
    setTavusUrl('');
    setTavusActive(false);
    tavusActiveRef.current = false;
    try {
      const data = await call('/session', { topic, student_level: level });
      setSession(data.session);
      setPhase('TEACHING');
      add('teacher', data.message);
      if (data.tavus?.conversation_url && data.tavus?.conversation_id) {
        setTavusUrl(data.tavus.conversation_url);
        setTavusActive(true);
        tavusActiveRef.current = true;
      } else if (data.tavus_error) {
        setError(`Tavus room could not start: ${data.tavus_error}. Using browser voice for this class.`);
      }
      await next(data.session.session_id);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  async function next(id = session?.session_id) {
    if (!id) return;
    setBusy(true);
    setError('');
    try {
      const data = await call('/next', { session_id: id });
      setPhase(data.status);
      setModel(data.model || '—');
      add('teacher', data.text);
      await refreshSession(id);
      await speak(data.text, data.done ? 'DONE' : 'TEACHING', id);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  async function interruptAndAsk(text) {
    if (!session || !text.trim()) return;
    const id = session.session_id;
    setQuestionSending(true);
    setError('');
    try {
      stopSpeech();
      // Best-effort Tavus interruption. A 400/5xx must not block the Gemini answer.
      if (tavusActiveRef.current) await interruptAvatar(id);
      if (phase === 'TEACHING' || phase === 'RESUMING') {
        await call('/interrupt', { session_id: id, spoken_chars: spokenCharsRef.current });
      }
      add('student', text);
      const answer = await call('/ask', { session_id: id, question: text });
      setPhase(answer.status);
      setModel(answer.model || '—');
      add('teacher', answer.answer);
      await refreshSession(id);
      await speak(answer.answer, 'DOUBT', id);
    } catch (e) {
      setError(e.message);
    } finally {
      setQuestionSending(false);
    }
  }

  async function resumeLesson() {
    if (!session) return;
    const id = session.session_id;
    setBusy(true);
    setError('');
    stopSpeech();
    try {
      if (tavusActiveRef.current) await interruptAvatar(id);
      const data = await call('/resume', { session_id: id });
      setPhase(data.status);
      add('teacher', data.text);
      await refreshSession(id);
      await speak(data.text, 'TEACHING', id);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  async function startMic() {
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRecognition) {
      setError('Speech recognition is not supported in this browser. Try Chrome or use text input.');
      return;
    }
    if (phase === 'TEACHING' || phase === 'RESUMING' || isSpeaking) {
      stopSpeech();
      try {
        if (tavusActiveRef.current) await interruptAvatar(session.session_id);
        if (phase === 'TEACHING' || phase === 'RESUMING') {
          await call('/interrupt', { session_id: session.session_id, spoken_chars: spokenCharsRef.current });
        }
        setPhase('LISTENING');
      } catch (e) {
        setError(e.message);
        return;
      }
    }
    const rec = new SpeechRecognition();
    rec.lang = 'en-US';
    rec.interimResults = false;
    rec.maxAlternatives = 1;
    rec.onstart = () => setPhase('LISTENING');
    rec.onresult = event => interruptAndAsk(event.results[0][0].transcript);
    rec.onerror = event => setError(`Microphone error: ${event.error}. You can use the text box instead.`);
    rec.onend = () => { recognitionRef.current = null; };
    recognitionRef.current = rec;
    rec.start();
  }

  async function endClass() {
    const id = session?.session_id;
    stopSpeech();
    recognitionRef.current?.stop();
    if (id && tavusActiveRef.current) {
      try { await call('/tavus/end', { session_id: id }); } catch (e) { setError(e.message); }
    }
    tavusActiveRef.current = false;
    setTavusActive(false);
    setTavusUrl('');
    setPhase('DONE');
    setSession(null);
  }

  return <div className="app-shell">
    <header className="topbar"><div className="brand"><div className="brand-mark">✦</div><div><strong>CLASSROOM AI</strong><span>PERSONAL LEARNING, REIMAGINED</span></div></div><div className="top-right"><span className="live-dot"></span> AI TEACHER ONLINE</div></header>
    <main className="layout">
      <section className="classroom-column">
        <div className="page-heading"><div><p className="eyebrow">YOUR PERSONAL CLASSROOM</p><h1>Learn with your AI teacher.</h1><p className="subheading">Ask questions anytime. Your teacher remembers where you left off.</p></div><div className={`status-pill ${phase.toLowerCase()}`}><span></span>{phase.replace('_', ' ')}</div></div>
        <div className="teacher-stage">
          {tavusUrl ? <iframe className="tavus-frame" src={tavusUrl} allow="camera; microphone; autoplay; fullscreen" title="Tavus computer science teacher" /> : <div className="teacher-placeholder"><div className="portrait"><div className="portrait-glow"></div><div className="avatar-head"><div className="hair"></div><div className="face"><div className="eyes"><i></i><i></i></div><div className="nose"></div><div className="mouth"></div></div><div className="neck"></div><div className="body"><div className="collar"></div></div></div></div><div className="stage-caption"><span className="sound-bars"><i></i><i></i><i></i><i></i></span>{speakingText ? 'TEACHER IS SPEAKING' : 'YOUR TEACHER IS READY'}</div><div className="stage-note">Gemini lesson engine · browser voice fallback</div></div>}
          <div className="stage-label"><span className="live-dot"></span> {tavusUrl ? 'LIVE TAVUS ECHO AVATAR' : 'AI TEACHER'}</div>
        </div>
        <div className="lesson-card"><div className="lesson-top"><div><p className="eyebrow">TODAY’S LESSON</p><h2>{session?.topic || 'Choose a topic to begin'}</h2></div><div className="level-tag">{level}</div></div><div className="progress-track"><div style={{ width: session ? `${Math.min(100, (session.segment_index / session.segment_count) * 100)}%` : '0%' }}></div></div><div className="progress-meta"><span>{session ? `SECTION ${Math.min(session.segment_index, session.segment_count)} OF ${session.segment_count}` : 'NO ACTIVE LESSON'}</span><span>{session ? `${Math.round(session.segment_index / session.segment_count * 100)}%` : '0%'}</span></div></div>
      </section>
      <aside className="side-column">
        <div className="setup-card"><p className="eyebrow">CLASS SETUP</p><label>What would you like to learn?</label><input value={topic} onChange={e => setTopic(e.target.value)} placeholder="e.g. Machine Learning" disabled={!!session} /><label>Learning level</label><select value={level} onChange={e => setLevel(e.target.value)} disabled={!!session}><option>Beginner</option><option>Intermediate</option><option>Advanced</option></select><button className="primary-btn" onClick={startClass} disabled={busy || !!session}>{busy ? 'Preparing class…' : '▶  Start class'}</button></div>
        <div className="conversation-card"><div className="conversation-head"><div><p className="eyebrow">CLASS CONVERSATION</p><h3>Ask your teacher</h3></div><span className="model-tag">{model}</span></div><div className="transcript" ref={scrollRef}>{transcript.length === 0 ? <div className="empty-state"><div className="empty-icon">✧</div><p>Your lesson conversation will appear here.</p><span>Start a class to begin learning.</span></div> : transcript.map(item => <div className={`message ${item.role}`} key={item.id}><span>{item.role === 'teacher' ? 'TEACHER' : 'YOU'}</span><p>{item.text}</p></div>)}</div><div className="question-box"><textarea value={question} onChange={e => setQuestion(e.target.value)} placeholder="Ask a question or clarify a concept…" disabled={!session} onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); if (!busy && !questionSending) { const q = question; setQuestion(''); interruptAndAsk(q); } } }} /><div className="question-actions"><button className="mic-btn" onClick={startMic} disabled={!session || busy || questionSending} title="Speak your question">🎙</button><button className="send-btn" onClick={() => { const q = question; setQuestion(''); interruptAndAsk(q); }} disabled={!session || busy || questionSending || !question.trim()}>{questionSending ? 'Sending…' : 'Ask teacher ↗'}</button></div></div></div>
        <div className="control-row">{phase === 'DOUBT' ? <button className="resume-btn" onClick={resumeLesson} disabled={busy || isSpeaking}>↻ Resume lesson</button> : <button className="secondary-btn" onClick={() => next()} disabled={!session || busy || isSpeaking || phase === 'DONE'}>Continue lesson →</button>}<button className="end-btn" onClick={endClass} disabled={!session}>End class</button></div>
        {error && <div className="error-box">⚠ {error}</div>}
        <div className="privacy-note">🔒 API keys stay on the server. Gemini controls lesson content; Tavus Echo speaks the same responses.</div>
      </aside>
    </main>
    <footer>CLASSROOM AI <span>BUILT FOR CURIOUS MINDS</span></footer>
  </div>;
}
