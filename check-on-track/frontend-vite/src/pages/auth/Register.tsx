// src/pages/auth/Register.tsx
import { useState, useEffect } from 'react';
import { useParams, useNavigate, Link } from 'react-router-dom';
import { authAPI, type RegisterData } from '../../api/auth';
import { AxiosError } from 'axios';
import { useAuth } from '../../contexts/AuthContext';
import LoadingSpinner from '../../components/common/LoadingSpinner';
import './Login.css';
import styles from './Login.module.css';

// Validation rules
const DOMAIN_REGEX = /^[A-Za-z0-9](?:[A-Za-z0-9-]{1,22}[A-Za-z0-9])?$/;
const USERNAME_REGEX = /^[a-zA-Z0-9_-]{3,20}$/;
const PASSWORD_REGEX = /^(?=.*[A-Za-z])(?=.*\d)[A-Za-z\d]{8,}$/;

function Register() {
  const { companyDomain = '' } = useParams<{ companyDomain?: string }>();
  const [credentials, setCredentials] = useState({
    username: '',
    email: '',
    password: '',
    confirmPassword: '',
  });
  const [isLoading, setIsLoading] = useState(false);
  const [formErrors, setFormErrors] = useState({
    domain: '',
    username: '',
    email: '',
    password: '',
    confirmPassword: '',
  });
  const navigate = useNavigate();
  const { setAuthToken } = useAuth();

  useEffect(() => {
    if (localStorage.getItem('token')) {
      navigate('/dashboard', { replace: true });
    }
  }, [navigate]);

  const validateForm = () => {
    const errors = {
      domain: DOMAIN_REGEX.test(companyDomain) ? '' : `Invalid company domain format: ${companyDomain}`,
      username: USERNAME_REGEX.test(credentials.username)
        ? ''
        : 'Username should be 3-20 characters long and can include letters, numbers, _ or -',
      email: /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(credentials.email)
        ? ''
        : 'Please enter a valid email address',
      password: PASSWORD_REGEX.test(credentials.password)
        ? ''
        : 'Password must be at least 8 characters long and include letters and numbers',
      confirmPassword: credentials.password === credentials.confirmPassword
        ? ''
        : 'Passwords do not match',
    };

    setFormErrors(errors);
    return Object.values(errors).every(error => !error);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();

    if (!validateForm()) return;

    try {
      setIsLoading(true);

      // Construct registration data (excluding confirmPassword field)
      const registerData: RegisterData = {
        username: credentials.username.trim(),
        email: credentials.email.toLowerCase().trim(),
        password: credentials.password.trim(),
        company_name: companyDomain  // Ensure the field name matches exactly
      };

      // Execute registration
      console.log('Sending request:', JSON.stringify(registerData, null, 2)); // Log the payload for debugging
      const response = await authAPI.register(companyDomain, registerData);
      console.log('Received response:', response.data);

      // Automatically login after successful registration
      const { data: { token } } = await authAPI.login(companyDomain, {
        email: registerData.email,
        password: registerData.password,
      });

      setAuthToken(token);
      navigate('/dashboard', { replace: true });
    } catch (error) {
      const axiosError = error as AxiosError<{ message?: string }>;
      const errorMessage = axiosError.response?.data?.message || 'Registration failed, please try again later';

      // Intelligent error prompt
      const errorTarget =
        errorMessage.includes('email') ? 'email' :
        errorMessage.includes('username') ? 'username' : 'password';

      setFormErrors(prev => ({
        ...prev,
        [errorTarget]: errorMessage
      }));
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <div className="auth-container">
      <div className="login-card">
        <h1 className="company-title">{companyDomain}</h1>
        <h2>User Registration</h2>

        {formErrors.domain && (
          <div className="error-banner">{formErrors.domain}</div>
        )}

        <form onSubmit={handleSubmit} noValidate>
          {/* Username input */}
          <div className="form-group">
            <label htmlFor="username">Username</label>
            <input
              id="username"
              type="text"
              autoComplete="username"
              placeholder="Enter 3-20 characters"
              value={credentials.username}
              onChange={e => setCredentials(prev => ({
                ...prev,
                username: e.target.value
              }))}
              disabled={isLoading}
              aria-invalid={!!formErrors.username}
            />
            {formErrors.username && (
              <p className="input-error">{formErrors.username}</p>
            )}
          </div>

          {/* Email input */}
          <div className="form-group">
            <label htmlFor="email">Work Email</label>
            <input
              id="email"
              type="email"
              autoComplete="email"
              placeholder="name@company.com"
              value={credentials.email}
              onChange={e => setCredentials(prev => ({
                ...prev,
                email: e.target.value
              }))}
              disabled={isLoading}
              aria-invalid={!!formErrors.email}
            />
            {formErrors.email && (
              <p className="input-error">{formErrors.email}</p>
            )}
          </div>

          {/* Password input */}
          <div className="form-group">
            <label htmlFor="password">Password</label>
            <input
              id="password"
              type="password"
              placeholder="At least 8 characters with letters and numbers"
              value={credentials.password}
              onChange={e => setCredentials(prev => ({
                ...prev,
                password: e.target.value
              }))}
              disabled={isLoading}
              aria-invalid={!!formErrors.password}
            />
            {formErrors.password && (
              <p className="input-error">{formErrors.password}</p>
            )}
          </div>

          {/* Confirm Password */}
          <div className="form-group">
            <label htmlFor="confirmPassword">Confirm Password</label>
            <input
              id="confirmPassword"
              type="password"
              placeholder="Re-enter your password"
              value={credentials.confirmPassword}
              onChange={e => setCredentials(prev => ({
                ...prev,
                confirmPassword: e.target.value
              }))}
              disabled={isLoading}
              aria-invalid={!!formErrors.confirmPassword}
            />
            {formErrors.confirmPassword && (
              <p className="input-error">{formErrors.confirmPassword}</p>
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
                <span>Registering...</span>
              </div>
            ) : (
              'Register Now'
            )}
          </button>
        </form>

        <div className="auth-footer">
          <span>Already have an account?</span>
          <Link to={`/${companyDomain}/company-login`}>Login Now</Link>
        </div>
      </div>
    </div>
  );
}

export default Register;