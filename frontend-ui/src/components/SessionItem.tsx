'use client';

interface Session {
  id: string;
  title?: string;
  updated_at: string;
  message_count: number;
}

interface SessionItemProps {
  session: Session;
  active: boolean;
  onClick: () => void;
  onDelete: (id: string) => void;
}

export function SessionItem({ session, active, onClick, onDelete }: SessionItemProps) {
  const date = new Date(session.updated_at);
  const label = date.toLocaleDateString(undefined, { month: 'short', day: 'numeric' });

  return (
    <div className={`session-item ${active ? 'active' : ''}`} onClick={onClick}>
      <div className="session-item-text">
        <div className="session-title">{session.title || 'Untitled chat'}</div>
        <div className="session-meta">{label} · {session.message_count} msgs</div>
      </div>
      <button
        className="session-delete"
        title="Delete"
        onClick={(e) => {
          e.stopPropagation();
          onDelete(session.id);
        }}
      >
        ✕
      </button>
    </div>
  );
}