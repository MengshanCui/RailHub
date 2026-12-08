// src/components/common/ErrorPage/index.tsx
import { useRouteError, isRouteErrorResponse, useNavigate } from 'react-router-dom';
import Button from '../../../components/common/Button'; // 假设有通用按钮组件

interface ErrorPageProps {
  resetError?: () => void;
}

const ErrorPage: React.FC<ErrorPageProps> = ({ resetError }) => {
  const error = useRouteError();
  const navigate = useNavigate();
  
  // 类型安全的错误信息解析
  const getErrorMessage = () => {
    if (isRouteErrorResponse(error)) {
      return error.statusText || error.data?.message;
    }
    
    if (error instanceof Error) {
      return error.message;
    }
    
    if (typeof error === 'string') {
      return error;
    }
    
    return '未知错误发生';
  };

  const getErrorCode = () => {
    if (isRouteErrorResponse(error)) {
      return error.status;
    }
    return 500;
  };

  const handleReset = () => {
    if (resetError) {
      resetError();
    } else {
      navigate('/', { replace: true });
    }
  };

  return (
    <div className="error-page">
      <h1 className="error-code">{getErrorCode()}</h1>
      <h2 className="error-message">{getErrorMessage()}</h2>
      
      <div className="action-buttons">
        <Button 
          variant="primary" 
          onClick={handleReset}
        >
          返回首页
        </Button>
        
        <Button 
          variant="secondary"
          onClick={() => window.location.reload()}
        >
          重新加载
        </Button>
      </div>
    </div>
  );
};

export default ErrorPage;