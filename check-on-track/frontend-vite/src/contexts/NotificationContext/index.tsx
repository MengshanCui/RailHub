import React, { createContext, useState, ReactNode, useCallback } from 'react';
import "./style.css";

interface Notification {
  id: string;
  message: string;
  type: 'success' | 'error' | 'info' | 'warning';
  autoClose?: number;
}

interface NotificationContextType {
  notifications: Notification[];
  showNotification: (message: string, options: { type: 'success' | 'error' | 'info' | 'warning'; autoClose?: number }) => void;
  dismissNotification: (id: string) => void;
}

export const NotificationContext = createContext<NotificationContextType | undefined>(undefined);

export const NotificationProvider: React.FC<{ children: ReactNode }> = ({ children }) => {
  const [notifications, setNotifications] = useState<Notification[]>([]);

  const showNotification = useCallback((message: string, options: { type: 'success' | 'error' | 'info' | 'warning'; autoClose?: number }) => {
    const id = Math.random().toString(36).substr(2, 9);
    const autoClose = options.autoClose ?? 3000;

    setNotifications((prev) => [...prev, { id, message, type: options.type, autoClose }]);

    if (autoClose > 0) {
      setTimeout(() => {
        setNotifications((prev) => prev.filter((notification) => notification.id !== id));
      }, autoClose);
    }
  }, []);

  const dismissNotification = useCallback((id: string) => {
    setNotifications((prev) => prev.filter((notification) => notification.id !== id));
  }, []);

  return (
    <NotificationContext.Provider value={{ notifications, showNotification, dismissNotification }}>
      {children}
      <div className="notification-container">
        {notifications.map((notification) => (
          <div
            key={notification.id}
            className={`notification ${notification.type}`}
            onClick={() => dismissNotification(notification.id)}
          >
            {notification.message}
          </div>
        ))}
      </div>
    </NotificationContext.Provider>
  );
};