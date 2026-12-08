// src/pages/Dashboard.tsx
import React, { useState, FC } from 'react';
import { Outlet, useNavigate, useParams } from 'react-router-dom';
import useNotification from '../../components/hooks/useNotification';
import {
  AppBar,
  Box,
  Toolbar,
  IconButton,
  Typography,
  Drawer,
  List,
  ListItem,
  ListItemIcon,
  ListItemText,
  ListItemButton,
} from '@mui/material';
import { Menu, List as ListIcon, Logout, People, Settings, BarChart } from '@mui/icons-material'; // Import additional icons
import FileListTab from './tabs/FileListTab';
import UserListTab from './tabs/UserListTab';
import ChatSettingsTab from './tabs/ChatSettingsTab';
import StatisticsTab from './tabs/StatisticsTab';

const drawerWidth = 240;

const Dashboard: FC = () => {
  const { companyDomain } = useParams<{ companyDomain: string }>();
  const navigate = useNavigate();
  const { showNotification } = useNotification();

  const [drawerOpen, setDrawerOpen] = useState(true);
  const [activeTab, setActiveTab] = useState<'files' | 'users' | 'chat-settings' | 'statistics'>('files');

  const handleLogout = () => {
    localStorage.removeItem('token');
    navigate(`/${companyDomain}/company-login`);
  };

  const getTabTitle = () => {
    switch (activeTab) {
      case 'files':
        return 'File List';
      case 'users':
        return 'User List';
      case 'chat-settings':
        return 'Chat Settings';
      case 'statistics':
        return 'Statistics';
      default:
        return 'Dashboard';
    }
  };

  if (!companyDomain) {
    return (
      <Box sx={{ p: 3, borderRadius: 0 }}>
        <Typography color="error">Missing company domain parameter</Typography>
      </Box>
    );
  }

  return (
    <Box sx={{ display: 'flex', backgroundColor: '#121212', color: '#ffffff', minHeight: '100vh', borderRadius: 0 }}>
      <Drawer
        variant="permanent"
        open={drawerOpen}
        sx={{
          width: drawerOpen ? drawerWidth : 0,
          flexShrink: 0,
          '& .MuiDrawer-paper': {
            width: drawerOpen ? drawerWidth : 0,
            boxSizing: 'border-box',
            backgroundColor: '#1f1f1f',
            color: '#ffffff',
            borderRight: '1px solid #333333',
            borderRadius: 0,
          },
        }}
      >
        <Toolbar sx={{ borderRadius: 0 }}>
          <Typography variant="h6" noWrap component="div" sx={{ textAlign: 'center', width: '100%' }}>
            Dashboard Menu
          </Typography>
        </Toolbar>
        <Box sx={{ overflow: 'auto', borderRadius: 0 }}>
          <List>
            <ListItem disablePadding>
              <ListItemButton
                onClick={() => setActiveTab('files')}
                sx={{
                  '&:hover': { backgroundColor: '#333333' },
                  backgroundColor: activeTab === 'files' ? '#333333' : 'inherit',
                  borderRadius: 0,
                }}
              >
                <ListItemIcon sx={{ color: '#ffffff', borderRadius: 0 }}>
                  <ListIcon /> {/* File List Icon */}
                </ListItemIcon>
                <ListItemText primary="File List" />
              </ListItemButton>
            </ListItem>
            <ListItem disablePadding>
              <ListItemButton
                onClick={() => setActiveTab('users')}
                sx={{
                  '&:hover': { backgroundColor: '#333333' },
                  backgroundColor: activeTab === 'users' ? '#333333' : 'inherit',
                  borderRadius: 0,
                }}
              >
                <ListItemIcon sx={{ color: '#ffffff', borderRadius: 0 }}>
                  <People /> {/* User List Icon */}
                </ListItemIcon>
                <ListItemText primary="User List" />
              </ListItemButton>
            </ListItem>
            <ListItem disablePadding>
              <ListItemButton
                onClick={() => setActiveTab('chat-settings')}
                sx={{
                  '&:hover': { backgroundColor: '#333333' },
                  backgroundColor: activeTab === 'chat-settings' ? '#333333' : 'inherit',
                  borderRadius: 0,
                }}
              >
                <ListItemIcon sx={{ color: '#ffffff', borderRadius: 0 }}>
                  <Settings /> {/* Chat Settings Icon */}
                </ListItemIcon>
                <ListItemText primary="Chat Settings" />
              </ListItemButton>
            </ListItem>
            <ListItem disablePadding>
              <ListItemButton
                onClick={() => setActiveTab('statistics')}
                sx={{
                  '&:hover': { backgroundColor: '#333333' },
                  backgroundColor: activeTab === 'statistics' ? '#333333' : 'inherit',
                  borderRadius: 0,
                }}
              >
                <ListItemIcon sx={{ color: '#ffffff', borderRadius: 0 }}>
                  <BarChart /> {/* Statistics Icon */}
                </ListItemIcon>
                <ListItemText primary="Statistics" />
              </ListItemButton>
            </ListItem>
            <ListItem disablePadding>
              <ListItemButton
                onClick={handleLogout}
                sx={{
                  '&:hover': { backgroundColor: '#333333' },
                  borderRadius: 0,
                }}
              >
                <ListItemIcon sx={{ color: '#ffffff', borderRadius: 0 }}>
                  <Logout /> {/* Logout Icon */}
                </ListItemIcon>
                <ListItemText primary="Logout" />
              </ListItemButton>
            </ListItem>
          </List>
        </Box>
      </Drawer>

      <Box
        component="main"
        sx={{
          flexGrow: 1,
          p: 3,
          backgroundColor: '#F4F6F8', // Light gray background, closer to the design
          minHeight: '100vh',
          borderRadius: 0,
        }}
      >
        <Toolbar sx={{ borderRadius: 0, background: 'transparent', px: 0 }}>
          <Typography variant="h5" noWrap component="div" sx={{ color: '#181818', fontWeight: 700 }}>
            {getTabTitle()}
          </Typography>
        </Toolbar>
        {/* Card-style wrapper for content */}
        <Box
          sx={{
            backgroundColor: '#fff',
            borderRadius: 0,
            boxShadow: 2,
            p: 3,
            mt: 2,
            minHeight: 360, // Adjust height based on page requirements
          }}
        >
          {activeTab === 'files' && <FileListTab companyDomain={companyDomain} />}
          {activeTab === 'users' && <UserListTab companyDomain={companyDomain} />}
          {activeTab === 'chat-settings' && <ChatSettingsTab companyDomain={companyDomain} />}
          {activeTab === 'statistics' && <StatisticsTab />}
          <Outlet />
        </Box>
      </Box>
    </Box>
  );
};

export default Dashboard;