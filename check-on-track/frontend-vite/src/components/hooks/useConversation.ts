// src/hooks/useConversation.ts
import { useEffect, useState } from 'react';
import { Message, Conversation } from '../../type/message';

const CONVERSATION_KEY = 'chat_conversation';

export default function useConversation(senderType: 'user' | 'support') {
  const [conversation, setConversation] = useState<Conversation>([]);

  // 类型校验函数
  const isValidMessage = (msg: any): msg is Message => {
    return (
      typeof msg?.id === 'string' &&
      typeof msg?.content === 'string' &&
      ['user', 'support'].includes(msg?.sender) &&
      typeof msg?.timestamp === 'number'
    );
  };

  // 初始化时加载历史记录
  useEffect(() => {
    const saved = localStorage.getItem(CONVERSATION_KEY);
    if (saved) {
      try {
        const parsed = JSON.parse(saved);
        // 添加类型校验
        if (Array.isArray(parsed) && parsed.every(isValidMessage)) {
          setConversation(parsed);
        }
      } catch (e) {
        console.error('Failed to load conversation:', e);
      }
    }
  }, []);

  // 保存到本地存储
  const persistConversation = (conversation: Conversation) => {
    try {
      localStorage.setItem(CONVERSATION_KEY, JSON.stringify(conversation));
    } catch (e) {
      console.error('LocalStorage is full, consider implementing cleanup:', e);
    }
  };

  // 添加新消息
  const addMessage = (content: string, sender: 'user' | 'support') => {
    const newMessage: Message = {
      id: Date.now().toString(),
      content,
      sender,
      timestamp: Date.now()
    };

    setConversation(prev => {
      const newConversation = [...prev, newMessage];
      persistConversation(newConversation);
      return newConversation;
    });
  };

  // 清空对话
  const clearConversation = () => {
    setConversation([]);
    localStorage.removeItem(CONVERSATION_KEY);
  };

  return {
    conversation,
    addMessage,
    clearConversation
  };
}