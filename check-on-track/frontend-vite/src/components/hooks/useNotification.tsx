import { useContext } from 'react';
import { NotificationContext } from '../../contexts/NotificationContext';

// Define the types for notification options and API
export interface NotificationOptions {
  type?: 'success' | 'error' | 'warning' | 'info';
  autoClose?: number; // Time in milliseconds to auto-dismiss the notification
}

export interface Notification {
  id: string;
  message: string;
  options?: NotificationOptions;
}

export interface NotificationAPI {
  notifications: Notification[];
  showNotification: (message: string, options?: NotificationOptions) => string;
  success: (message: string, autoClose?: number) => string;
  error: (message: string, autoClose?: number) => string;
  warning: (message: string, autoClose?: number) => string;
  info: (message: string, autoClose?: number) => string;
  dismiss: (id: string) => void;
}

const useNotification = () => {
  const context = useContext(NotificationContext);

  if (!context) {
    throw new Error('useNotification must be used within a NotificationProvider');
  }

  return context;
};

export default useNotification;