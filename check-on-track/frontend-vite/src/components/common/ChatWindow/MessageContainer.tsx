import React, { useEffect, useRef } from 'react';
import { ChatMessage } from '../../../api/auth';

interface FloatingChatWindowProps {
  companyContext: string;
  styleConfig?: {
    primaryColor?: string;
    secondaryColor?: string;
    windowBackground?: string;
    userBubble?: string;
    assistantBubble?: string;
    userTextColor?: string;
    assistantTextColor?: string;
    fontFamily?: string;
    nameColor?: string;
    avatar?: {
      user?: string;
      assistant?: string;
    };
  };
  userName?: string; // Customizable user name
  assistantName?: string; // Customizable assistant name
}

interface MessageContainerProps {
  messages: ChatMessage[];
  styleConfig?: FloatingChatWindowProps['styleConfig'];
  companyContext: string;
  userName?: string;
  assistantName?: string;
    companyName: string; // Customizable company name
}

const MessageContainer: React.FC<MessageContainerProps> = ({
  messages,
    
  styleConfig,
  companyName,
  companyContext,
  userName,
  assistantName,
}) => {
  const messagesEndRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages]);

  return (
    <div
      className="message-container chat-messages"
      style={{
        backgroundColor: styleConfig?.windowBackground || '#ffffff',
        fontFamily: styleConfig?.fontFamily || 'Arial, sans-serif',
      }}
    >
      <div
        className="company-context"
        style={{
          color: styleConfig?.nameColor || styleConfig?.secondaryColor || '#555555',
        }}
      >
        {companyName}
      </div>
      {messages.map((msg) => (
        <div key={msg.id} className={`message ${msg.role}`}>
          <div className="avatar-container">
            <img
              src={msg.role === 'user' ? styleConfig?.avatar?.user : styleConfig?.avatar?.assistant}
              alt="avatar"
              className="avatar-image"
            />
            <span className="name" style={{ color: styleConfig?.nameColor || styleConfig?.secondaryColor }}>
              {msg.role === 'user' ? userName : assistantName}
            </span>
          </div>
          <div
            className="content-bubble"
            style={{
              backgroundColor: msg.role === 'user' ? styleConfig?.userBubble : styleConfig?.assistantBubble,
              color: msg.role === 'user' ? styleConfig?.userTextColor : styleConfig?.assistantTextColor,
            }}
          >
            <div className="content">{msg.content}</div>
            {msg.status === 'failed' && <span className="error-indicator">Failed</span>}
          </div>
        </div>
      ))}
      <div ref={messagesEndRef} />
    </div>
  );
};

export default MessageContainer;

