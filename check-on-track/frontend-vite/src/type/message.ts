// src/types.ts
export interface Message {
    id: string;
    content: string;
    sender: 'user' | 'support';
    timestamp: number;
  }
  
  export type Conversation = Message[];