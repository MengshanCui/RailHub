export const checkAuth = async () => {
  // 示例：带过期时间检查的验证逻辑
  const token = localStorage.getItem('token');
  
  if (!token) return false;
  
  // 假设需要验证 token 有效性
  try {
    const response = await fetch('/api/verify-token', {
      headers: { Authorization: `Bearer ${token}` }
    });
    
    return response.ok;
  } catch (err) {
    console.error('Token verification failed:', err);
    return false;
  }
};