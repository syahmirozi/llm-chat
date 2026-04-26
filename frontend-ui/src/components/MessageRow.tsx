'use client';

import { Markdown } from './Markdown';

interface Message {
  role: 'user' | 'assistant';
  content: string;
  id?: number;
}

interface MessageRowProps {
  msg: Message;
  streaming?: boolean;
}

export function MessageRow({ msg, streaming }: MessageRowProps) {
  const isUser = msg.role === 'user';
  return (
    <div className="msg-row">
      <div className="msg-header">
        <div className={`msg-avatar ${msg.role}`}>
          {isUser ? 'U' : '✦'}
        </div>
        <span className="msg-role">{isUser ? 'you' : 'assistant'}</span>
      </div>
      {isUser ? (
        <div className="msg-content" style={{ whiteSpace: 'pre-wrap' }}>
          {msg.content}
        </div>
      ) : (
        <Markdown content={msg.content} streaming={streaming} />
      )}
    </div>
  );
}