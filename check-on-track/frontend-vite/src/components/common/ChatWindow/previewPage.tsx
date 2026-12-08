import React, { useState, useEffect } from 'react';
import useWebSocket from 'react-use-websocket';
import './styles.css';
import { ChatMessage } from '../../../api/auth';
import { v4 as uuidv4 } from 'uuid';
import MessageContainer from './MessageContainer';

export interface PreviewChatProps {
  companyContext: string;
  isPreview?: boolean; // New prop to determine if it's in preview mode

  primaryColor?: string;
  secondaryColor?: string;
  windowBackground?: string;
  userBubble?: string;
  assistantBubble?: string;
  userTextColor?: string; // Customizable user text color
  assistantTextColor?: string; // Customizable assistant text color
  avatar?: {
    user?: string;
    assistant?: string;
  };
  helpButtonBackground?: string; // Independent help button background color
  helpButtonTextColor?: string; // Independent help button text color
  helpButtonFont?: string; // Independent help button font style
  presetButtonBackground?: string; // Customizable preset button background color
  presetButtonTextColor?: string; // Customizable preset button text color
  presetButtonHoverBackground?: string; // Customizable preset button hover background color
  fontFamily?: string; // Global font type
  nameColor?: string; // Customizable name color

  headerTitle?: string; // Customizable header title
  minimizedTitle?: string; // Customizable minimized title
  helpButtonText?: string; // Customizable help button text
  presetQuestions?: string[]; // Full preset questions
  presetQuestionAbbreviations?: string[]; // Abbreviations for preset questions
  inputPlaceholder?: string; // Customizable input placeholder
  sendButtonText?: string; // Customizable send button text
  stopButtonText?: string; // Customizable stop button text
  WaitingText?: string; // Customizable waiting text
  userName?: string; // Customizable user name
  assistantName?: string; // Customizable assistant name
  companyName?: string; // Customizable company name
  initialMessages?: ChatMessage[]; // Initial messages to display
  hidePresetOnSend?: boolean; // New prop to control preset button visibility
}

// Custom hook for scroll restoration
const useScrollRestoration = () => {
  // Save scroll position
  useEffect(() => {
    const handleScroll = () => {
      localStorage.setItem('scrollPosition', window.scrollY.toString());
    };

    window.addEventListener('scroll', handleScroll);

    return () => {
      window.removeEventListener('scroll', handleScroll);
    };
  }, []);

  // Restore scroll position
  useEffect(() => {
    const savedPosition = localStorage.getItem('scrollPosition');
    if (savedPosition) {
      window.scrollTo(0, parseInt(savedPosition, 10));
    }
  }, []);
};

