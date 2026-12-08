// src/components/common/NotFoundPage.tsx
import { useNavigate } from 'react-router-dom';

import { Button, Container, Typography, Box } from '@mui/material';

const NotFoundPage = () => {
  const navigate = useNavigate();

  return (
    <div className="not-found-page">
      <h1>404</h1>
      <p>The page you are looking for does not exist.</p>
      <Button onClick={() => navigate(-1)}>Go Back</Button>
      <Button onClick={() => navigate('/')}>Go to Homepage</Button>
    </div>
  );
};

export default NotFoundPage;