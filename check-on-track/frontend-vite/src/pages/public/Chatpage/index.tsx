import React, { useState, useRef, useEffect, useCallback } from 'react';
import useWebSocket from 'react-use-websocket';
import './styles.css';
import { authAPI, ChatMessage, ChatRequest, ChatResponse } from '../../../api/auth';
import { v4 as uuidv4 } from 'uuid';

interface FloatingChatWindowProps {
  companyContext: string;
}

const FloatingChatWindow: React.FC<FloatingChatWindowProps> = ({ companyContext }) => {
  const [isMinimized, setIsMinimized] = useState(false);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState('');
  const [showPresetButtons, setShowPresetButtons] = useState(true);
  const [webSocketUrl, setWebSocketUrl] = useState<string | null>(null);
  const [isSending, setIsSending] = useState(false);
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const shouldScrollToBottom = useRef(true);

  // WebSocket connection configuration
  const { sendMessage, lastMessage, readyState } = useWebSocket(webSocketUrl, {
    onOpen: () => {
      console.log('WebSocket connection established');
      setConnectionStatus('connected');
      setShowPresetButtons(false);
    },
    onClose: () => {
      console.log('WebSocket connection closed');
      setConnectionStatus('disconnected');
      setShowPresetButtons(true);
      // Reset URL after closing
      setWebSocketUrl(null);
    },
    shouldReconnect: () => false, // Disable auto-reconnect
    reconnectAttempts: 0, // Disable auto-reconnect
    share: true, // Enable connection sharing
  });

  // Connection status management
  const [connectionStatus, setConnectionStatus] = useState<
    'connecting' | 'connected' | 'disconnected'
  >('disconnected');

  const getConnectionStatusText = useCallback(() => {
    return {
      connecting: 'Connecting...',
      connected: 'Connected',
      disconnected: 'Disconnected'
    }[connectionStatus];
  }, [connectionStatus]);

  // Scroll messages to the bottom
  const scrollToBottom = () => {
    if (shouldScrollToBottom.current) {
      messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
    }
  };

  useEffect(() => {
    scrollToBottom();
  }, [messages]);

  // Manual connection
  const handleConnect = () => {
    if (!companyContext) {
      console.error('Missing companyContext');
      return;
    }
    
    // Only initiate connection when disconnected
    if (connectionStatus === 'disconnected') {
      setConnectionStatus('connecting');
      // Generate new WebSocket URL to trigger connection
      setWebSocketUrl(`ws://localhost:8000/ws/${companyContext}/user`);
    }
  };

  // Handle received messages
  useEffect(() => {
    if (lastMessage?.data) {
      try {
        const parsed = JSON.parse(lastMessage.data); // Can parse basic types like numbers, booleans, etc.
        console.log('Parsed message:', parsed);
  
        let messageText: string;
  
        // Case 1: Parsed result is an object (Object or Array)
        if (typeof parsed === 'object' && parsed !== null) {
          // Try to extract from object properties
          messageText = parsed.content || parsed.text || parsed.message || parsed.data;
        } 
        // Case 2: Parsed result is a basic type (number/string/boolean)
        else {
          // Directly convert to string
          messageText = String(parsed);
        }
  
        if (messageText) {
          addNewMessage({
            text: messageText,
            sender: 'support',
            status: 'delivered'
          });
        } else {
          console.warn('Invalid object structure:', parsed);
        }
      } catch (error) {
        // Handle non-JSON plain text messages
        addNewMessage({
          text: lastMessage.data,
          sender: 'support',
          status: 'delivered'
        });
      }
      setIsSending(false); // Allow sending new messages after receiving a response
    }
  }, [lastMessage]);

  // Add new message helper function
  const addNewMessage = (message: {
    text: string;
    sender: 'user' | 'support';
    status?: ChatMessage['status'];
  }) => {
    const newMessage: ChatMessage = {
      id: Date.now().toString(),
      timestamp: Date.now(),
      status: message.status || 'delivered',
      role: message.sender === 'user' ? 'user' : 'assistant',
      content: message.text,
    };

    setMessages(prev => [...prev, newMessage]);
  };

  // Enhanced streaming logic for sending messages
  const handleSend = async () => {
    if (isSending) {
      // Stop generation logic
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
  
    // Optimistic update
    setInput('');
    setIsSending(true);
    let aiMessageId = uuidv4();
  
    setMessages((prev) => [...prev, newMessage]);
    try {
      if (connectionStatus === 'connected') {
        // Send message via WebSocket
        sendMessage(input);
        return;
      } else {
        console.log(`Connection status: ${connectionStatus}`);
      }
  
      // Create AbortController to cancel request
      const controller = new AbortController();
      const timeoutId = setTimeout(() => controller.abort(), 10000); // 30 seconds timeout
  
      // Initialize AI response message
      setMessages((prev) => [
        ...prev,
        {
          id: aiMessageId,
          timestamp: Date.now(),
          status: 'receiving',
          role: 'assistant',
          content: 'Waiting...', // Placeholder content
        },
      ]);
  
      // Build request
      const chatRequest: ChatRequest = {
        prompt: input,
        max_length: 100,
        temperature: 0.5,
        session_id: sessionStorage.getItem('sessionId') || undefined,
      };
  
      // Send streaming request
      const response = await fetch(`http://localhost:8000/railsRutgers/railChat`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-Session-ID': sessionStorage.getItem('sessionId') || '',
        },
        body: JSON.stringify(chatRequest),
        signal: controller.signal,
      });
  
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
    console.log('Processing chunk:', chunk);
    const parsed = JSON.parse(chunk);
    const deltaContent = parsed.choices[0]?.delta?.content || '';
    const finishReason = parsed.choices[0]?.finish_reason;

    if (deltaContent) {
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
      }
      else{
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
  } catch (e) {
    console.error('JSON parsing failed:', e, 'Original data:', chunk);
  }
};


while (true) {
  const { done, value } = await reader.read();
  if (done) {
    if (buffer.trim()) {
      try {
        const lines = buffer.split('\n');
        for (const line of lines) {
          if (line.trim()) {
            processChunk(line); // Process remaining data
          }
        }
      } catch (e) {
        console.error('Error processing remaining data:', e, 'Original data:', buffer);
      }
    }
    console.log('Streaming completed');
    break; // Exit the loop correctly
  }

  buffer += decoder.decode(value, { stream: true });

  // Parse JSON data chunks line by line
  let newlineIndex;
  while ((newlineIndex = buffer.indexOf('\n')) !== -1) {
    const jsonStr = buffer.slice(0, newlineIndex).trim(); // Extract one line of JSON data
    buffer = buffer.slice(newlineIndex + 1); // Keep remaining data in the buffer

    if (jsonStr) {
      try {
        processChunk(jsonStr); // Process JSON data chunk
      } catch (e) {
        console.error('JSON parsing failed:', e, 'Original data:', jsonStr);
      }
    }
  }
}

// Final status update
setMessages((prev) =>
  prev.map((msg) =>
    msg.id === aiMessageId ? { ...msg, status: 'delivered' } : msg
  )
);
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
        // Show error alert
        alert('Request failed, please check your network connection');
      }
    } finally {
      setIsSending(false);
      setInput('');
    }
  };
  
  // Stop generation logic
  const stopGeneration = async () => {
    try {
      // Call the backend API to stop generation
      const sessionId = sessionStorage.getItem('sessionId');
      if (!sessionId) {
        console.log('Session ID not found');
        
        return;
      }
      console.log('Session ID:', sessionId);
      
  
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
  

  // Handle preset questions
  const handlePresetQuestion = (question: string) => {
    setInput(question);
  };

  // Optimized message update logic
  const MessageList = () => {
    const messagesEndRef = useRef<HTMLDivElement>(null);

    useEffect(() => {
      // Auto-scroll to the bottom
      messagesEndRef.current?.scrollIntoView({ behavior: 'instant' });
    }, [messages]);

    return (
      <div className="message-container">
        {messages.map(msg => (
          <div key={msg.id} className={`message ${msg.role}`}>
            <div className="content">
              {msg.content}
            </div>
            <div className="status">
              {msg.status === 'failed' && <span className="error-indicator">Failed</span>}
            </div>
          </div>
        ))}
        <div ref={messagesEndRef} />
      </div>
    );
  };

  useEffect(() => {
    // 检查 sessionStorage 中是否已经有 session_id
    let sessionId = sessionStorage.getItem('sessionId');
    if (!sessionId) {
      // 如果没有，生成一个新的 session_id 并保存到 sessionStorage
      sessionId = uuidv4();
      sessionStorage.setItem('sessionId', sessionId);
      console.log('Generated new sessionId:', sessionId);
    } else {
      console.log('Existing sessionId:', sessionId);
    }
  }, []); // 只在组件加载时运行一次

  // Render chat window
  return (
    <div className={`floating-chat-window ${isMinimized ? 'minimized' : ''}`}>
      <div className="chat-header" onClick={() => setIsMinimized(!isMinimized)}>
        <div className="header-content">
          {isMinimized ? (
            "Chat"
          ) : (
            <>
              Chat Assistant
              {connectionStatus !== 'disconnected' && (
                <span className={`connection-status ${connectionStatus}`}>
                  {getConnectionStatusText()}
                </span>
              )}
            </>
          )}
        </div>
        <div className="header-controls">
          {connectionStatus === 'disconnected' && !isMinimized && (
            <button
              className="help-button"
              onClick={(e) => {
                e.stopPropagation();
                handleConnect(); // Manual connection
              }}
            >
              Request Help
            </button>
          )}
          <button 
            className="minimize-button"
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
          <div className="chat-messages">
            <MessageList />
            <div ref={messagesEndRef} />
          </div>

          {showPresetButtons && (
            <div className="preset-buttons">
              <button 
                onClick={() => handlePresetQuestion('How to book a ticket?')}
                className="preset-button"
              >
                Book Ticket
              </button>
              <button
                onClick={() => handlePresetQuestion('How to change my ticket?')}
                className="preset-button"
              >
                Change Ticket
              </button>
              <button
                onClick={() => handlePresetQuestion('How to refund my ticket?')}
                className="preset-button"
              >
                Refund Ticket
              </button>
            </div>
          )}

          <div className="chat-footer">
            <input
              type="text"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyPress={(e) => e.key === 'Enter' && handleSend()}
              placeholder="Type a message..."
              // disabled={connectionStatus !== 'connected' && isSending}
            />
            <button 
              onClick={handleSend}
              disabled={ !isSending && !input.trim() }
            >
              {isSending ? 'Stop' : 'Send'}
            </button>
          </div>
        </>
      )}
    </div>
  );
};

export default FloatingChatWindow;