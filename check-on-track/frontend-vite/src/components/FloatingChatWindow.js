import React, { useState } from 'react';
import '../styles/FloatingChatWindow.css';

function FloatingChatWindow() {
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [isLoading, setIsLoading] = useState(false);

  const handleSend = async () => {
    if (input.trim() === "") return;
    setIsLoading(true);
    // 显示用户发送的消息
    setMessages(prev => [...prev, { sender: "user", text: input }]);

    try {
      const response = await fetch("http://127.0.0.1:8000/chat", {
        method: "POST",
        headers: {
          "Content-Type": "application/json; charset=utf-8"
        },
        body: JSON.stringify({
          prompt: input,
          max_length: 100,       // 可根据需要调整
          temperature: 0.7       // 可根据需要调整
        })
      });

      const data = await response.json();
      // 显示后端返回的消息
      setMessages(prev => [...prev, { sender: "bot", text: data.response }]);
    } catch (error) {
      setMessages(prev => [...prev, { sender: "bot", text: "Error: " + error.message }]);
    }

    setInput("");
    setIsLoading(false);
  };

  return (
    <div className="floating-chat-window">
      <div className="chat-header">Chat</div>
      <div className="chat-messages">
        {messages.map((msg, idx) => (
          <div key={idx} className={`chat-message ${msg.sender}`}>
            {msg.text}
          </div>
        ))}
      </div>
      <div className="chat-footer">
        <input
          type="text"
          value={input}
          placeholder="Type a message..."
          onChange={(e) => setInput(e.target.value)}
          onKeyPress={(e) => { if (e.key === "Enter") handleSend(); }}
        />
        <button onClick={handleSend} disabled={isLoading}>
          Send
        </button>
      </div>
    </div>
  );
}

export default FloatingChatWindow;
