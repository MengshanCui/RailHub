// src/components/SupportPanel.tsx
import useWebSocket from 'react-use-websocket';
import { useState, useEffect } from 'react';
import useConversation from '../../../components/hooks/useConversation';
import MessageBubble from '../../../components/common/MessageBubble';
import { useParams } from 'react-router-dom';

interface WaitingUser {
  id: string;
  connectedAt: number;
}

export default function SupportPanel() {
  const { companyDomain } = useParams<{ companyDomain: string }>();
  const [waitingUsers, setWaitingUsers] = useState<WaitingUser[]>([]);
  const [currentUserId, setCurrentUserId] = useState<string | null>(null);
  
  const { conversation, addMessage } = useConversation('support');
  const { sendJsonMessage, lastMessage } = useWebSocket(
    `ws://localhost:8000/ws/${companyDomain}/support`,
    {
      onOpen: () => console.log("客服端连接成功"),
      onMessage: (event) => {
        try {
          console.log("收到原始消息:", event.data); // 调试日志
          
          const data = JSON.parse(event.data);
          switch(data.type) {
            case 'waiting_list':
              setWaitingUsers(data.users.map((id: string) => ({
                id: String(id), // 确保 id 是字符串类型
                connectedAt: Date.now()
              })));
              break;
            case 'connected':
              setCurrentUserId(data.user_id);
              break;
            case 'message':
              // 添加完整消息处理
              // addMessage({
              //   id: `msg_${Date.now()}`,
              //   content: data.content,
              //   sender: 'user',
              //   timestamp: data.timestamp
              // });
              
              addMessage(data.content, 'user');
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

  // 接受用户请求
  const handleAccept = (userId: string) => {
    console.log('尝试接听用户:', userId);
    try {
      sendJsonMessage({
        type: 'accept',
        user_id: userId
      });
    } catch (error) {
      console.error('发送accept失败:', error);
      alert('接听请求发送失败，请检查网络连接');
    }
  };

  // 发送客服消息
  const handleSend = (content: string) => {
    if (!currentUserId) return;
    
    addMessage(content, 'support');
    sendJsonMessage({
      type: 'message',
      user_id: currentUserId,
      content
    });
  };

  // 计算等待时间
  const getWaitingTime = (timestamp: number) => {
    const minutes = Math.floor((Date.now() - timestamp) / 60000);
    return `${minutes} 分钟`;
  };

  return (
    <div className="support-dashboard">
      {/* 等待用户侧边栏 */}
      <div className="waiting-list">
        <h3>等待中的用户 ({waitingUsers.length})</h3>
        <div className="user-list">
          {waitingUsers.map((user) => (
            <div key={user.id} className="user-item">
              <div className="user-info">
                <span>用户 #{user.id.slice(-6)}</span>
                <small>等待 {getWaitingTime(user.connectedAt)}</small>
              </div>
              <button
                onClick={() => handleAccept(user.id)}
                disabled={!!currentUserId}
                className="accept-button"
              >
                {currentUserId ? '忙碌中' : '接受对话'}
              </button>
            </div>
          ))}
        </div>
      </div>

      {/* 主聊天区域 */}
      <div className="chat-main">
        {currentUserId ? (
          <>
            <div className="message-list">
              {conversation.map((message) => (
                <MessageBubble
                  key={message.id}
                  message={message}
                  isOwn={message.sender === 'support'}
                />
              ))}
            </div>
            <input
              type="text"
              placeholder="输入消息后按回车"
              onKeyPress={(e) => {
                if (e.key === 'Enter' && e.currentTarget.value.trim()) {
                  handleSend(e.currentTarget.value);
                  e.currentTarget.value = '';
                }
              }}
            />
          </>
        ) : (
          <div className="empty-state">
            <h4>当前没有进行中的对话</h4>
            <p>从左侧列表选择等待用户开始对话</p>
          </div>
        )}
      </div>
    </div>
  );
}