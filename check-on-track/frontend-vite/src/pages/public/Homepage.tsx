// src/pages/HomePage.tsx
import React from 'react';
import { useNavigate } from 'react-router-dom';
import { Button, Container, Typography, Box } from '@mui/material';
import { lazy, Suspense } from 'react'


const ChatWindow = lazy(() => import('../../components/common/ChatWindow'));

const HomePage: React.FC = () => {
  const navigate = useNavigate();

  const handleNavigation = (path: string) => {
    navigate(path);
  };

  return (
    <Container maxWidth="md">
      <Suspense fallback={<div>Loading...</div>}>
        <ChatWindow companyContext={'Rutgers-test'} />
      </Suspense>
      <Box 
        sx={{ 
          minHeight: '100vh',
          display: 'flex',
          flexDirection: 'column',
          justifyContent: 'center',
          alignItems: 'center',
          textAlign: 'center',
          gap: 3
        }}
      >
        <Typography variant="h2" component="h1" gutterBottom>
          Welcome to Our Platform
        </Typography>
        
        <Typography variant="h5" color="text.secondary">
          Discover amazing features and services
        </Typography>

        <Box sx={{ mt: 4, display: 'flex', gap: 2 }}>
          <Button
            variant="contained"
            size="large"
            onClick={() => handleNavigation('/dashboard')}
            sx={{
              px: 5,
              py: 1.5,
              fontSize: '1.1rem',
              textTransform: 'none',
              borderRadius: 2
            }}
          >
            Go to Dashboard
          </Button>

          <Button variant="outlined" size="large" href={import.meta.env.VITE_RAILHUB_HARNESS_URL || "http://127.0.0.1:4000/harness"}>
            Coding Agent Harness
          </Button>

          <Button
            variant="outlined"
            size="large"
            onClick={() => handleNavigation('/about')}
            sx={{
              px: 5,
              py: 1.5,
              fontSize: '1.1rem',
              textTransform: 'none',
              borderRadius: 2
            }}
          >
            Learn More
          </Button>

          
          <Button
            variant="outlined"
            size="large"
            onClick={() => handleNavigation('/Rutgers-test')}
            sx={{
              px: 5,
              py: 1.5,
              fontSize: '1.1rem',
              textTransform: 'none',
              borderRadius: 2
            }}
          >
            Rutgers Test
          </Button>
        </Box>
      </Box>
    </Container>
  );
};

export default HomePage;