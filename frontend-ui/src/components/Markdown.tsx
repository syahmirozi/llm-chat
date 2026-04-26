'use client';

import { useMemo } from 'react';
import { marked } from 'marked';

interface MarkdownProps {
  content: string;
  streaming?: boolean;
}

export function Markdown({ content, streaming }: MarkdownProps) {
  const html = useMemo(() => {
    if (!content) return '';
    return marked.parse(content, { breaks: true, gfm: true });
  }, [content]);

  return (
    <div className="msg-content">
      <span dangerouslySetInnerHTML={{ __html: html }} />
      {streaming && <span className="cursor" />}
    </div>
  );
}