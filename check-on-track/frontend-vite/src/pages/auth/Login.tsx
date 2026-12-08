// src/pages/auth/Login.tsx
import { useState, useEffect } from 'react';
import { useParams, useNavigate, Link } from 'react-router-dom';
import { authAPI, type LoginCredentials } from '../../api/auth';
import { AxiosError } from 'axios';
import { useAuth } from '../../contexts/AuthContext'; // Recommended to use Context API
import LoadingSpinner from '../../components/common/LoadingSpinner';
import './Login.css'; // Separate stylesheet
import styles from './Login.module.css';

// Company domain validation regex
const DOMAIN_REGEX = /^[A-Za-z0-9](?:[A-Za-z0-9-]{1,22}[A-Za-z0-9])?$/;

// Define backend error response type
interface ValidationError {
  loc: string[];
  msg: string;
  type: string;
}

interface ErrorResponse {
  detail?: string | ValidationError[];
}

function Login() {
  const { companyDomain = '' } = useParams<{ companyDomain?: string }>();
  const [credentials, setCredentials] = useState<LoginCredentials>({
    email: '',
    password: '',
    company_domain: companyDomain // Add company domain
  });
  const [isLoading, setIsLoading] = useState(false);
  const [formErrors, setFormErrors] = useState({
    domain: '',
    email: '',
    password: '',
  });
  const navigate = useNavigate();
  const { setAuthToken } = useAuth();

  const { setUsername } = useAuth();

  useEffect(() => {
    if (localStorage.getItem('token')) {
      navigate(`/${companyDomain}/dashboard`, { replace: true });
    }
  }, [navigate, companyDomain]);

  const validateForm = () => {
    const newErrors = {
      domain: DOMAIN_REGEX.test(companyDomain) ? '' : 'Invalid company domain format',
      email: /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(credentials.email)
        ? ''
        : 'Please enter a valid email address',
      password: credentials.password.length >= 8 
        ? ''
        : 'Password must be at least 8 characters',
    };

    setFormErrors(newErrors);
    return Object.values(newErrors).every(error => !error);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    
    if (!validateForm()) return;

    try {
      setIsLoading(true);
      
      // Modify request parameters, add company_domain
      const response = await authAPI.login(companyDomain, credentials);
      
      const { token, username } = response.data;
      setAuthToken(token);
      setUsername(username);
      navigate(`/${companyDomain}/dashboard`, { replace: true });
    } catch (error) {
      const axiosError = error as AxiosError<ErrorResponse>;
      const responseData = axiosError.response?.data;
      
      console.error('Login error response:', responseData);

      // Reset error state
      setFormErrors({
        domain: '',
        email: '',
        password: '',
      });

      // Handle validation errors
      if (Array.isArray(responseData?.detail)) {
        responseData.detail.forEach((err: ValidationError) => {
          const field = err.loc[err.loc.length - 1];
          if (field in formErrors) {
            setFormErrors(prev => ({
              ...prev,
              [field]: err.msg
            }));
          }
        });
      } else {
        // Handle general errors
        const errorMessage = responseData?.detail || 'Login failed, please try again later';
        setFormErrors(prev => ({
          ...prev,
          password: typeof errorMessage === 'string' ? errorMessage : 'Invalid credentials'
        }));
      }
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <div className="auth-container">
      <div className="login-card">
        <h1 className="company-title">{companyDomain}</h1>
        <h2>User Login</h2>
        
        {formErrors.domain && (
          <div className="error-banner">{formErrors.domain}</div>
        )}

        <form onSubmit={handleSubmit} noValidate>
          <div className="form-group">
            <label htmlFor="email">Work Email</label>
            <input
              id="email"
              type="email"
              autoComplete="username"
              placeholder="name@company.com"
              value={credentials.email}
              onChange={e => setCredentials(prev => ({
                ...prev,
                email: e.target.value.toLowerCase().trim()
              }))}
              disabled={isLoading}
              aria-invalid={!!formErrors.email}
            />
            {formErrors.email && (
              <p className="input-error">{formErrors.email}</p>
            )}
          </div>

          <div className="form-group">
            <label htmlFor="password">Password</label>
            <input
              id="password"
              type="password"
              autoComplete="current-password"
              placeholder="••••••••"
              value={credentials.password}
              onChange={e => setCredentials(prev => ({
                ...prev,
                password: e.target.value.trim()
              }))}
              disabled={isLoading}
              aria-invalid={!!formErrors.password}
            />
            {formErrors.password && (
              <p className="input-error">{formErrors.password}</p>
            )}
          </div>

          <button 
            type="submit" 
            disabled={isLoading}
            className="login-button"
          >
            {isLoading ? (
              <div className="button-loading">
                <LoadingSpinner size={20} color="#fff" />
                <span>Logging in...</span>
              </div>
            ) : (
              'Login Now'
            )}
          </button>
        </form>

        <div className="auth-footer">
          <Link to="/forgot-password">Forgot Password?</Link>
          <span>Don't have an account?</span>
          <Link to={`/${companyDomain}/company-register`}>Register Now</Link>
        </div>
      </div>
    </div>
  );
}

export default Login;