// // src/api/ChatWebSocket.ts
// export default class ChatWebSocket {
//     private instance: WebSocket;
//     private reconnectAttempts = 0;
//     private readonly maxReconnectAttempts = 5;
//     private readonly reconnectBaseDelay = 3000;
//     private heartbeatInterval?: NodeJS.Timeout;
//     private readonly heartbeatDelay = 25000;
  
//     constructor(
//       private config: WebSocketConfig,
//       private handlers: {
//         onMessage: (msg: WebSocketMessage) => void;
//         onStatusChange: (status: WebSocketStatus) => void;
//         onError?: (error: Event) => void;
//       }
//     ) {
//       this.instance = this.createSocket();
//       this.setupEventHandlers();
//     }
  
//     private createSocket(): WebSocket {
//       const url = this.buildWebSocketUrl();
//       this.handlers.onStatusChange('connecting');
//       return new WebSocket(url);
//     }
  
//     private buildWebSocketUrl(): string {
//       const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
//       const baseUrl = import.meta.env.DEV
//         ? `${protocol}//localhost:8000`
//         : `${protocol}//${window.location.host}`;
  
//       const path = this.config.clientType === 'agent' 
//         ? 'agent/connect' 
//         : 'client/connect';
  
//       const params = new URLSearchParams({
//         client_type: this.config.clientType,
//         agent_id: this.config.auth.agentId || '',
//         token: this.config.auth.token || ''
//       });
  
//       return `${baseUrl}/ws/${this.config.companyDomain}/${path}?${params}`;
//     }
  
//     private setupEventHandlers(): void {
//       this.instance.onopen = () => {
//         this.reconnectAttempts = 0;
//         this.handlers.onStatusChange('connected');
//         this.startHeartbeat();
//       };
  
//       this.instance.onmessage = (event) => {
//         try {
//           const message = this.parseMessage(event.data);
//           if (message) this.handlers.onMessage(message);
//         } catch (error) {
//           console.error('Message parsing error:', error);
//         }
//       };
  
//       this.instance.onerror = (error) => {
//         this.handlers.onError?.(error);
//         this.handlers.onStatusChange('error');
//         this.handleReconnect();
//       };
  
//       this.instance.onclose = (event) => {
//         this.cleanup();
//         if (!event.wasClean) {
//           this.handleReconnect();
//         }
//       };
//     }
  
//     private parseMessage(data: string): WebSocketMessage | null {
//       if (data === 'pong') return null;
//       try {
//         const raw = JSON.parse(data);
//         if (typeof raw?.type === 'string') {
//           return raw as WebSocketMessage;
//         }
//         return null;
//       } catch {
//         return null;
//       }
//     }
  
//     public sendMessage<T extends WebSocketMessage>(message: T): boolean {
//       try {
//         if (this.instance.readyState !== WebSocket.OPEN) return false;
        
//         const serialized = JSON.stringify(message);
//         this.instance.send(serialized);
//         return true;
//       } catch (error) {
//         console.error('Message send failed:', error);
//         return false;
//       }
//     }
  
//     private startHeartbeat(): void {
//       this.heartbeatInterval = setInterval(() => {
//         if (this.instance.readyState === WebSocket.OPEN) {
//           this.instance.send('ping');
//         }
//       }, this.heartbeatDelay);
//     }
  
//     private handleReconnect(): void {
//       if (this.reconnectAttempts >= this.maxReconnectAttempts) return;
  
//       const delay = this.reconnectBaseDelay * Math.pow(2, this.reconnectAttempts);
//       this.reconnectAttempts++;
  
//       setTimeout(() => {
//         this.instance = this.createSocket();
//         this.setupEventHandlers();
//       }, delay);
//     }
  
//     public close(code?: number): void {
//       this.instance.close(code);
//       this.cleanup();
//     }
  
//     private cleanup(): void {
//       clearInterval(this.heartbeatInterval);
//       this.handlers.onStatusChange('disconnected');
//     }
//   }