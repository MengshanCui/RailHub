import React, { useState, useEffect, FC, useCallback } from 'react';
import { authAPI, UserRecord } from '../../../api/auth';
import useNotification from '../../../components/hooks/useNotification';
import { List, ListItem, ListItemText, Typography, CircularProgress, TextField, Select, MenuItem, Box, Button, Dialog, DialogTitle, DialogContent, DialogActions } from '@mui/material';

interface UserListTabProps {
  companyDomain: string;
}

const UserListTab: FC<UserListTabProps> = ({ companyDomain }) => {
  const { showNotification } = useNotification();
  const [users, setUsers] = useState<UserRecord[]>([]);
  const [loading, setLoading] = useState(false);
  const [searchQuery, setSearchQuery] = useState('');
  const [roleFilter, setRoleFilter] = useState('All');
  const [selectedUser, setSelectedUser] = useState<UserRecord | null>(null);
  const [editMode, setEditMode] = useState(false);

  const fetchUsers = useCallback(async () => {
    try {
      setLoading(true);
      const response = await authAPI.getUsersByCompanyDomain(companyDomain);
      setUsers(response || []);
    } catch (error: any) {
      console.error('Error fetching users:', error.message);
      showNotification(error.message || 'Failed to fetch users', { type: 'error' });
    } finally {
      setLoading(false);
    }
  }, [companyDomain, showNotification]);

  const handleDelete = async (userId: string) => {
    try {
      setLoading(true);
      await authAPI.deleteUser(companyDomain, userId);
      setUsers((prevUsers) => prevUsers.filter((user) => user.id !== userId));
      showNotification('User deleted successfully', { type: 'success' });
    } catch (error: any) {
      console.error('Delete error:', error.message);
      showNotification(error.message || 'Failed to delete user', { type: 'error' });
    } finally {
      setLoading(false);
    }
  };

  const handleEdit = async () => {
    if (!selectedUser) return;
    try {
      setLoading(true);
      await authAPI.updateUser(companyDomain, selectedUser.id, selectedUser);
      setUsers((prevUsers) =>
        prevUsers.map((user) => (user.id === selectedUser.id ? selectedUser : user))
      );
      showNotification('User updated successfully', { type: 'success' });
      setEditMode(false);
      setSelectedUser(null);
    } catch (error: any) {
      console.error('Edit error:', error.message);
      showNotification(error.message || 'Failed to update user', { type: 'error' });
    } finally {
      setLoading(false);
    }
  };

  const filteredUsers = users.filter((user) => {
    const matchesSearch = user.username.toLowerCase().includes(searchQuery.toLowerCase());
    const matchesRole = roleFilter === 'All' || user.role === roleFilter;
    return matchesSearch && matchesRole;
  });

  useEffect(() => {
    fetchUsers();
  }, [fetchUsers]);

  if (loading) {
    return (
      <Typography variant="body1" sx={{ textAlign: 'center', mt: 3 }}>
        <CircularProgress />
      </Typography>
    );
  }

  return (
    <>
      {/* Search and Role Filters */}
      <Box sx={{ display: 'flex', gap: 2, mb: 3 }}>
        <TextField
          label="Search"
          variant="outlined"
          value={searchQuery}
          onChange={(e) => setSearchQuery(e.target.value)}
          fullWidth
        />
        <Select
          value={roleFilter}
          onChange={(e) => setRoleFilter(e.target.value)}
          displayEmpty
          fullWidth
        >
          <MenuItem value="All">All Roles</MenuItem>
          <MenuItem value="Admin">Admin</MenuItem>
          <MenuItem value="User">User</MenuItem>
          <MenuItem value="Guest">Guest</MenuItem>
        </Select>
      </Box>

      {filteredUsers.length > 0 ? (
        <List>
          {filteredUsers.map((user) => (
            <ListItem key={user.id} sx={{ borderBottom: 1, borderColor: 'divider' }}>
              <ListItemText
                primary={user.username || 'Unnamed User'}
                secondary={`Email: ${user.email || 'N/A'} | Role: ${user.role || 'N/A'}`}
                primaryTypographyProps={{ style: { color: '#333' } }}
                secondaryTypographyProps={{ style: { color: '#666' } }}
              />
              <Box sx={{ display: 'flex', gap: 1 }}>
                <Button
                  variant="outlined"
                  size="small"
                  onClick={() => {
                    setSelectedUser(user);
                    setEditMode(false);
                  }}
                >
                  View
                </Button>
                <Button
                  variant="contained"
                  size="small"
                  onClick={() => {
                    setSelectedUser(user);
                    setEditMode(true);
                  }}
                >
                  Edit
                </Button>
                <Button
                  variant="contained"
                  color="error"
                  size="small"
                  onClick={() => handleDelete(user.id)}
                >
                  Delete
                </Button>
              </Box>
            </ListItem>
          ))}
        </List>
      ) : (
        <Typography variant="body1" sx={{ p: 3 }}>
          No users available.
        </Typography>
      )}

      {/* User Details Dialog */}
      <Dialog open={!!selectedUser} onClose={() => setSelectedUser(null)} fullWidth maxWidth="sm">
        <DialogTitle>{editMode ? 'Edit User' : 'User Details'}</DialogTitle>
        <DialogContent>
          {selectedUser && (
            <>
              <TextField
                label="Username"
                value={selectedUser.username}
                onChange={(e) =>
                  setSelectedUser((prev) => prev && { ...prev, username: e.target.value })
                }
                fullWidth
                margin="normal"
                disabled={!editMode}
              />
              <TextField
                label="Email"
                value={selectedUser.email}
                onChange={(e) =>
                  setSelectedUser((prev) => prev && { ...prev, email: e.target.value })
                }
                fullWidth
                margin="normal"
                disabled={!editMode}
              />
              <Select
                value={selectedUser.role}
                onChange={(e) =>
                  setSelectedUser((prev) => prev && { ...prev, role: e.target.value })
                }
                fullWidth
                margin="normal"
                disabled={!editMode}
              >
                <MenuItem value="Admin">Admin</MenuItem>
                <MenuItem value="User">User</MenuItem>
                <MenuItem value="Guest">Guest</MenuItem>
              </Select>
            </>
          )}
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setSelectedUser(null)}>Close</Button>
          {editMode && <Button onClick={handleEdit} variant="contained">Save</Button>}
        </DialogActions>
      </Dialog>
    </>
  );
};

export default UserListTab;