const PreviewChatWindow: React.FC<PreviewChatProps> = ({
  companyContext,
  isPreview = false, // Default to false
  ...props // Spread other props for preview mode
}) => {
  useScrollRestoration(); // Use the custom hook for scroll restoration

  const [isMinimized, setIsMinimized] = useState(true);
  const [messages, setMessages] = useState<ChatMessage[]>(props.initialMessages || []); // Use initialMessages from props
  const [input, setInput] = useState('');
  const [showPresetButtons, setShowPresetButtons] = useState(true);
  const [webSocketUrl, setWebSocketUrl] = useState<string | null>(null);
  const [isSending, setIsSending] = useState(false);
  const [connectionStatus, setConnectionStatus] = useState<'connecting' | 'connected' | 'disconnected'>('disconnected');

  const { sendMessage, lastMessage } = useWebSocket(webSocketUrl, {
    onOpen: () => handleWebSocketOpen(),
    onClose: () => handleWebSocketClose(),
    shouldReconnect: () => false,
    reconnectAttempts: 0,
    share: true,
  });

  const handleWebSocketOpen = () => {
    console.log('WebSocket connection established');
    setConnectionStatus('connected');
    setShowPresetButtons(false);
  };

  const handleWebSocketClose = () => {
    console.log('WebSocket connection closed');
    setConnectionStatus('disconnected');
    setShowPresetButtons(true);
    setWebSocketUrl(null);
  };

  const windowStyle = {
    '--primary-color': props.primaryColor,
    '--secondary-color': props.secondaryColor,
    '--window-background': props.windowBackground,
    '--user-bubble': props.userBubble,
    '--assistant-bubble': props.assistantBubble,
    '--user-text-color': props.userTextColor,
    '--assistant-text-color': props.assistantTextColor,
  } as React.CSSProperties;

  const handleInputChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    setInput(e.target.value);
  };

  const handleConnect = () => {
    if (!companyContext) {
      console.error('Missing companyContext');
      return;
    }
    if (connectionStatus === 'disconnected') {
      setConnectionStatus('connecting');
      setWebSocketUrl(`ws://localhost:8000/ws/${companyContext}/user`);
    }
  };

  const handleSend = async () => {
    if (isSending) {
      console.log('Stopping generation...');
      return;
    }

    const newMessage: ChatMessage = {
      id: Date.now().toString(),
      content: input,
      role: 'user',
      timestamp: Date.now(),
      status: 'sending',
    };

    setInput('');
    setIsSending(true);

    if (props.hidePresetOnSend) {
      setShowPresetButtons(false); // Hide preset buttons after the first message is sent
    }

    setMessages((prev) => [...prev, newMessage]);

    try {
      if (connectionStatus === 'connected') {
        sendMessage(input);
        return;
      } else {
        console.log(`Connection status: ${connectionStatus}`);
      }
    } catch (error) {
      console.error('Request failed:', error);
      setMessages((prev) =>
        prev.map((msg) =>
          msg.id === newMessage.id ? { ...msg, status: 'failed' } : msg
        )
      );
    } finally {
      setIsSending(false);
    }
  };

  const handlePresetQuestion = (question: string) => {
    setInput(question);
  };

  const pairedPresetQuestions = props.presetQuestions?.map((question, index) => ({
    fullText: question,
    abbreviation: props.presetQuestionAbbreviations?.[index] || question, // Fallback to full text if abbreviation is missing
  })) || [];

  return (
    <div
      className={`floating-chat-window ${isMinimized ? 'minimized' : ''}`}
      style={{
        ...windowStyle,
        borderColor: props.primaryColor,
        color: props.secondaryColor,
        fontFamily: props.fontFamily,
      }}
    >
      <div
        className="chat-header"
        style={{
          backgroundColor: props.primaryColor,
          color: props.secondaryColor,
          fontFamily: props.fontFamily,
        }}
        onClick={() => setIsMinimized(!isMinimized)}
      >
        <div className="header-content">
          {isMinimized ? props.minimizedTitle : `${props.headerTitle}`}
          {connectionStatus !== 'disconnected' && (
            <span className={`connection-status ${connectionStatus}`}>
              {connectionStatus === 'connecting' ? 'Connecting...' : 'Connected'}
            </span>
          )}
        </div>
        <div className="header-controls">
          {connectionStatus === 'disconnected' && !isMinimized && (
            <button
              className="help-button"
              style={{
                backgroundColor: props.helpButtonBackground,
                color: props.helpButtonTextColor,
                fontFamily: props.fontFamily,
              }}
              onClick={(e) => {
                e.stopPropagation();
                handleConnect();
              }}
            >
              {props.helpButtonText}
            </button>
          )}
          <button
            className="minimize-button"
            style={{
              color: props.primaryColor,
              fontFamily: props.fontFamily,
            }}
            onClick={(e) => {
              e.stopPropagation();
              setIsMinimized(!isMinimized);
            }}
          >
            {isMinimized ? '🔼' : '🔽'}
          </button>
        </div>
      </div>

      {!isMinimized && (
        <>
          <MessageContainer
            messages={messages}
            styleConfig={props}
            companyContext={companyContext}
            userName={props.userName}
            assistantName={props.assistantName}
            companyName={props.companyName || 'Default Company Name'}
          />
          {showPresetButtons && (
            <div
              className="preset-buttons"
              style={{
                backgroundColor: props.presetButtonBackground,
              }}
            >
              {pairedPresetQuestions.map((question, index) => (
                <button
                  key={index}
                  onClick={() => handlePresetQuestion(question.fullText)}
                  className="preset-button"
                  style={{
                    borderColor: props.presetButtonTextColor || '#000000',
                    backgroundColor: props.presetButtonBackground || '#ffffff',
                    color: props.presetButtonTextColor || '#000000',
                  }}
                  onMouseOver={(e) => {
                    (e.target as HTMLButtonElement).style.backgroundColor =
                      props.presetButtonHoverBackground || '#e0efff';
                  }}
                  onMouseOut={(e) => {
                    (e.target as HTMLButtonElement).style.backgroundColor =
                      props.presetButtonBackground || '#ffffff';
                  }}
                >
                  {question.abbreviation}
                </button>
              ))}
            </div>
          )}
          <div className="chat-footer">
            <input
              type="text"
              value={input}
              onChange={handleInputChange}
              onKeyPress={(e) => e.key === 'Enter' && handleSend()}
              placeholder={props.inputPlaceholder}
            />
            <button onClick={handleSend} disabled={!input.trim() || isSending}>
              {isSending ? props.stopButtonText : props.sendButtonText}
            </button>
          </div>
        </>
      )}
    </div>
  );
};

export default PreviewChatWindow;