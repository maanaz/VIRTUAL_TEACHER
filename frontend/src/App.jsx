import React, { useEffect, useRef, useState } from 'react';
import Daily from '@daily-co/daily-js';
const API = import.meta.env.VITE_API_URL || 'http://localhost:8000';

export default function App() {
  const [topic, setTopic] = useState('Introduction to Artificial Intelligence');
  const [level, setLevel] = useState('Beginner');
  const [session, setSession] = useState(null);
  const [phase, setPhase] = useState('IDLE');
  const [startupStatus, setStartupStatus] = useState('');
  const [transcript, setTranscript] = useState([]);
  const [question, setQuestion] = useState('');
  const [busy, setBusy] = useState(false);
  const [questionSending, setQuestionSending] = useState(false);
  const [micStatus, setMicStatus] = useState('idle');
  const [error, setError] = useState('');
  const [avatarConnected, setAvatarConnected] = useState(false);
  const [hasRemoteVideo, setHasRemoteVideo] = useState(false);
  const [speakingText, setSpeakingText] = useState('');
  const [isSpeaking, setIsSpeaking] = useState(false);
  const voiceInterruptPromiseRef = useRef(Promise.resolve());
  const voiceInterruptedRef = useRef(false);
  const scrollRef = useRef(null);
  const avatarConnectedRef = useRef(false);
  const turnIdRef = useRef(0);
  const dailyCallRef = useRef(null);
  const remoteVideoRef = useRef(null);
  const remoteAudioRef = useRef(null);
  const sessionRef = useRef(null);

  useEffect(() => { sessionRef.current = session; }, [session]);

  useEffect(() => {
    fetch(`${API}/health`).then(r => r.ok ? r.json() : null).then(h => {
      if (!h) return;
      if (h.tavus_configured && !h.tavus_full_ready) {
        const reason = h.tavus_pal_error || `Configured Tavus PAL is '${h.tavus_pal_pipeline_mode}' mode, not Full mode.`;
        setError(`${reason} Set TAVUS_PAL_ID to the original Full PAL pb465878d68c and restart the backend.`);
      }
    }).catch(() => {});
  }, []);

  useEffect(() => {
    const handleUnload = () => {
      const id = sessionRef.current?.session_id;
      if (id && avatarConnectedRef.current) {
        const blob = new Blob([JSON.stringify({ session_id: id })], { type: 'application/json' });
        navigator.sendBeacon(`${API}/tavus/end`, blob);
      }
      if (dailyCallRef.current) {
        try { dailyCallRef.current.destroy(); } catch {}
        dailyCallRef.current = null;
      }
    };
    window.addEventListener('beforeunload', handleUnload);
    return () => {
      window.removeEventListener('beforeunload', handleUnload);
      handleUnload();
    };
  }, []);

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

  const add = (role, text) => {
    if (!text || !String(text).trim()) return;
    setTranscript(old => [...old, { role, text: String(text).trim(), id: Date.now() + Math.random() }]);
  };

  function sendInteraction(eventType, text = '') {
    const callObj = dailyCallRef.current;
    const conversationId = sessionRef.current?.session_id;
    if (!callObj || !conversationId) throw new Error('The live teacher call is not connected yet.');
    const properties = text ? { text } : {};
    callObj.sendAppMessage({
      message_type: 'conversation',
      event_type: eventType,
      conversation_id: conversationId,
      ...(Object.keys(properties).length ? { properties } : {}),
    }, '*');
  }

  async function sendStudentMessage(text) {
    if (!text.trim() || questionSending) return;
    setQuestionSending(true);
    setError('');
    add('student', text);
    try {
      // One shared Tavus conversation: interrupt the current turn, then submit typed text.
      sendInteraction('conversation.interrupt');
      sendInteraction('conversation.respond', text);
    } catch (e) {
      setError(e.message);
    } finally {
      setQuestionSending(false);
    }
  }

  async function disconnectDailyRoom() {
    if (dailyCallRef.current) {
      try { await dailyCallRef.current.leave(); } catch {}
      try { await dailyCallRef.current.destroy(); } catch {}
      dailyCallRef.current = null;
    }
    if (remoteVideoRef.current) remoteVideoRef.current.srcObject = null;
    if (remoteAudioRef.current) remoteAudioRef.current.srcObject = null;
    setHasRemoteVideo(false);
    avatarConnectedRef.current = false;
    setAvatarConnected(false);
  }

  async function connectDailyRoom(conversationUrl) {
    await disconnectDailyRoom();
    const callObj = Daily.createCallObject({ subscribeToTracksAutomatically: true });
    dailyCallRef.current = callObj;
    callObj.on('track-started', event => {
      if (event.participant?.local) return;
      if (event.track?.kind === 'video' && remoteVideoRef.current) {
        remoteVideoRef.current.srcObject = new MediaStream([event.track]);
        setHasRemoteVideo(true);
      } else if (event.track?.kind === 'audio' && remoteAudioRef.current) {
        remoteAudioRef.current.srcObject = new MediaStream([event.track]);
      }
    });
    callObj.on('track-stopped', event => {
      if (!event.participant?.local && event.track?.kind === 'video') {
        if (remoteVideoRef.current) remoteVideoRef.current.srcObject = null;
        setHasRemoteVideo(false);
      }
    });
    callObj.on('app-message', event => {
      const msg = event?.data;
      if (!msg || typeof msg !== 'object') return;
      const props = msg.properties || {};
      const role = props.role || props.speaker || msg.role;
      const text = props.text || props.transcript || props.utterance || msg.text;
      if (msg.event_type === 'conversation.utterance') {
        if (text && (role === 'user' || role === 'student')) add('student', text);
        else if (text && (role === 'assistant' || role === 'pal' || role === 'replica' || role === 'teacher')) add('teacher', text);
      }
      if (msg.event_type === 'conversation.started_speaking') setIsSpeaking(true);
      if (msg.event_type === 'conversation.stopped_speaking') setIsSpeaking(false);
    });
    await callObj.join({ url: conversationUrl, startVideoOff: false, startAudioOff: false });
    avatarConnectedRef.current = true;
    setAvatarConnected(true);
  }

  async function startClass() {
    setBusy(true); setStartupStatus('Creating your live classroom…'); setError(''); setTranscript([]);
    await disconnectDailyRoom();
    try {
      const data = await call('/session', { topic, student_level: level });
      sessionRef.current = data.session;
      setSession(data.session);
      add('teacher', data.message);
      if (!data.tavus?.conversation_url || !data.tavus?.conversation_id) throw new Error('Tavus did not return a live conversation URL.');
      setStartupStatus('Connecting Shalin…');
      await connectDailyRoom(data.tavus.conversation_url);
      setStartupStatus('Shalin is ready');
      // The first lesson turn is generated by the same Full-Pipeline PAL/Gemini brain.
      sendInteraction('conversation.respond', `Start teaching me ${topic}. I am a ${level} student. Begin with a brief introduction and teach in small sections. Pause naturally for my questions.`);
      setPhase('TEACHING');
    } catch (e) { setError(e.message); await disconnectDailyRoom(); }
    finally { setBusy(false); setTimeout(() => setStartupStatus(''), 2000); }
  }

  async function next() {
    if (!session || !avatarConnectedRef.current) return;
    try { sendInteraction('conversation.respond', 'Please continue the lesson from exactly where we stopped. Do not repeat what you already explained.'); setPhase('TEACHING'); }
    catch (e) { setError(e.message); }
  }

  async function interruptAndAsk(text) { await sendStudentMessage(text); }

  async function resumeLesson() {
    if (!session) return;
    try { sendInteraction('conversation.respond', 'I understand. Please resume the lesson exactly where you paused, without repeating earlier material.'); setPhase('TEACHING'); }
    catch (e) { setError(e.message); }
  }

  async function startMic() {
    const callObj = dailyCallRef.current;
    if (!callObj) { setError('Start the live class before using the microphone.'); return; }
    try {
      const enabled = await callObj.localAudio();
      await callObj.setLocalAudio(!enabled);
      setMicStatus(!enabled ? 'listening' : 'idle');
    } catch (e) { setError(`Could not toggle microphone: ${e.message}`); }
  }

  async function endClass() {
    ++turnIdRef.current;
    const id = session?.session_id;
    setMicStatus('idle');
    if (id && avatarConnectedRef.current) {
      try { await call('/tavus/end', { session_id: id }); } catch (e) { setError(e.message); }
    }
    await disconnectDailyRoom();
    setStartupStatus('');
    setPhase('DONE');
    setSession(null);
  }

  const liveActivity = questionSending
    ? 'Teacher is processing your question…'
    : isSpeaking && phase === 'DOUBT'
      ? 'Teacher is answering your question'
      : isSpeaking
        ? 'Teacher is speaking'
        : question.trim()
          ? 'Student is typing…'
          : phase === 'DOUBT'
            ? 'Teacher is ready to resume'
            : session
              ? 'Classroom active'
              : 'Ready to start';

  return <div className="app-shell">
    <header className="topbar"><div className="brand"><div className="brand-mark">✦</div><div><strong>CLASSROOM AI</strong><span>PERSONAL LEARNING, REIMAGINED</span></div></div><div className="top-right"><span className="live-dot"></span> AI TEACHER ONLINE</div></header>
    <main className="layout">
      <section className="classroom-column">
        <div className="page-heading"><div><p className="eyebrow">YOUR PERSONAL CLASSROOM</p><h1>Learn with your AI teacher.</h1><p className="subheading">Ask questions anytime. Your teacher remembers where you left off.</p></div><div className={`status-pill ${phase.toLowerCase()}`}><span></span>{phase.replace('_', ' ')}</div></div>
        <div className="teacher-stage">
          <video
            ref={remoteVideoRef}
            className="tavus-frame"
            autoPlay
            playsInline
            style={{ display: hasRemoteVideo ? 'block' : 'none' }}
          />
          <audio ref={remoteAudioRef} autoPlay style={{ display: 'none' }} />
          {!hasRemoteVideo && <div className="teacher-placeholder"><div className="portrait"><div className="portrait-glow"></div><div className="avatar-head"><div className="hair"></div><div className="face"><div className="eyes"><i></i><i></i></div><div className="nose"></div><div className="mouth"></div></div><div className="neck"></div><div className="body"><div className="collar"></div></div></div></div><div className="stage-caption"><span className="sound-bars"><i></i><i></i><i></i><i></i></span>{startupStatus || (speakingText ? 'TEACHER IS SPEAKING' : 'YOUR TEACHER IS READY')}</div><div className="stage-note">Single Gemini brain · {avatarConnected ? 'Tavus Full Pipeline' : 'connecting'}</div></div>}
          <div className="stage-label"><span className="live-dot"></span> {avatarConnected ? 'LIVE SHALIN · FULL PIPELINE' : 'AI TEACHER'}</div>
        </div>
        <div className="lesson-card"><div className="lesson-top"><div><p className="eyebrow">TODAY’S LESSON</p><h2>{session?.topic || 'Choose a topic to begin'}</h2></div><div className="level-tag">{level}</div></div><div className="progress-track"><div style={{ width: session ? `${Math.min(100, (session.segment_index / session.segment_count) * 100)}%` : '0%' }}></div></div><div className="progress-meta"><span>{session ? `SECTION ${Math.min(session.segment_index, session.segment_count)} OF ${session.segment_count}` : 'NO ACTIVE LESSON'}</span><span>{session ? `${Math.round(session.segment_index / session.segment_count * 100)}%` : '0%'}</span></div></div>
      </section>
      <aside className="side-column">
        <div className="setup-card"><p className="eyebrow">CLASS SETUP</p><label>What would you like to learn?</label><input value={topic} onChange={e => setTopic(e.target.value)} placeholder="e.g. Machine Learning" disabled={!!session} /><label>Learning level</label><select value={level} onChange={e => setLevel(e.target.value)} disabled={!!session}><option>Beginner</option><option>Intermediate</option><option>Advanced</option></select><button className="primary-btn" onClick={startClass} disabled={busy || !!session}>{startupStatus || (busy ? 'Preparing class…' : '▶  Start class')}</button></div>
        <div className="conversation-card"><div className="conversation-head"><div><p className="eyebrow">CLASS CONVERSATION</p><h3>Ask your teacher</h3></div><span className="model-tag">Gemini · Tavus Full</span></div><div className="live-activity">{liveActivity}</div><div className="transcript" ref={scrollRef}>{transcript.length === 0 ? <div className="empty-state"><div className="empty-icon">✧</div><p>Your lesson conversation will appear here.</p><span>Start a class to begin learning.</span></div> : transcript.map(item => <div className={`message ${item.role}`} key={item.id}><span>{item.role === 'teacher' ? 'TEACHER' : 'YOU'}</span><p>{item.text}</p></div>)}</div><div className="question-box"><textarea value={question} onChange={e => setQuestion(e.target.value)} placeholder={'Ask a question or clarify a concept…'} disabled={!session} onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); if (!questionSending && question.trim()) { const q = question; setQuestion(''); interruptAndAsk(q); } } }} /><div className="question-actions"><span className="mic-status" aria-live="polite">{micStatus === 'listening' ? '● Microphone on' : 'Voice question (live call mic)'}</span><button className={`mic-btn ${micStatus === 'listening' ? 'mic-active' : ''}`} onClick={startMic} disabled={!session || questionSending} title={micStatus === 'listening' ? 'Stop listening' : 'Speak your question'}>{micStatus === 'listening' ? '■' : '🎙'}</button><button className="send-btn" onClick={() => { const q = question; setQuestion(''); interruptAndAsk(q); }} disabled={!session || questionSending || !question.trim()}>{questionSending ? 'Sending…' : 'Ask teacher ↗'}</button></div></div></div>
        <div className="control-row">{phase === 'DOUBT' ? <button className="resume-btn" onClick={resumeLesson} disabled={busy || isSpeaking}>↻ Resume lesson</button> : <button className="secondary-btn" onClick={() => next()} disabled={!session || busy || isSpeaking || phase === 'DONE'}>Continue lesson →</button>}<button className="end-btn" onClick={endClass} disabled={!session}>End class</button></div>
        {error && <div className="error-box">⚠ {error}</div>}
        <div className="privacy-note">🔒 API keys stay on the server. Gemini controls lesson content; Tavus Full Pipeline and Gemini share one conversation.</div>
      </aside>
    </main>
    <footer>CLASSROOM AI <span>BUILT FOR CURIOUS MINDS</span></footer>
  </div>;
}
