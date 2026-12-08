import { lazy } from 'react'
import { BrowserRouter, Routes, Route } from 'react-router-dom';
import { AuthProvider } from './contexts/AuthContext';
import { NotificationProvider } from './contexts/NotificationContext/index.tsx'; // Import NotificationProvider

// 在项目入口文件导入
import './styles/base.css';
import './styles/variables.css';

// 使用懒加载提升HMR效果
const Homepage = lazy(() => import('./pages/public/Homepage.tsx'))
const CompanyLogin = lazy(() => import('./pages/auth/Login.tsx'))
const CompanyRegister = lazy(() => import('./pages/auth/Register.tsx'))
const Dashboard = lazy(() => import('./pages/public/Dashboard.tsx'))
const NotFound = lazy(() => import('./pages/public/NotFoundPage.tsx'))
const Chatpage = lazy(() => import('./pages/public/Chatpage'))
const Supportpage = lazy(() => import('./pages/public/Supportpage'))
const Chatpagetest = lazy(() => import('./pages/public/Chatpagetest'))
const CompanyHomepage = lazy(() => import('./pages/public/CompanyHomepage.tsx'))

function App() {
  return (
    <BrowserRouter>
      <NotificationProvider> {/* Wrap the app with NotificationProvider */}
        <AuthProvider>
          <Routes>
            
            <Route path="/" element={<Homepage />} />
            {/* 主路径参数路由 */}
            <Route path="/:companyDomain">
              {/* 默认子路由（index匹配父级路径） */}
              
              {/* 子路径使用相对路径（去掉前导斜杠） */}
              <Route index element={<CompanyHomepage />} />
              <Route path="company-login" element={<CompanyLogin />} />
              <Route path="company-register" element={<CompanyRegister />} />
              <Route path="dashboard/*" element={<Dashboard />} />
              <Route path="chatpage" element={<Chatpage />} />
              <Route path="chatpagetest" element={<Chatpagetest />} />
              <Route path="supportpage" element={<Supportpage />} />
            </Route>

            {/* 兜底404处理 */}
            <Route path="*" element={<NotFound />} />
          </Routes>
        </AuthProvider>
      </NotificationProvider>
    </BrowserRouter>
  );
}
export default App