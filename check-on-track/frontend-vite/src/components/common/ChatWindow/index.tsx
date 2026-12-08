import React, { useState, useRef, useEffect, useCallback, useLayoutEffect } from 'react';
import useWebSocket from 'react-use-websocket';
import './styles.css';
import { authAPI, ChatMessage, ChatRequest, ChatResponse } from '../../../api/auth';
import { chatSettingsAPI } from '../../../api/chatSettings'; // Import API for fetching settings
import { v4 as uuidv4 } from 'uuid';
import { Container } from '@mui/material';
import MessageContainer from './MessageContainer';

export interface FloatingChatWindowProps {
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

const defaultStyleConfig = {
  primaryColor: '#1890ff',
  secondaryColor: '#ffffff',
  windowBackground: '#f5f5f5',
  userBubble: '#1890ff',
  assistantBubble: '#ffffff',
  userTextColor: '#ffffff', // Default user text color
  assistantTextColor: '#333333', // Default assistant text color
  avatar: {
    user: 'https://live.staticflickr.com/1541/25418897920_1c044646a1_b.jpg',
    assistant: 'https://i.pinimg.com/736x/92/7d/4b/927d4b85e3c66364c0c6f248cc6cbce7--free-pictures-reference-images.jpg',
  },
  helpButtonBackground: '#007bff', // Default help button background color
  helpButtonTextColor: '#ffffff', // Default help button text color
  helpButtonFont: 'Arial, sans-serif', // Default help button font
  presetButtonBackground: '#f0f7ff', // Default preset button background color
  presetButtonTextColor: '#007bff', // Default preset button text color
  presetButtonHoverBackground: '#e0efff', // Default hover background color
  fontFamily: 'Arial, sans-serif', // Default global font type
  nameColor: '#555555', // Default name color
  userName: 'You', // Default user name
  assistantName: 'Assistant', // Default assistant name
  companyName: 'Preview Company', // Default company name
  headerTitle: 'Chat Assistant', // Corrected syntax
  minimizedTitle: 'Chat', // Corrected syntax
  helpButtonText: 'Request Help', // Corrected syntax
  presetQuestions: ['How to book a ticket?', 'How to change my ticket?', 'How to refund my ticket?'], // Corrected syntax
  presetQuestionAbbreviations: ['Book', 'Change', 'Refund'], // Default abbreviations
  inputPlaceholder: 'Type a message...', // Corrected syntax
  sendButtonText: 'Send', // Corrected syntax
  stopButtonText: 'Stop', // Corrected syntax
  WaitingText: 'Waiting...', // Corrected syntax
  initialMessages: [
    {
      id: '1',
      role: 'assistant' as const, // Explicitly cast to 'assistant'
      content: 'Welcome to our support chat! How can I assist you today?',
      timestamp: Date.now(),
      status: 'delivered' as const, // Explicitly cast to 'delivered'
    },
  ], // Default to a predefined conversation
  hidePresetOnSend: false, // Default to false (preset buttons remain visible after sending)
};

// Custom hook for scroll restoration
const useScrollRestoration = () => {
  // Save scroll position
  useEffect(() => {
    const handleScroll = () => {
      localStorage.setItem('scrollPosition', window.scrollY.toString());
      console.log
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

const FloatingChatWindow: React.FC<FloatingChatWindowProps> = ({
  companyContext,
  isPreview = false, // Default to false
  ...props // Spread other props for preview mode
}) => {
  useScrollRestoration(); // Use the custom hook for scroll restoration

  const [mergedConfig, setMergedConfig] = useState<FloatingChatWindowProps | null>(null); // Start with null to indicate loading
  const [isMinimized, setIsMinimized] = useState(true);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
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
    '--primary-color': mergedConfig?.primaryColor,
    '--secondary-color': mergedConfig?.secondaryColor,
    '--window-background': mergedConfig?.windowBackground,
    '--user-bubble': mergedConfig?.userBubble,
    '--assistant-bubble': mergedConfig?.assistantBubble,
    '--user-text-color': mergedConfig?.userTextColor,
    '--assistant-text-color': mergedConfig?.assistantTextColor,
  } as React.CSSProperties; // Use type assertion to fix the error

  useEffect(() => {
    if (isPreview) {
      console.log('Preview mode enabled. Using props data.');
      console.log('props:', props);
      setMergedConfig({
        ...defaultStyleConfig, // Default values
        ...props, // Override with props
        companyContext, // Ensure companyContext is included
        avatar: {
          ...defaultStyleConfig.avatar, // Default avatar values
          ...(props.avatar || {}), // Override avatar with props
        },
        initialMessages: props.initialMessages?.map((message) => ({
          ...message,
          role: message.role as 'user' | 'assistant', // Explicitly cast role
          status: message.status as 'delivered' | 'sending' | 'failed' | 'receiving', // Explicitly cast status
        })) || defaultStyleConfig.initialMessages, // Fallback to default messages
      });
      console.log('Merged config in preview mode:', mergedConfig);
      return; // Skip backend fetch
    }

    const fetchSettings = async () => {
      try {
        const settings = await chatSettingsAPI.getChatSettings(companyContext);
        console.log("settings:", settings);

        const updatedConfig = {
          ...defaultStyleConfig,
          ...(settings || {}), // Merge backend settings
          companyContext, // Ensure companyContext is included
          initialMessages: settings?.initialMessages?.map((message) => ({
            ...message,
            role: message.role as 'user' | 'assistant', // Explicitly cast role
            status: message.status as 'delivered' | 'sending' | 'failed' | 'receiving', // Explicitly cast status
          })) || defaultStyleConfig.initialMessages, // Fallback to default messages
        };

        setMergedConfig(updatedConfig); // Use backend data
        console.log("mergedConfig:", updatedConfig);
      } catch (error) {
        console.error('Failed to fetch chat settings:', error);
        setMergedConfig({ ...defaultStyleConfig, companyContext }); // Fallback to defaults with companyContext
      }
    };
    
    fetchSettings();
  }, [companyContext, isPreview]); // Removed `props` from dependencies to prevent infinite re-renders

  useEffect(() => {
    if (mergedConfig?.initialMessages) {
      setMessages(
        mergedConfig.initialMessages.map((message) => ({
          ...message,
          role: message.role as 'assistant' | 'user', // Explicitly cast role to the correct type
          status: message.status as 'delivered' | 'sending' | 'failed' | 'receiving', // Explicitly cast status to the correct type
        }))
      );
    }
  }, [mergedConfig?.initialMessages]);




  const handleInputChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    setInput(e.target.value);
    // Do not trigger scrollToBottom here to avoid jumping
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

  useEffect(() => {
    if (lastMessage?.data) {
      processIncomingMessage(lastMessage.data);
    }
  }, [lastMessage]);

  const processIncomingMessage = (data: string) => {
    try {
      const parsed = JSON.parse(data);
      const messageText = typeof parsed === 'object' && parsed !== null
        ? parsed.content || parsed.text || parsed.message || parsed.data
        : String(parsed);

      if (messageText) {
        addNewMessage({ text: messageText, sender: 'support', status: 'delivered' });
      } else {
        console.warn('Invalid object structure:', parsed);
      }
    } catch (error) {
      console.error('Failed to parse message:', error);
      addNewMessage({ text: data, sender: 'support', status: 'delivered' });
    } finally {
      setIsSending(false);
    }
  };

  const addNewMessage = (message: { text: string; sender: 'user' | 'support'; status?: ChatMessage['status'] }) => {
    const newMessage: ChatMessage = {
      id: Date.now().toString(),
      timestamp: Date.now(),
      status: message.status || 'delivered',
      role: message.sender === 'user' ? 'user' : 'assistant',
      content: message.text,
    };

    setMessages((prev) => {
      const isUserMessage = message.sender === 'user';
      if (isUserMessage) {
        // Scroll to bottom if it's a user message or if auto-scroll is enabled
      }
      return [...prev, newMessage];
    });
  };

  const handleSend = async () => {
    if (isSending) {
      console.log('Stopping generation...');
      await stopGeneration();
      return;
    }

    const tempId = Date.now().toString();
    const newMessage: ChatMessage = {
      id: tempId,
      content: input,
      role: 'user',
      timestamp: Date.now(),
      status: 'sending',
    };

    setInput('');
    setIsSending(true);

    if (mergedConfig?.hidePresetOnSend) {
      setShowPresetButtons(false); // Hide preset buttons after the first message is sent
    }

    const aiMessageId = uuidv4();
    setMessages((prev) => [...prev, newMessage]);

    try {
      if (connectionStatus === 'connected') {
        sendMessage(input);
        return;
      } else {
        console.log(`Connection status: ${connectionStatus}`);
      }

      // Fallback to LLM API when WebSocket is not connected
      const controller = new AbortController();
      const timeoutId = setTimeout(() => controller.abort(), 10000);

      const chatRequest: ChatRequest = {
        prompt: input,
        max_length: 100,
        temperature: 0.5,
        session_id: sessionStorage.getItem('sessionId') || undefined,
      };

      const response = await fetch(`http://localhost:8000/ws/${companyContext}/v1/chat/completions`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-Session-ID': sessionStorage.getItem('sessionId') || '',
        },
        body: JSON.stringify(chatRequest),
        signal: controller.signal,
      });

      setMessages((prev) =>
        [...prev,
        {
          id: aiMessageId,
          timestamp: Date.now(),
          status: 'receiving',
          role: 'assistant',
          content: 'Waiting...',
        },
      ]);

      clearTimeout(timeoutId);

      if (!response.ok) {
        throw new Error(`HTTP error! status: ${response.status}`);
      }

      const reader = response.body?.getReader();
      if (!reader) throw new Error('No response body');

      const decoder = new TextDecoder();
      let buffer = '';
      let isFirstChunk = true; // Flag to indicate if it's the first data chunk

      const processChunk = (chunk: string) => {
        try {
          // Split the chunk into multiple JSON objects if they exist
          console.log('Processing chunk:', chunk);
          const jsonObjects = chunk
            .split('\n')
            .map((line) => line.trim())
            .filter((line) => line); // Remove empty lines

          jsonObjects.forEach((jsonObject) => {
            const parsed = JSON.parse(jsonObject); // Parse each JSON object
            const deltaContent = parsed.choices?.[0]?.delta?.content || ''; // Safely access delta.content
            const finishReason = parsed.choices?.[0]?.finish_reason;

            if (deltaContent) {
              console.log('Delta content:', deltaContent);
              if (isFirstChunk) {
                // Replace the placeholder content with the first chunk of data
                setMessages((prev) =>
                  prev.map((msg) =>
                    msg.id === aiMessageId
                      ? { ...msg, content: deltaContent } // Replace placeholder content
                      : msg
                  )
                );
                isFirstChunk = false; // Mark the first data chunk as processed
              } else {
                // Append the new content to the existing message
                setMessages((prev) =>
                  prev.map((msg) =>
                    msg.id === aiMessageId
                      ? { ...msg, content: msg.content + deltaContent } // Append content
                      : msg
                  )
                );
              }
            }

            if (finishReason === 'stop') {
              setMessages((prev) =>
                prev.map((msg) =>
                  msg.id === aiMessageId ? { ...msg, status: 'delivered' } : msg
                )
              );
            }
          });
        } catch (e) {
          console.error('JSON parsing failed:', e, 'Original data:', chunk);
        }
      };

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer = decoder.decode(value, { stream: true });
        const chunks = buffer.split('\n\n');
        const chunkpop = chunks.pop() || '';

        console.log('buffer:', buffer.length);
        console.log('chunks:', chunks.length);
        console.log('chunkpop:', chunkpop);
        processChunk(chunkpop.trim());
      }
    } catch (error) {
      console.error('Request failed:', error);
      setMessages((prev) =>
        prev.map((msg) =>
          msg.id === tempId || msg.id === aiMessageId
            ? { ...msg, status: 'failed' }
            : msg
        )
      );
      if ((error as Error).name !== 'AbortError') {
        alert('Request failed, please check your network connection');
      }
    } finally {
      setIsSending(false);
      setInput('');
    }
  };

  const stopGeneration = async () => {
    try {
      const sessionId = sessionStorage.getItem('sessionId');
      if (!sessionId) {
        console.log('Session ID not found');
        return;
      }

      const response = await fetch(`http://localhost:8000/ws/${companyContext}/stopGeneration`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ session_id: sessionId }),
      });

