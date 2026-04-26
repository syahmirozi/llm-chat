'use client';

import { useState, useEffect, useRef, useCallback } from 'react';
import { SessionItem } from '../components/SessionItem';
import { MessageRow } from '../components/MessageRow';
import { Settings, Provider } from '../components/Settings';

const API = 'http://localhost:8000';

interface Session {
  id: string;
  title?: string;
  updated_at: string;
  message_count: number;
}

interface Message {
  role: 'user' | 'assistant';
  content: string;
  id?: number;
}

const SUGGESTIONS = [
  'Explain how async/await works in Python',
  'Write a haiku about software engineering',
  'What is the CAP theorem?',
  'Help me debug a React useEffect issue',
];

export default function Home() {
  const [sessions, setSessions] = useState<Session[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState('');
  const [streaming, setStreaming] = useState(false);
  const [topTitle, setTopTitle] = useState('New conversation');

  // Settings state
  const [currentProvider, setCurrentProvider] = useState<Provider>('openrouter');
  const [apiKeys, setApiKeys] = useState<Record<Provider, string>>({
    openai: '',
    openrouter: '',
    anthropic: '',
  });
  const [showSettings, setShowSettings] = useState(false);

  const messagesEndRef = useRef<HTMLDivElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const abortRef = useRef<AbortController | null>(null);

  // ── Scroll to bottom ─────────────────────────────
  const scrollBottom = useCallback(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, []);

  useEffect(scrollBottom, [messages, scrollBottom]);

  // ── Load settings from localStorage ─────────────────
  useEffect(() => {
    const savedProvider = localStorage.getItem('chat-provider') as Provider;
    const savedApiKeys = localStorage.getItem('chat-api-keys');

    if (savedProvider && ['openai', 'openrouter', 'anthropic'].includes(savedProvider)) {
      setCurrentProvider(savedProvider);
    }

    if (savedApiKeys) {
      try {
        const parsed = JSON.parse(savedApiKeys);
        setApiKeys(prev => ({ ...prev, ...parsed }));
      } catch (e) {
        console.error('Failed to parse saved API keys:', e);
      }
    }
  }, []);

  // ── Save settings to localStorage ──────────────────
  const saveSettings = useCallback((provider: Provider, keys: Record<Provider, string>) => {
    localStorage.setItem('chat-provider', provider);
    localStorage.setItem('chat-api-keys', JSON.stringify(keys));
  }, []);

  // ── Load session list ─────────────────────────────
  const loadSessions = useCallback(async () => {
    try {
      const res = await fetch(`${API}/sessions`);
      setSessions(await res.json());
    } catch {
      // offline — ignore
    }
  }, []);

  useEffect(() => {
    loadSessions();
  }, [loadSessions]);

  // ── Load a session's messages ─────────────────────
  const openSession = useCallback(async (id: string) => {
    if (streaming) return;
    try {
      const res = await fetch(`${API}/sessions/${id}`);
      const data = await res.json();
      setActiveId(id);
      setMessages(data.messages);
      setTopTitle(data.title || 'Untitled chat');
    } catch (e) {
      console.error(e);
    }
  }, [streaming]);

  // ── New chat ──────────────────────────────────────
  const newChat = () => {
    if (streaming) return;
    setActiveId(null);
    setMessages([]);
    setTopTitle('New conversation');
  };

  // ── Delete session ─────────────────────────────────
  const deleteSession = async (id: string) => {
    await fetch(`${API}/sessions/${id}`, { method: 'DELETE' });
    if (id === activeId) newChat();
    loadSessions();
  };

  // ── Stop streaming ────────────────────────────────
  const stopStreaming = () => {
    abortRef.current?.abort();
    setStreaming(false);
  };

  // ── Send message ──────────────────────────────────
  const sendMessage = async () => {
    const text = input.trim();
    if (!text || streaming) return;

    // Check if API key is available
    const apiKey = apiKeys[currentProvider];
    if (!apiKey) {
      alert(`Please set your ${currentProvider} API key in settings.`);
      setShowSettings(true);
      return;
    }

    // Optimistic user message
    const userMsg: Message = { role: 'user', content: text, id: Date.now() };
    setMessages((prev) => [...prev, userMsg]);
    setInput('');
    textareaRef.current!.style.height = 'auto';

    // Placeholder for assistant reply
    const assistantId = Date.now() + 1;
    setMessages((prev) => [...prev, { role: 'assistant', content: '', id: assistantId }]);
    setStreaming(true);

    const controller = new AbortController();
    abortRef.current = controller;

    try {
      const res = await fetch(`${API}/chat`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-API-Key': apiKey,
          'X-Provider': currentProvider,
        },
        body: JSON.stringify({
          session_id: activeId,
          message: text,
          provider: currentProvider,
        }),
        signal: controller.signal,
      });

      const reader = res.body!.getReader();
      const decoder = new TextDecoder();
      let buffer = '';

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;

        buffer += decoder.decode(value, { stream: true });

        // Process complete SSE lines
        const lines = buffer.split('\n');
        buffer = lines.pop()!; // keep incomplete last line

        for (const line of lines) {
          if (!line.startsWith('data: ')) continue;
          const evt = JSON.parse(line.slice(6));

          if (evt.type === 'session') {
            setActiveId(evt.session_id);
          } else if (evt.type === 'token') {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantId ? { ...m, content: m.content + evt.content } : m
              )
            );
          } else if (evt.type === 'done') {
            setStreaming(false);
            loadSessions();
            // Refresh title
            const sid = activeId;
            if (sid) {
              fetch(`${API}/sessions/${sid}`)
                .then((r) => r.json())
                .then((d) => setTopTitle(d.title || 'Chat'));
            }
          } else if (evt.type === 'error') {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantId
                  ? { ...m, content: `⚠ Error: ${evt.message}` }
                  : m
              )
            );
            setStreaming(false);
          }
        }
      }
    } catch (err) {
      if ((err as Error).name !== 'AbortError') {
        setMessages((prev) =>
          prev.map((m) =>
            m.id === assistantId
              ? { ...m, content: '⚠ Connection error. Is the server running?' }
              : m
          )
        );
      }
      setStreaming(false);
    }
  };

  // ── Keyboard: Enter to send (Shift+Enter = newline) ──────────────────────
  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      sendMessage();
    }
  };

  // ── Auto-resize textarea ─────────────────────────────────────────────────
  const handleInput = (e: React.ChangeEvent<HTMLTextAreaElement>) => {
    setInput(e.target.value);
    e.target.style.height = 'auto';
    e.target.style.height = Math.min(e.target.scrollHeight, 180) + 'px';
  };

  // ── Settings handlers ───────────────────────────────────────────────────
  const handleProviderChange = (provider: Provider) => {
    setCurrentProvider(provider);
    saveSettings(provider, apiKeys);
  };

  const handleApiKeyChange = (provider: Provider, key: string) => {
    const newKeys = { ...apiKeys, [provider]: key };
    setApiKeys(newKeys);
    saveSettings(currentProvider, newKeys);
  };

  const getProviderDisplayName = () => {
    const names = { openai: 'OpenAI', openrouter: 'OpenRouter', anthropic: 'Anthropic' };
    return names[currentProvider];
  };

  return (
    <div className="app">
      {/* Sidebar */}
      <aside className="sidebar">
        <div className="sidebar-header">
          <div className="logo">
            <span className="logo-dot" />
            Synapse
          </div>
          <button className="new-chat-btn" onClick={newChat}>
            <span>＋</span> New chat
          </button>
        </div>

        {sessions.length > 0 && (
          <div className="sessions-label">Recent</div>
        )}

        <div className="sessions-list">
          {sessions.map((s) => (
            <SessionItem
              key={s.id}
              session={s}
              active={s.id === activeId}
              onClick={() => openSession(s.id)}
              onDelete={deleteSession}
            />
          ))}
        </div>
      </aside>

      {/* Main */}
      <main className="main">
        {/* Topbar */}
        <div className="topbar">
          <div className="topbar-title">{topTitle}</div>
          <div className="topbar-actions">
            <div className="model-badge">{getProviderDisplayName()}</div>
            <button
              className="settings-btn"
              onClick={() => setShowSettings(true)}
              title="Settings"
            >
              ⚙
            </button>
          </div>
        </div>

        {/* Messages */}
        <div className="messages-area">
          {messages.length === 0 ? (
            <div className="empty-state">
              <div className="empty-icon">✦</div>
              <div className="empty-title">What's on your mind?</div>
              <div className="empty-sub">
                Start a conversation. Your history is saved automatically.
              </div>
              <div className="suggestion-chips">
                {SUGGESTIONS.map((s) => (
                  <div
                    key={s}
                    className="chip"
                    onClick={() => {
                      setInput(s);
                      textareaRef.current?.focus();
                    }}
                  >
                    {s}
                  </div>
                ))}
              </div>
            </div>
          ) : (
            messages.map((msg, i) => (
              <MessageRow
                key={msg.id ?? i}
                msg={msg}
                streaming={streaming && i === messages.length - 1 && msg.role === 'assistant'}
              />
            ))
          )}
          <div ref={messagesEndRef} />
        </div>

        {/* Input */}
        <div className="input-area">
          <div className="input-wrapper">
            <textarea
              ref={textareaRef}
              className="input-box"
              placeholder="Message Synapse…"
              rows={1}
              value={input}
              onChange={handleInput}
              onKeyDown={handleKeyDown}
              disabled={streaming}
            />
            {streaming ? (
              <button className="send-btn stop-btn" onClick={stopStreaming} title="Stop">
                ■
              </button>
            ) : (
              <button
                className="send-btn"
                onClick={sendMessage}
                disabled={!input.trim()}
                title="Send (Enter)"
              >
                ▲
              </button>
            )}
          </div>
          <div className="input-hint">
            Enter to send · Shift+Enter for newline · Markdown supported
          </div>
        </div>
      </main>

      {/* Settings Modal */}
      <Settings
        isOpen={showSettings}
        onClose={() => setShowSettings(false)}
        currentProvider={currentProvider}
        onProviderChange={handleProviderChange}
        apiKeys={apiKeys}
        onApiKeyChange={handleApiKeyChange}
      />
    </div>
  );
}
