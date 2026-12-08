// src/pages/dashboard/FileList.js
import React, { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { 
  Table, 
  TableBody, 
  TableCell, 
  TableContainer, 
  TableHead, 
  TableRow, 
  Paper, 
  IconButton,
  CircularProgress,
  Typography,
  Button
} from '@mui/material';
import { 
  Delete as DeleteIcon, 
  Download as DownloadIcon,
  Refresh as RefreshIcon
} from '@mui/icons-material';
import { fileAPI } from '../../api/files';
import FilePreviewModal from '../../components/files/FilePreviewModal';
import useNotification from '../../hooks/useNotification';
import formatFileSize from '../../utils/formatFileSize';
import styles from './FileList.module.css';

function FileList() {
  const [files, setFiles] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [previewFile, setPreviewFile] = useState(null);
  const { showNotification } = useNotification();
  const navigate = useNavigate();

  const fetchFiles = async () => {
    try {
      setLoading(true);
      const data = await fileAPI.getFileList();
      setFiles(data);
      setError(null);
    } catch (error) {
      setError(error.message);
      showNotification('Failed to fetch file list', 'error');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchFiles();
  }, []);

  const handleDelete = async (fileId) => {
    try {
      await fileAPI.deleteFile(fileId);
      setFiles(files.filter(file => file.id !== fileId));
      showNotification('File deleted successfully', 'success');
    } catch (error) {
      showNotification('Failed to delete file: ' + error.message, 'error');
    }
  };

  const handleDownload = async (fileId, filename) => {
    try {
      const blob = await fileAPI.downloadFile(fileId);
      const url = window.URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.setAttribute('download', filename);
      document.body.appendChild(link);
      link.click();
      link.remove();
    } catch (error) {
      showNotification('Failed to download file: ' + error.message, 'error');
    }
  };

  if (loading) {
    return (
      <div className={styles.loadingContainer}>
        <CircularProgress />
        <Typography variant="body1" className={styles.loadingText}>
          Loading file list...
        </Typography>
      </div>
    );
  }

  if (error) {
    return (
      <div className={styles.errorContainer}>
        <Typography color="error" variant="h6">
          {error}
        </Typography>
        <Button
          variant="contained"
          color="primary"
          startIcon={<RefreshIcon />}
          onClick={fetchFiles}
          className={styles.retryButton}
        >
          Retry
        </Button>
      </div>
    );
  }

  return (
    <div className={styles.container}>
      <div className={styles.header}>
        <Typography variant="h4" component="h1">
          Knowledge Base Files
        </Typography>
        <Button
          variant="contained"
          color="primary"
          onClick={() => navigate('/upload')}
          className={styles.uploadButton}
        >
          Upload New File
        </Button>
      </div>

      <TableContainer component={Paper} className={styles.tableContainer}>
        <Table>
          <TableHead>
            <TableRow>
              <TableCell>Filename</TableCell>
              <TableCell align="center">Type</TableCell>
              <TableCell align="right">Size</TableCell>
              <TableCell align="center">Upload Time</TableCell>
              <TableCell align="center">Actions</TableCell>
            </TableRow>
          </TableHead>
          <TableBody>
            {files.map((file) => (
              <TableRow key={file.id}>
                <TableCell>
                  <Button 
                    onClick={() => setPreviewFile(file)}
                    className={styles.fileName}
                  >
                    {file.original_filename}
                  </Button>
                </TableCell>
                <TableCell align="center">
                  <span className={styles.fileType}>
                    {file.file_ext.toUpperCase()}
                  </span>
                </TableCell>
                <TableCell align="right">
                  {formatFileSize(file.file_size)}
                </TableCell>
                <TableCell align="center">
                  {new Date(file.upload_time).toLocaleDateString()}
                </TableCell>
                <TableCell align="center">
                  <IconButton
                    aria-label="Download"
                    onClick={() => handleDownload(file.id, file.original_filename)}
                  >
                    <DownloadIcon color="primary" />
                  </IconButton>
                  <IconButton
                    aria-label="Delete"
                    onClick={() => handleDelete(file.id)}
                  >
                    <DeleteIcon color="error" />
                  </IconButton>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>

        {files.length === 0 && (
          <div className={styles.emptyState}>
            <Typography variant="body1">
              No files available. Click the button above to upload the first file.
            </Typography>
          </div>
        )}
      </TableContainer>

      <FilePreviewModal
        open={!!previewFile}
        file={previewFile}
        onClose={() => setPreviewFile(null)}
      />
    </div>
  );
}

export default FileList;