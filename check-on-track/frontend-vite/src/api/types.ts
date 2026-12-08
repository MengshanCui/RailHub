// // src/api/types.ts

// import ChatWebSocket from "./websocket";

// // WebSocket 消息类型
// export type WebSocketMessage = 
//   | WaitingListUpdateMessage
//   | SessionStartedMessage
//   | SessionMessage
//   | SessionEndedMessage
//   | SystemMessage;

// type StrictWebSocketMessage = 
// | SessionMessage
// | WaitingListUpdateMessage
// | SessionControlMessage;

// type SessionMessage = {
//   type: 'SESSION_MESSAGE';
//   session_id: string;
//   content: string;
//   timestamp: number;
//   sender: 'agent' | 'customer';
// };

// type SessionControlMessage = {
//   type: 'SESSION_STARTED' | 'SESSION_ENDED';
//   session_id: string;
//   client_id: string;
// };

// // WebSocket 状态类型
// export type WebSocketStatus = 'connecting' 
// | 'connected' 
// | 'reconnecting' 
// | 'disconnected' 
// | 'error'
// | 'disconnected'; // 添加缺失的状态;

// // WebSocket 配置类型
// export interface WebSocketConfig {
//   companyDomain: string;
//   clientType: 'customer' | 'agent';
//   auth: {
//     username: string;
//     token: string;
//   };
// }

// // 等待队列更新消息
// export interface WaitingListUpdateMessage {
//   type: "WAITING_LIST_UPDATE";
//   queue: Array<{
//     client_id: string;
//     wait_time: number;  // 单位：秒
//   }>;
//   timestamp: number;
// }

// // 会话开始消息
// export interface SessionStartedMessage {
//   type: "SESSION_STARTED";
//   session_id: string;
//   client_id: string;
//   agent_id: string;
//   timestamp: number;
// }

// // 会话消息
// export interface SessionMessage {
//   type: "SESSION_MESSAGE";
//   session_id: string;
//   content: string;
//   sender: "agent" | "customer";
//   timestamp: number;
// }

// // 会话结束消息
// export interface SessionEndedMessage {
//   type: "SESSION_ENDED";
//   session_id: string;
//   reason: "client_disconnect" | "agent_disconnect" | "manual_close";
//   timestamp: number;
// }

// // 系统消息
// export interface SystemMessage {
//   type: "SYSTEM";
//   code: string;
//   message: string;
//   timestamp: number;
// }

// // 聊天窗口类型
// export interface ChatWindow {
//   id: string;
//   session_id: string;
//   messages: Message[];
//   socket: ChatWebSocket | null;
//   status: "connecting" | "connected" | "error" | "reconnecting";
//   customer_info: {
//     id: string;
//     name: string;
//     status: "waiting" | "in_progress" | "resolved";
//   };
// }

// // 单条消息类型
// export interface Message {
//   id: string;
//   sender: "agent" | "customer" | "system";
//   content: string;
//   timestamp: number;
//   status: "pending" | "delivered" | "read" | "failed";
// }

// // 客服资料类型（可选导出）
// export type AgentProfile = {
//   domain: string;
//   agentId: string;
//   token: string;
//   username: string;
//   skills?: string[];
// };

// // 队列项类型（可选导出）
// export type QueueItem = {
//   clientId: string;
//   customerName: string;
//   waitingSince: number;  // 时间戳
//   waitTime: number;      // 等待时长（秒）
//   questionType?: string;
// };