// // src/types/websocket.ts
// export type WebSocketStatus = 
//   | 'connecting'
//   | 'connected'
//   | 'reconnecting'
//   | 'error'
//   | 'disconnected';

// export type WebSocketMessage = 
//   | SessionMessage
//   | WaitingListUpdateMessage
//   | SystemMessage
//   | SessionControlMessage;

// export type SessionMessage = {
//   type: 'SESSION_MESSAGE';
//   session_id: string;
//   content: string;
//   timestamp: number;
//   sender: 'agent' | 'customer';
// };

// export type WaitingListUpdateMessage = {
//   type: 'WAITING_LIST_UPDATE';
//   queue: Customer[];
// };

// export type SystemMessage = {
//   type: 'SYSTEM';
//   message: string;
//   timestamp: number;
// };

// export type SessionControlMessage = {
//   type: 'SESSION_STARTED' | 'SESSION_ENDED';
//   session_id: string;
//   client_id: string;
// };

// export type ChatWindow = {
//   id: string;
//   session_id: string;
//   messages: Message[];
//   socket: ChatWebSocket | null;
//   status: 'connecting' | 'connected' | 'closed';
//   customer_info: {
//     id: string;
//     name: string;
//     status: 'waiting' | 'in_progress' | 'closed';
//   };
// };

// export type Message = {
//   id: string;
//   content: string;
//   timestamp: number;
//   sender: 'agent' | 'customer';
//   status: 'pending' | 'sent' | 'failed' | 'delivered';
// };

// export type WebSocketConfig = {
//   companyDomain: string;
//   clientType: 'agent' | 'customer';
//   auth: {
//     agentId?: string;
//     token?: string;
//     username?: string;
//   };
// };