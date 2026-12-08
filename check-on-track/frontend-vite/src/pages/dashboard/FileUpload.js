// src/pages/dashboard/Upload.js
import FileUpload from '../../components/files/FileUpload';

function UploadPage() {
  return (
    <div className="dashboard-page">
      <h1>Upload New File</h1>
      <FileUpload 
        onSuccess={() => alert('Upload successful!')}
        onError={(error) => alert(`Failed: ${error}`)}
      />
    </div>
  );
}