      if (!response.ok) {
        throw new Error(`Failed to stop generation: ${response.status}`);
      }

      console.log('Generation stopped successfully');
      setIsSending(false);
    } catch (error) {
      console.error('Failed to stop generation:', error);
    }
  };

  const handlePresetQuestion = (question: string) => {
    setInput(question);
  };

  useEffect(() => {
    let sessionId = sessionStorage.getItem('sessionId');
    if (!sessionId) {
      sessionId = uuidv4();
      sessionStorage.setItem('sessionId', sessionId);
      console.log('Generated new sessionId:', sessionId);
    } else {
      console.log('Existing sessionId:', sessionId);
    }
  }, []);

  useEffect(() => {
    if (mergedConfig?.initialMessages) {
      if (mergedConfig.initialMessages.length > 0 && messages.length === 0) {
        setMessages(
          mergedConfig.initialMessages.map((message) => ({
            ...message,
            role: message.role as 'assistant' | 'user', // Explicitly cast role to the correct type
            status: message.status as 'delivered' | 'sending' | 'failed' | 'receiving', // Explicitly cast status to the correct type
          }))
        ); // Set initial messages only if messages are empty
      }
    }
  }, [mergedConfig?.initialMessages, messages.length]); // Add messages.length to prevent infinite updates

  // Ensure both arrays are of the same length
  const pairedPresetQuestions = mergedConfig?.presetQuestions?.map((question, index) => ({
    fullText: question,
    abbreviation: mergedConfig.presetQuestionAbbreviations?.[index] || question, // Fallback to full text if abbreviation is missing
  })) || [];

  if (!mergedConfig) {
    return <div>Loading...</div>; // Handle null mergedConfig
  }

  return (
    <div
      className={`floating-chat-window ${isMinimized ? 'minimized' : ''}`}
      style={{
        ...windowStyle,
        borderColor: mergedConfig.primaryColor,
        color: mergedConfig.secondaryColor, // Apply secondary color to text
        fontFamily: mergedConfig.fontFamily, // Apply global font type
      }}
    >
      <div
        className="chat-header"
        style={{
          backgroundColor: mergedConfig.primaryColor, // Apply primaryColor to header background
          color: mergedConfig.secondaryColor, // Ensure consistent text color
          fontFamily: mergedConfig.fontFamily, // Apply global font type to header
        }}
        onClick={() => setIsMinimized(!isMinimized)}
      >
        <div className="header-content">
          {isMinimized ? mergedConfig.minimizedTitle : `${mergedConfig.headerTitle}`} {/* Display companyName */}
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
                backgroundColor: mergedConfig.helpButtonBackground, // Independent background color
                color: mergedConfig.helpButtonTextColor, // Independent text color
                fontFamily: mergedConfig.fontFamily, // Apply global font type to help button
              }}
              onClick={(e) => {
                e.stopPropagation();
                handleConnect();
              }}
            >
              {mergedConfig.helpButtonText}
            </button>
          )}
          <button
            className="minimize-button"
            style={{
              color: mergedConfig.primaryColor, // Apply primaryColor to minimize button
              fontFamily: mergedConfig.fontFamily, // Apply global font type to minimize button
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
            styleConfig={mergedConfig} // Use mergedConfig for dynamic styling
            companyContext={companyContext}
            userName={mergedConfig.userName} // Use mergedConfig for userName
            assistantName={mergedConfig.assistantName} // Use mergedConfig for assistantName
            companyName={mergedConfig.companyName || 'Default Company Name'} // Use mergedConfig for companyName
          />
          {showPresetButtons && (
            <div
              className="preset-buttons"
              style={{
                backgroundColor: mergedConfig.presetButtonBackground, // Customizable background color
              }}
            >
              {pairedPresetQuestions.map((question, index) => (
                <button
                  key={index}
                  onClick={() => handlePresetQuestion(question.fullText)}
                  className="preset-button"
                  style={{
                    borderColor: mergedConfig.presetButtonTextColor || '#000000', // Fallback to default color
                    backgroundColor: mergedConfig.presetButtonBackground || '#ffffff', // Fallback to default background
                    color: mergedConfig.presetButtonTextColor || '#000000', // Fallback to default text color
                  }}
                  onMouseOver={(e) => {
                    (e.target as HTMLButtonElement).style.backgroundColor = mergedConfig.presetButtonHoverBackground || '#e0efff'; // Fallback to default hover background
                  }}
                  onMouseOut={(e) => {
                    (e.target as HTMLButtonElement).style.backgroundColor = mergedConfig.presetButtonBackground || '#ffffff'; // Reset to default background
                  }}
                >
                  {question.abbreviation} {/* Display abbreviation */}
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
              placeholder={mergedConfig.inputPlaceholder}
            />
            <button onClick={handleSend} disabled={!input.trim() || isSending}>
              {isSending ? mergedConfig.stopButtonText : mergedConfig.sendButtonText}
            </button>
          </div>
        </>
      )}
    </div>
  );
};

export default FloatingChatWindow;