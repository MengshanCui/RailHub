// src/pages/CompanyHomepage.tsx
import React, { useState, useEffect } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { Button, Container, Typography, Box, CircularProgress } from '@mui/material';
import { lazy, Suspense } from 'react';

const ChatWindow = lazy(() => import('../../components/common/ChatWindow'));

interface Company {
  name: string;
  description: string;
  tagline?: string;
}

const CompanyHomepage: React.FC = () => {
  const navigate = useNavigate();
  const { companyDomain } = useParams<{ companyDomain: string }>();
  const [company, setCompany] = useState<Company | null>(null);
  const [loading, setLoading] = useState(true);

  const handleNavigation = (path: string) => {
    navigate(`/${companyDomain}/${path}`);
  };

  useEffect(() => {
    // 模拟获取公司信息的API调用
    const fetchCompanyInfo = async () => {
      try {
        // 假设有一个API可以根据companyDomain获取公司信息
        const response = await fetch(`/api/company/${companyDomain}`);
        const data = await response.json();
        setCompany(data);
      } catch (error) {
        console.error('Failed to fetch company info:', error);
      } finally {
        setLoading(false);
      }
    };

    fetchCompanyInfo();
  }, [companyDomain]);

  if (loading) {
    return (
      <Box sx={{ 
        display: 'flex', 
        justifyContent: 'center', 
        alignItems: 'center', 
        height: '100vh' 
      }}>
        <CircularProgress size={60} />
      </Box>
    );
  }

  return (
    <Container maxWidth="md" sx={{ minHeight: '1920px' }}>
      <Suspense fallback={<div>Loading chat...</div>}>
        <ChatWindow companyContext={companyDomain || ''} />
      </Suspense>

      <Box 
        sx={{ 
          minHeight: '100vh',
          display: 'flex',
          flexDirection: 'column',
          justifyContent: 'center',
          alignItems: 'center',
          textAlign: 'center',
          gap: 3,
          py: 8
        }}
      >
        <Typography 
          variant="h2" 
          component="h1" 
          gutterBottom
          sx={{ 
            fontWeight: 700,
            color: 'primary.main',
            textTransform: 'uppercase'
          }}
        >
          Welcome to {company?.name || companyDomain}
        </Typography>
        
        {company?.tagline && (
          <Typography 
            variant="h5" 
            color="text.secondary"
            sx={{ maxWidth: '600px' }}
          >
            {company.tagline}
          </Typography>
        )}

        <Box sx={{ 
          mt: 4, 
          display: 'flex', 
          gap: 2,
          flexWrap: 'wrap',
          justifyContent: 'center'
        }}>
          <Button
            variant="contained"
            size="large"
            onClick={() => handleNavigation('dashboard')}
            sx={{
              px: 5,
              py: 1.5,
              fontSize: '1.1rem',
              textTransform: 'none',
              borderRadius: 2,
              minWidth: '200px'
            }}
          >
            Company Dashboard
          </Button>

          <Button
            variant="outlined"
            size="large"
            onClick={() => handleNavigation(`company-login`)}
            sx={{
              px: 5,
              py: 1.5,
              fontSize: '1.1rem',
              textTransform: 'none',
              borderRadius: 2,
              minWidth: '200px'
            }}
          >
            Member Login
          </Button>

          <Button
            variant="outlined"
            size="large"
            onClick={() => handleNavigation(`company-register`)}
            sx={{
              px: 5,
              py: 1.5,
              fontSize: '1.1rem',
              textTransform: 'none',
              borderRadius: 2,
              minWidth: '200px'
            }}
          >
            New Registration
          </Button>
        </Box>

        {company?.description && (
          <Box 
            sx={{ 
              mt: 6,
              p: 4,
              bgcolor: 'background.paper',
              borderRadius: 2,
              textAlign: 'left',
              maxWidth: '800px'
            }}
          >
            <Typography variant="h6" gutterBottom>
              About Our Company
            </Typography>
            <Typography variant="body1" color="text.secondary">
              {company.description}
            </Typography>
          </Box>
        )}
      </Box>
    </Container>
  );
};

export default CompanyHomepage;