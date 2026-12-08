from typing import Dict, Deque
from collections import deque
from fastapi import WebSocket
import uuid
import time

class ConnectionPool:
    def __init__(self):
        self.waiting_pool: Dict[str, WebSocket] = {}  # Waiting users pool
        self.active_connections: Dict[str, dict] = {}  # Active connections between users and support agents
        self.supports: Dict[str, WebSocket] = {}  # Support agents pool
        self.request_queue: Deque[str] = deque()  # Queue of user requests

    async def add_user(self, websocket: WebSocket):
        await websocket.accept()
        user_id = str(uuid.uuid4())
        self.waiting_pool[user_id] = websocket
        self.request_queue.append(user_id)
        await self._notify_supports()
        return user_id

    async def add_support(self, websocket: WebSocket):
        await websocket.accept()
        support_id = str(uuid.uuid4())
        self.supports[support_id] = websocket
        await self._send_waiting_list(websocket)
        return support_id

    async def pair_connection(self, user_id: str, support_ws: WebSocket):
        if user_id not in self.waiting_pool:
            return False

        user_ws = self.waiting_pool.pop(user_id)
        self.active_connections[user_id] = {
            "user": user_ws,
            "support": support_ws
        }
        await user_ws.send_json({"type": "connected", "message": "Support agent has joined the conversation"})
        await support_ws.send_json({"type": "connected", "user_id": user_id})
        await self._notify_supports()
        return True

    async def _notify_supports(self):
        """Notify all support agents to update the waiting list"""
        waiting_list = list(self.waiting_pool.keys())
        for support_ws in self.supports.values():
            await support_ws.send_json({
                "type": "waiting_list",
                "users": waiting_list
            })

    async def _send_waiting_list(self, support_ws: WebSocket):
        """Send the waiting list to a specific support agent"""
        await support_ws.send_json({
            "type": "waiting_list",
            "users": list(self.waiting_pool.keys())
        })

    # Add to the ConnectionPool class
    async def get_waiting_users(self) -> list:
        """Get the list of waiting users with their connection times"""
        return [
            {"id": uid, "connected_at": int(time.time())} 
            for uid in self.waiting_pool.keys()
        ]

    # Modify the notification method
    async def _notify_supports(self):
        """Notify all support agents to update the waiting list"""
        waiting_users = await self.get_waiting_users()
        for support_ws in self.supports.values():
            await support_ws.send_json({
                "type": "waiting_list",
                "users": waiting_users
            })

# Singleton instance of the connection pool
pool = ConnectionPool()