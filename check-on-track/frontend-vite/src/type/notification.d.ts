// src/types/notification.ts
export type NotificationType = 'success' | 'error' | 'warning' | 'info';
export type AutoCloseOption = number; // [!code focus]

export interface NotificationOptions {
  type?: NotificationType;
  autoClose?: AutoCloseOption; // [!code focus]
  position?: 'top-right' | 'top-left' | 'bottom-right' | 'bottom-left';
}

export interface NotificationAPI {
  notifications: Array<{ // [!code focus]
    id: string;
    message: string;
    options?: NotificationOptions;
  }>;
  showNotification: (
    message: string,
    options?: NotificationOptions
  ) => string;
  success: (message: string, autoClose?: number) => string; // [!code focus]
  error: (message: string, autoClose?: number) => string; // [!code focus]
  warning: (message: string, autoClose?: number) => string; // [!code focus]
  info: (message: string, autoClose?: number) => string; // [!code focus]
  dismiss: (id: string) => void;
}