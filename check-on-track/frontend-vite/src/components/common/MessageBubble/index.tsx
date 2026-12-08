// src/components/common/MessageBubble.tsx
import React from 'react';
import "./styles.css";

interface MessageBubbleProps {
  message: {
    content: string;
    sender: 'user' | 'support';
  };
  isOwn: boolean;
}

export default function MessageBubble({ message, isOwn }: MessageBubbleProps) {
  return (
    <div className={`bubble ${isOwn ? 'own-bubble' : 'other-bubble'}`}>
      <div className="message-meta">
        <span className="sender">{message.sender}</span>
      </div>
      <div className="message-content">{message.content}</div>
    </div>
  );
}