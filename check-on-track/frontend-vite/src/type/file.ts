// 基础文件记录类型
export interface FileRecord {
    id: string;
    name: string;
    url: string;
    size: number;
    mimeType: string;
    createdAt: Date;
    updatedAt?: Date;
    uploaderId?: string;    // 上传用户ID
    tenantId?: string;   // 可选字段
    metadata?: FileMetadata; 
  }
  
  // 文件元数据类型（根据实际需求扩展）
  export interface FileMetadata {
    originalName?: string;
    encoding?: string;
    securityLevel?: 'public' | 'internal' | 'confidential';
    tags?: string[];
  }
  
  // API 响应结构
  export interface ApiResponse<T> {
    data: T;
    page?: number;
    pageSize?: number;
    total?: number;
  }
  
  // 文件上传响应类型
  export interface FileUploadResponse {
    file: FileRecord;
    signedUrl?: string; // 如果有预签名URL需求
  }
  
  // 文件列表响应类型
  export type FileListResponse = ApiResponse<FileRecord[]>;
  
  // 错误响应类型（与之前定义保持一致）
  export interface ApiErrorResponse {
    detail: string;
    code?: string;
    status_code?: number;
  }