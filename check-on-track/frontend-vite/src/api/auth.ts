// src/api/auth.ts
import api from './axiosConfig';
import type { AxiosError } from 'axios';
import axios from 'axios'; // 默认导入方式

// 类型定义
export interface LoginCredentials {
  email: string;
  password: string;
  company_domain?: string; // Add this line
}

export interface User {
  id: string;
  username: string;
  email: string;
  tenantId?: string;
  roles?: string[];
}

export interface UserRecord {
  id: string;
  username: string;
  email: string;
}

export type UserRecordResponse = UserRecord[]; // The API returns an array of files directly

export interface LoginResponse {
  token: string;
  user: User;
}

export interface RegisterData {
  username: string;
  email: string;
  password: string;
  company_name: string; // Ensure this field is included
}

interface ApiResponse<T = any> {
  data: T;
  message?: string;
  valid?: boolean;
}

export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  timestamp: number;
  status: 'delivered' | 'sending' | 'failed' | 'receiving'; // Remove `undefined` to match `chatSettings`
}

export interface ChatRequest {
  prompt: string;
  max_length?: number;
  temperature?: number;
  session_id?: string;
}

export interface ChatResponse {
  response: string;
  session_id: string;
  expires_in: number;
}

export const authAPI = {
  // 公司域名验证（保持查询参数方式）
  verifyCompanyDomain: async (domain: string): Promise<boolean> => {
    try {
      const response = await api.get<ApiResponse<{ valid: boolean }>>(
        `/auth/company/check?domain=${domain}`
      );
      return response.data.data.valid;
    } catch (error) {
      handleApiError(error, '公司域名验证失败');
      return false;
    }
  },

  // 修改注册接口路径
  register: (companyDomain: string, data: RegisterData) => {
    console.log('Register payload:', data); // Log the payload for debugging
    return axios.post(`/api/${companyDomain}/auth/register`, data);
  },
  login: (companyDomain: string, credentials: LoginCredentials) => {
    return axios.post(`/api/${companyDomain}/auth/login`, credentials);
  },
  // 获取当前用户信息（统一错误处理）
  getCurrentUser: async (): Promise<User | null> => {
    try {
      const response = await api.get<ApiResponse<User>>('/auth/me');
      return response.data.data;
    } catch (error) {
      handleApiError(error, '获取用户信息失败');
      return null;
    }
  },

  // 退出登录（增加服务端通知）
  logout: async (): Promise<void> => {
    try {
      await api.post('/auth/logout');
    } finally {
      localStorage.removeItem('token');
      delete api.defaults.headers.common['Authorization'];
    }
  },

  // 获取指定公司域名下的所有用户
  getUsersByCompanyDomain: async (companyDomain: string): Promise<UserRecord[]> => {
    try {
      const response = await api.get<ApiResponse<UserRecord[]>>(
        `/${companyDomain}/users`
      );
      return response.data.data; // 返回用户列表
    } catch (error) {
      handleApiError(error, '获取用户列表失败');
      return [];
    }
  },

  // chatWithContext: async function* (companyDomain: string, request: ChatRequest): AsyncGenerator<string, void, unknown> {
  //   try {
  //     const response = await fetch(`http://localhost:8000/ws/${companyDomain}/chat`, {
  //       method: 'POST',
  //       headers: {
  //         'Content-Type': 'application/json',
  //         'Authorization': `Bearer ${localStorage.getItem('token') || ''}`
  //       },
  //       body: JSON.stringify(request)
  //     });

  //     if (!response.ok) {
  //       const errorData = await response.json();
  //       handleApiError(new Error(errorData.message), 'Chat request failed');
  //     }

  //     const reader = response.body?.getReader();
  //     const decoder = new TextDecoder();

  //     while (true) {
  //       const { done, value } = await reader?.read() || {};
  //       if (done) break;
  //       const chunk = decoder.decode(value, { stream: true });
  //       yield chunk;
  //     }
  //   } catch (error) {
  //     handleApiError(error, 'Chat request failed');
  //     throw error;
  //   }
  // }
};

// 统一错误处理函数
function handleApiError(error: unknown, defaultMsg: string): Error {
  const message = (error as Error).message || defaultMsg;
  
  // 特殊处理域名验证错误
  if (message.includes('DOMAIN_ERROR')) {
    throw new Error(`DOMAIN_ERROR: ${message}`);
  }
  
  throw new Error(message);
}