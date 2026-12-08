// src/api/files.ts
import axios from './axiosConfig';
import type { AxiosError, AxiosRequestConfig } from 'axios'; // 增加类型导入

// ==================== 类型定义 ====================
export interface FileMetadata {
  originalName?: string;
  encoding?: string;
  securityLevel?: 'public' | 'internal' | 'confidential';
  tags?: string[];
}

export type FileListResponse = FileRecord[]; // The API returns an array of files directly

export interface FileRecord {
  id: string;
  original_name: string;
  size: number;
  mimeType: string;
  upload_time: string;
  content_type: string;
}

export interface ApiResponse<T> {
  data: T;
  page?: number;
  pageSize?: number;
  total?: number;
}

export interface FileUploadResponse {
  file: FileRecord;
  signedUrl?: string;
}

export interface ApiErrorResponse {
  detail: string;
  code?: string;
  status_code?: number;
}

// 添加请求配置类型
interface FileApiRequestConfig extends AxiosRequestConfig {
  signal?: AbortSignal;
}

// ==================== 错误处理 ====================
interface ApiError extends Error {
  code?: string;
  status?: number;
  raw?: unknown;
}

const handleApiError = (error: AxiosError<ApiErrorResponse>): never => {
  const message = error.response?.data?.detail || 'Request failed. Please check your network or permissions';
  const status = error.response?.status;

  const apiError: ApiError = new Error(message);
  apiError.code = error.code || error.response?.data?.code;
  apiError.status = status || error.response?.data?.status_code;
  apiError.raw = error.response?.data;

  throw apiError;
};

// ==================== API 实现 ====================
export const fileAPI = {
  getFileList: (companyDomain: string, options?: { signal?: AbortSignal }) =>
    axios.get<FileListResponse>(`/${companyDomain}/files`, options),

  /**
   * 上传文件（修正参数处理）
   */
  uploadFile: async (
    file: File, // ✅ 移除 companyDomain 参数
    companyDomain: string,
    config?: FileApiRequestConfig
  ): Promise<FileRecord> => {
    const formData = new FormData();
    formData.append('file', file); // ✅ 字段名必须与后端一致

    try {
      for (const [key, value] of formData.entries()) {
        console.log(`${key}:`, value);
      }
      const response = await axios.post(
        `/${companyDomain}/files/upload`,
        formData,
        {
          ...config,
          headers: {
            'Content-Type': 'multipart/form-data',
            Authorization: `Bearer ${localStorage.getItem('token')}`, // ✅ 必须添加认证
            ...config?.headers, // 保留自定义头
          },
        }
      );
      return response.data.file;
    } catch (error) {
      return handleApiError(error as AxiosError<ApiErrorResponse>);
    }
  },

  /**
   * 搜索文件（增加配置支持）
   */
  searchFiles: async (
    companyDomain: string,
    keywords: string,
    config?: FileApiRequestConfig // 新增配置参数
  ): Promise<FileListResponse> => {
    try {
      const response = await axios.get<FileListResponse>(
        `/${companyDomain}/files/search`,
        {
          ...config, // 支持 signal
          params: {
            q: keywords,
            ...(config?.params || {}),
          },
        }
      );
      return response.data;
    } catch (error) {
      handleApiError(error as AxiosError<ApiErrorResponse>);
      throw error;
    }
  },

  /**
   * 删除文件（添加公司域名参数）
   * @param companyDomain 公司域名
   * @param fileId 文件ID
   */
  deleteFile: async (companyDomain: string, fileId: string): Promise<void> => {
    try {
      await axios.delete(`/${companyDomain}/files/${fileId}`);
    } catch (error) {
      return handleApiError(error as AxiosError<ApiErrorResponse>);
    }
  },

  /**
   * 下载文件（添加公司域名参数）
   * @param companyDomain 公司域名
   * @param fileId 文件ID
   */
  downloadFile: async (companyDomain: string, fileId: string): Promise<Blob> => {
    try {
      const response = await axios.get<Blob>(
        `/${companyDomain}/files/${fileId}/download`,
        { responseType: 'blob' }
      );
      return response.data;
    } catch (error) {
      return handleApiError(error as AxiosError<ApiErrorResponse>);
    }
  },
};