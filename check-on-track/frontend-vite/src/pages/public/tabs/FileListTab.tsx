import React, { useState, useEffect, FC, useCallback } from 'react';
import { fileAPI, FileRecord } from '../../../api/files';
import useNotification from '../../../components/hooks/useNotification';
import { List, ListItem, ListItemText, ListItemSecondaryAction, IconButton, Typography, CircularProgress, TextField, Button, MenuItem, Select, Box } from '@mui/material';
import { Delete, Download } from '@mui/icons-material';

interface FileListTabProps {
  companyDomain: string;
}

const FileListTab: FC<FileListTabProps> = ({ companyDomain }) => {
  const { showNotification } = useNotification();
  const [files, setFiles] = useState<FileRecord[]>([]);
  const [loading, setLoading] = useState(false);
  const [searchQuery, setSearchQuery] = useState('');
  const [category, setCategory] = useState('All');
  const [fileToUpload, setFileToUpload] = useState<File | null>(null);

  const fetchFiles = useCallback(async () => {
    try {
      setLoading(true);
      const response = await fileAPI.getFileList(companyDomain);
      setFiles(response.data || []);
    } catch (error: any) {
      console.error('Error fetching files:', error.message);
      showNotification(error.message || 'Failed to fetch files', { type: 'error' });
    } finally {
      setLoading(false);
    }
  }, [companyDomain, showNotification]);

  const handleDelete = async (fileId: string) => {
    try {
      setLoading(true);
      await fileAPI.deleteFile(companyDomain, fileId);
      setFiles((prevFiles) => prevFiles.filter((file) => file.id !== fileId));
      showNotification('File deleted successfully', { type: 'success' });
    } catch (error: any) {
      console.error('Delete error:', error.message);
      showNotification(error.message || 'Failed to delete file', { type: 'error' });
    } finally {
      setLoading(false);
    }
  };

  const handleDownload = async (fileId: string) => {
    try {
      const response = await fileAPI.downloadFile(companyDomain, fileId);
      const url = window.URL.createObjectURL(new Blob([response.data]));
      const link = document.createElement('a');
      link.href = url;
      link.setAttribute('download', 'file'); // Set the file name
      document.body.appendChild(link);
      link.click();
      link.parentNode?.removeChild(link);
      showNotification('File downloaded successfully', { type: 'success' });
    } catch (error: any) {
      console.error('Download error:', error.message);
      showNotification(error.message || 'Failed to download file', { type: 'error' });
    }
  };

  const handleUpload = async () => {
    if (!fileToUpload) {
      showNotification('Please select a file to upload', { type: 'warning' });
      return;
    }
    try {
      setLoading(true);
      const formData = new FormData();
      formData.append('file', fileToUpload);
      await fileAPI.uploadFile(companyDomain, formData);
      showNotification('File uploaded successfully', { type: 'success' });
      fetchFiles(); // Refresh the file list
    } catch (error: any) {
      console.error('Upload error:', error.message);
      showNotification(error.message || 'Failed to upload file', { type: 'error' });
    } finally {
      setLoading(false);
    }
  };

  const filteredFiles = files.filter((file) => {
    const matchesSearch = file.original_name.toLowerCase().includes(searchQuery.toLowerCase());
    const matchesCategory = category === 'All' || file.content_type === category;
    return matchesSearch && matchesCategory;
  });

  useEffect(() => {
    fetchFiles();
  }, [fetchFiles]);

  if (loading) {
    return (
      <Typography variant="body1" sx={{ textAlign: 'center', mt: 3, color: '#333' }}>
        <CircularProgress />
      </Typography>
    );
  }

  return (
    <>
      {/* Search and Category Filters */}
      <Box sx={{ display: 'flex', gap: 2, mb: 3 }}>
        <TextField
          label="Search"
          variant="outlined"
          value={searchQuery}
          onChange={(e) => setSearchQuery(e.target.value)}
          fullWidth
        />
        <Select
          value={category}
          onChange={(e) => setCategory(e.target.value)}
          displayEmpty
          fullWidth
        >
          <MenuItem value="All">All</MenuItem>
          <MenuItem value="image/png">Images</MenuItem>
          <MenuItem value="application/pdf">PDFs</MenuItem>
          <MenuItem value="text/plain">Text Files</MenuItem>
        </Select>
      </Box>

      {/* Upload Section */}
      <Box sx={{ display: 'flex', gap: 2, mb: 3 }}>
        <Button
          variant="contained"
          component="label"
          color="primary"
        >
          Upload File
          <input
            type="file"
            hidden
            onChange={(e) => setFileToUpload(e.target.files?.[0] || null)}
          />
        </Button>
        <Button
          variant="contained"
          color="secondary"
          onClick={handleUpload}
          disabled={!fileToUpload}
        >
          Submit
        </Button>
      </Box>

      {filteredFiles.length > 0 ? (
        <List>
          {filteredFiles.map((file) => (
            <ListItem key={file.id} sx={{ borderBottom: 1, borderColor: 'divider' }}>
              <ListItemText
                primary={file.original_name || 'Unnamed File'}
                secondary={`Size: ${(file.size / 1024).toFixed(1)}KB | Type: ${file.content_type || 'Unknown'}`}
                primaryTypographyProps={{ style: { color: '#333' } }}
                secondaryTypographyProps={{ style: { color: '#666' } }}
              />
              <ListItemSecondaryAction>
                <IconButton edge="end" aria-label="download" onClick={() => handleDownload(file.id)}>
                  <Download sx={{ color: '#333' }} />
                </IconButton>
                <IconButton edge="end" aria-label="delete" onClick={() => handleDelete(file.id)}>
                  <Delete sx={{ color: '#333' }} />
                </IconButton>
              </ListItemSecondaryAction>
            </ListItem>
          ))}
        </List>
      ) : (
        <Typography variant="body1" sx={{ p: 3, color: '#333' }}>
          No files available. Upload your first file!
        </Typography>
      )}
    </>
  );
};

export default FileListTab;
