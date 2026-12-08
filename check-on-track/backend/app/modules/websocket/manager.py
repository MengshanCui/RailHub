# services/websocket_manager.py
from typing import Dict, Optional
from fastapi import WebSocket
import uuid
import json

class SessionManager:
    def __init__(self):
        # Store user sessions {session_id: user_websocket}
        self.user_sessions: Dict[str, WebSocket] = {}
        # Store agent sessions {session_id: agent_websocket}
        self.agent_sessions: Dict[str, WebSocket] = {}
        # Session state tracking {session_id: {'status': 'waiting'|'in_progress'|'closed'}}
        self.session_states: Dict[str, dict] = {}

    async def create_user_session(self, websocket: WebSocket):
        session_id = str(uuid.uuid4())
        self.user_sessions[session_id] = websocket
        self.session_states[session_id] = {
            'status': 'waiting',
            'agent_id': None
        }
        await self._notify_agent_system(session_id)
        return session_id

    async def assign_agent(self, session_id: str, agent_websocket: WebSocket):
        if session_id in self.user_sessions:
            self.agent_sessions[session_id] = agent_websocket
            self.session_states[session_id]['status'] = 'in_progress'
            self.session_states[session_id]['agent_id'] = id(agent_websocket)
            
            # Notify both parties that the connection is successful
            await self._send_to_user(session_id, {
                "type": "SYSTEM",
                "content": "Agent has joined the conversation"
            })
            await self._send_to_agent(session_id, {
                "type": "SYSTEM",
                "content": "Successfully connected to the user conversation",
                "history": self._get_session_history(session_id)
            })

    async def handle_message(self, session_id: str, message: dict, is_agent: bool):
        if session_id not in self.user_sessions:
            return False

        # Store the message in the history
        self._store_message(session_id, message)

        # Route the message
        if is_agent:
            # Agent sends to user
            await self._send_to_user(session_id, message)
        else:
            # User sends to agent
            if self.session_states[session_id]['status'] == 'in_progress':
                await self._send_to_agent(session_id, message)
            else:
                await self._send_to_user(session_id, {
                    "type": "SYSTEM",
                    "content": "Connecting you to an agent, please wait..."
                })

        return True

    async def close_session(self, session_id: str):
        # Close the connection and clean up resources
        if session_id in self.user_sessions:
            await self.user_sessions[session_id].close()
            del self.user_sessions[session_id]
        if session_id in self.agent_sessions:
            await self.agent_sessions[session_id].close()
            del self.agent_sessions[session_id]
        if session_id in self.session_states:
            del self.session_states[session_id]

    # Private methods omitted...