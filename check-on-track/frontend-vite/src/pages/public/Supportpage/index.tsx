// SupportPanel.tsx
import { useState, useEffect, useRef } from 'react';
import useWebSocket from 'react-use-websocket';
import { useParams } from 'react-router-dom';
import useConversation from '../../../components/hooks/useConversation';
import MessageBubble from '../../../components/common/MessageBubble';
import './styles.css'; // 新增样式文件

interface WaitingUser {
  id: string;
  connectedAt: number;
}

export default function SupportPanel() {
  const { companyDomain } = useParams<{ companyDomain: string }>();
  const [isSidebarOpen, setIsSidebarOpen] = useState(true);
  const [waitingUsers, setWaitingUsers] = useState<WaitingUser[]>([]);
  const [currentUserId, setCurrentUserId] = useState<string | null>(null);
  const messageListRef = useRef<HTMLDivElement>(null);

  const { conversation, addMessage } = useConversation('support');
  const { sendJsonMessage } = useWebSocket(
    `ws://localhost:8000/ws/${companyDomain}/support`,
    {
      onOpen: () => console.log("客服端连接成功"),
      onMessage: (event) => {
        try {
          const data = JSON.parse(event.data);
          switch(data.type) {
            case 'waiting_list':
              setWaitingUsers(data.users.map((id: string) => ({
                id: String(id),
                connectedAt: Date.now()
              })));
              
              console.log("Data Structure:", data);
              break;
            case 'connected':
              setCurrentUserId(data.user_id);
              break;
            case 'message':
              addMessage(
                data.content,
                'user',
              );
              break;
            default:
              console.warn('未处理的消息类型:', data.type);
          }
        } catch (error) {
          console.error('消息解析失败:', error, '原始数据:', event.data);
        }
      },
      shouldReconnect: () => true,
    }
  );

  useEffect(() => {
    if (messageListRef.current) {
      messageListRef.current.scrollTop = messageListRef.current.scrollHeight;
    }
  }, [conversation]);

  // 接受用户请求
  const handleAccept = (userId: string) => {
    sendJsonMessage({
      type: 'accept',
      user_id: userId,
    });
  
    // 等待 WebSocket 连接完成后滚动到底部
    setTimeout(() => {
      if (messageListRef.current) {
        messageListRef.current.scrollTop = messageListRef.current.scrollHeight;
      }
    }, 100); // 延迟以确保消息加载完成
  };

  // 发送消息
  const handleSend = (content: string) => {
    if (!currentUserId) return;
    
    const newMessage = {
      id: `msg_${Date.now()}`,
      content,
      sender: 'support',
      timestamp: Date.now()
    };
    
    addMessage(content, 'support');
    sendJsonMessage({
      type: 'message',
      user_id: currentUserId,
      content
    });
  };

  // 等待时间计算
  const getWaitingTime = (timestamp: number) => {
    const minutes = Math.floor((Date.now() - timestamp) / 60000);
    return `${minutes} minutes`;
  };

  return (
    <div className="support-chat-container">
      {/* Sidebar */}
      <div className={`sidebar ${isSidebarOpen ? 'open' : ''}`}>
        <div className="waiting-list">
          <h3>Waiting Users ({waitingUsers.length})</h3>
          <div className="user-list">
            {waitingUsers.map((user) => (
              <div key={user.id} className="user-item">
                <div className="user-info">
                  <span>User #{user.id.slice(-6)}</span>
                  <small>Waiting for {getWaitingTime(user.connectedAt)}</small>
                </div>
                <button
                  onClick={() => handleAccept(user.id)}
                  disabled={!!currentUserId}
                  className="accept-button"
                >
                  {currentUserId ? 'Busy' : 'Accept Conversation'}
                </button>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* Main Chat Area */}
      <div className="main-chat">
        <div className="header">
          <button 
            className="menu-button"
            onClick={() => setIsSidebarOpen(!isSidebarOpen)}
          >
            ☰
          </button>
          <h2>{currentUserId ? `Serving User #${currentUserId.slice(-6)}` : 'Support Dashboard'}</h2>
        </div>

        {currentUserId ? (
          <>
            <div className="message-list" ref={messageListRef}>
              {conversation.map((message) => (
                <MessageBubble
                  key={message.id}
                  message={message}
                  isOwn={message.sender === 'support'}
                />
              ))}
            </div>
            <div className="input-area">
              <input
                type="text"
                placeholder="Enter a message and press Enter"
                onKeyPress={(e) => {
                  if (e.key === 'Enter' && e.currentTarget.value.trim()) {
                    handleSend(e.currentTarget.value.trim());
                    e.currentTarget.value = '';
                  }
                }}
              />
              <button 
                onClick={() => {
                  const input = document.querySelector('input');
                  if (input?.value.trim()) {
                    handleSend(input.value.trim());
                    input.value = '';
                  }
                }}
              >
                Send
              </button>
            </div>
          </>
        ) : (
          <div className="empty-state">
            <h4>No Active Conversations</h4>
            <p>Select a waiting user from the list on the left to start a conversation</p>
          </div>
        )}
      </div>
    </div>
  );
}