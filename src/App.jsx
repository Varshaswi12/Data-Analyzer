import React, { useState, useEffect, useRef } from 'react';
import {
  FileText,
  Clock,
  Library,
  Plus,
  CheckCircle2,
  AlertCircle,
  X,
<<<<<<< Updated upstream
  Sparkles,
=======
  File,
  Layers,
>>>>>>> Stashed changes
  Trash2,
  Download,
  Database,
  RefreshCw,
  Loader2,
  HardDrive
} from 'lucide-react';

// List of allowed document and dataset extensions
const ALLOWED_EXTENSIONS = [
  // Document formats
  'pdf', 'doc', 'docx', 'txt', 'md', 'rtf', 'odt',
  // Notebook & Code
  'ipynb', 'py', 'r',
  // Dataset formats
  'csv', 'tsv', 'xlsx', 'xls', 'json', 'parquet', 'xml'
];

// Explicitly forbidden extensions to give specific feedback
const DISALLOWED_MEDIA_EXTENSIONS = [
  'jpg', 'jpeg', 'png', 'gif', 'bmp', 'webp', 'svg', 'tiff', 'ico',
  'mp4', 'mkv', 'mov', 'avi', 'wmv', 'flv', 'webm',
  'mp3', 'wav', 'aac', 'flac', 'ogg',
  'exe', 'dmg', 'bat', 'sh', 'zip', 'rar', 'tar', '7z'
];

export default function App() {
  const [recentFiles, setRecentFiles] = useState([]);
  const [uploadedFiles, setUploadedFiles] = useState([]);
  const [isLoading, setIsLoading] = useState(true);
  const [isUploading, setIsUploading] = useState(false);
  const [isDragging, setIsDragging] = useState(false);
  const [errorMessage, setErrorMessage] = useState(null);
  const [successMessage, setSuccessMessage] = useState(null);
  const [isShaking, setIsShaking] = useState(false);
  const [activeTab, setActiveTab] = useState('recent');
  const [searchQuery, setSearchQuery] = useState('');
  const [dbStatus, setDbStatus] = useState({
    connected: false,
    checking: true,
    name: '',
    host: ''
  });

  const fileInputRef = useRef(null);

  // Helper to extract file extension
  const getFileExtension = (filename) => {
    return filename.slice((filename.lastIndexOf('.') - 1 >>> 0) + 2).toLowerCase();
  };

  // Helper to format file size
  const formatFileSize = (bytes) => {
    if (!bytes || bytes === 0) return '0 Bytes';
    const k = 1024;
    const sizes = ['Bytes', 'KB', 'MB', 'GB'];
    const i = Math.floor(Math.log(bytes) / Math.log(k));
    return parseFloat((bytes / Math.pow(k, i)).toFixed(1)) + ' ' + sizes[i];
  };

  // Fetch health and database status
  const checkHealth = async () => {
    try {
      const res = await fetch('/api/health');
      if (res.ok) {
        const data = await res.json();
        setDbStatus({
          connected: Boolean(data.database?.connected),
          checking: false,
          name: data.database?.name || '',
          host: data.database?.host || '',
          isAtlas: Boolean(data.database?.isAtlas)
        });
      } else {
        setDbStatus({ connected: false, checking: false, name: '', host: '', isAtlas: false });
      }
    } catch {
      setDbStatus({ connected: false, checking: false, name: '', host: '', isAtlas: false });
    }
  };

  // Fetch saved files from MongoDB
  const fetchFiles = async () => {
    try {
      setIsLoading(true);
      const res = await fetch('/api/files');
      if (res.ok) {
        const data = await res.json();
        if (data.success && Array.isArray(data.files)) {
          setUploadedFiles(data.files);
          setRecentFiles(data.files.slice(0, 10));
        }
      }
    } catch (err) {
      console.error('Failed to load files from database:', err);
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    checkHealth();
    fetchFiles();
  }, []);

  // File Validation & MongoDB Upload
  const validateAndProcessFiles = async (files) => {
    if (!files || files.length === 0) return;

    let rejectedFiles = [];
    let acceptedFiles = [];

    Array.from(files).forEach((file) => {
      const ext = getFileExtension(file.name);
      if (ALLOWED_EXTENSIONS.includes(ext)) {
        acceptedFiles.push(file);
      } else {
        rejectedFiles.push(file.name);
      }
    });

    if (rejectedFiles.length > 0) {
      // Trigger error and shake animation
      setIsShaking(true);
      setTimeout(() => setIsShaking(false), 500);

      setErrorMessage(
        `Invalid input: Enter only document or dataset files (PDF, DOC, DOCX, IPYNB, CSV, TXT, MD, etc.). Images, videos, and unsupported formats are not allowed.`
      );
      setSuccessMessage(null);
    }

    if (acceptedFiles.length > 0) {
      try {
        setIsUploading(true);
        const formData = new FormData();
        acceptedFiles.forEach((file) => {
          formData.append('files', file);
        });

        const res = await fetch('/api/files/upload', {
          method: 'POST',
          body: formData
        });

        const result = await res.json();

        if (res.ok && result.success) {
          setSuccessMessage(
            `Successfully uploaded ${result.files.length} file${
              result.files.length > 1 ? 's' : ''
            } and saved to MongoDB!`
          );
          if (rejectedFiles.length === 0) {
            setErrorMessage(null);
          }
          // Refresh data from MongoDB
          await fetchFiles();
          await checkHealth();
        } else {
          setErrorMessage(result.message || 'Failed to save files to MongoDB.');
        }
      } catch (err) {
        console.error('Upload error:', err);
        setErrorMessage(`Server connection error: Unable to reach MongoDB API backend.`);
      } finally {
        setIsUploading(false);
      }
    }
  };

  // Drag and drop handlers
  const handleDragOver = (e) => {
    e.preventDefault();
    e.stopPropagation();
    setIsDragging(true);
  };

  const handleDragLeave = (e) => {
    e.preventDefault();
    e.stopPropagation();
    setIsDragging(false);
  };

  const handleDrop = (e) => {
    e.preventDefault();
    e.stopPropagation();
    setIsDragging(false);

    const droppedFiles = e.dataTransfer.files;
    if (droppedFiles && droppedFiles.length > 0) {
      validateAndProcessFiles(droppedFiles);
    }
  };

  const handleFileInputChange = (e) => {
    if (e.target.files && e.target.files.length > 0) {
      validateAndProcessFiles(e.target.files);
      e.target.value = ''; // Reset input to allow re-selection
    }
  };

  const triggerBrowse = () => {
    if (fileInputRef.current) {
      fileInputRef.current.click();
    }
  };

  // Delete single file from MongoDB
  const handleDeleteFile = async (id, name) => {
    try {
      const res = await fetch(`/api/files/${id}`, {
        method: 'DELETE'
      });
      const data = await res.json();
      if (res.ok && data.success) {
        setUploadedFiles((prev) => prev.filter((f) => f.id !== id));
        setRecentFiles((prev) => prev.filter((f) => f.id !== id));
        setSuccessMessage(`File "${name}" removed from MongoDB.`);
      } else {
        setErrorMessage(data.message || 'Failed to delete file from database.');
      }
    } catch {
      setErrorMessage('Failed to connect to database to delete file.');
    }
  };

  // Clear all files from MongoDB
  const handleClearAll = async () => {
    if (uploadedFiles.length === 0) return;
    if (!window.confirm('Are you sure you want to delete all saved files from MongoDB?')) return;

    try {
      const res = await fetch('/api/files', {
        method: 'DELETE'
      });
      const data = await res.json();
      if (res.ok && data.success) {
        setUploadedFiles([]);
        setRecentFiles([]);
        setSuccessMessage('All files deleted from MongoDB.');
      } else {
        setErrorMessage(data.message || 'Failed to clear files.');
      }
    } catch {
      setErrorMessage('Failed to connect to database to clear files.');
    }
  };

  // Download file from MongoDB
  const handleDownload = (id) => {
    window.open(`/api/files/${id}/download`, '_blank');
  };

  // Helper to render file icon by type
  const renderFileIcon = (type) => {
    const ext = (type || '').toLowerCase();
    if (ext === 'pdf') {
      return (
        <span className="w-5 h-5 flex items-center justify-center bg-red-500 text-white rounded text-[9px] font-bold tracking-tighter shadow-xs">
          PDF
        </span>
      );
    }
    if (ext === 'ipynb' || ext === 'py' || ext === 'r') {
      return (
        <span className="w-5 h-5 flex items-center justify-center text-emerald-600 font-bold text-xs">
          &lt;/&gt;
        </span>
      );
    }
    if (ext === 'doc' || ext === 'docx') {
      return (
        <span className="w-5 h-5 flex items-center justify-center bg-blue-500 text-white rounded text-[8px] font-bold tracking-tighter shadow-xs">
          DOC
        </span>
      );
    }
    if (ext === 'csv' || ext === 'xlsx' || ext === 'xls') {
      return (
        <span className="w-5 h-5 flex items-center justify-center bg-emerald-600 text-white rounded text-[8px] font-bold tracking-tighter shadow-xs">
          XLS
        </span>
      );
    }
    if (ext === 'json') {
      return (
        <span className="w-5 h-5 flex items-center justify-center bg-amber-500 text-white rounded text-[8px] font-bold tracking-tighter shadow-xs">
          JSON
        </span>
      );
    }
    return <FileText className="w-4 h-4 text-slate-500" />;
  };

  // Filtered files for Library search
  const filteredFiles = uploadedFiles.filter((f) =>
    f.name.toLowerCase().includes(searchQuery.toLowerCase())
  );

  return (
    <div className="h-screen w-full bg-white flex flex-col md:flex-row overflow-hidden">
      {/* ================= LEFT SIDEBAR ================= */}
      <aside className="w-full md:w-64 lg:w-72 shrink-0 p-6 border-b md:border-b-0 md:border-r border-slate-200/80 flex flex-col justify-between bg-[#fbfcfd] select-none h-auto md:h-full overflow-y-auto">
        <div>
          {/* Logo */}
          <div className="flex items-center gap-2.5 mb-7">
            <div className="w-6 h-6 border-2 border-slate-800 rounded-md flex items-center justify-center relative">
              <div className="w-3.5 h-3.5 border-t-2 border-l-2 border-slate-800 absolute -top-1 -left-1 rounded-sm"></div>
            </div>
            <h1 className="text-[17px] font-bold text-slate-900 tracking-tight">FileSpace</h1>
          </div>

          {/* + New upload button */}
          <button
            onClick={triggerBrowse}
            className="w-full bg-[#f4f5f8] hover:bg-[#eaecee] transition-all text-slate-800 text-[13.5px] font-semibold py-2.5 px-4 rounded-xl flex items-center gap-2 shadow-xs cursor-pointer mb-7"
          >
            <Plus className="w-4 h-4 text-slate-700 stroke-[2.5]" />
            <span>New upload</span>
          </button>

          {/* WORKSPACE Section */}
          <div className="mb-6">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 block px-1 mb-2">
              WORKSPACE
            </span>
            <nav className="space-y-0.5">
              <button
                onClick={() => setActiveTab('recent')}
                className={`w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-[13px] font-medium transition-colors ${
                  activeTab === 'recent'
                    ? 'bg-slate-100/70 text-slate-900 font-semibold'
                    : 'text-slate-600 hover:bg-slate-50'
                }`}
              >
                <Clock className="w-4 h-4 text-slate-500 stroke-[1.8]" />
                <span>Recent</span>
              </button>

              <button
                onClick={() => setActiveTab('library')}
                className={`w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-[13px] font-medium transition-colors ${
                  activeTab === 'library'
                    ? 'bg-slate-100/70 text-slate-900 font-semibold'
                    : 'text-slate-600 hover:bg-slate-50'
                }`}
              >
                <Library className="w-4 h-4 text-slate-500 stroke-[1.8]" />
                <span>Library</span>
              </button>
            </nav>
          </div>

          {/* RECENT FILES Section */}
          <div>
            <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 block px-1 mb-2.5">
              RECENT FILES
            </span>
            <div className="space-y-1.5 max-h-[calc(100vh-360px)] overflow-y-auto pr-1">
              {recentFiles.map((file) => (
                <div
                  key={file.id}
                  title={file.name}
                  className="flex items-center gap-2.5 px-2 py-1.5 rounded-lg hover:bg-slate-50 transition-colors group cursor-pointer text-slate-700"
                >
                  <div className="shrink-0">{renderFileIcon(file.type)}</div>
                  <span className="text-[13px] font-medium truncate text-slate-700 group-hover:text-slate-900">
                    {file.name}
                  </span>
                </div>
              ))}
            </div>
          </div>
        </div>

        {/* User/Intern Badge */}
        <div className="pt-4 border-t border-slate-100 mt-6 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <div className="w-7 h-7 rounded-full bg-emerald-100 text-emerald-800 font-bold text-xs flex items-center justify-center">
              VK
            </div>
            <div className="leading-tight">
              <p className="text-[12px] font-semibold text-slate-800">Vishali K</p>
              <p className="text-[10px] text-slate-400">AI Workflow UI</p>
            </div>
          </div>
        </div>
      </aside>

      {/* ================= MAIN CONTENT AREA ================= */}
      <main className="flex-1 h-full overflow-y-auto p-6 md:p-10 lg:p-12 flex flex-col bg-white">
        <div className="max-w-4xl w-full mx-auto flex-1 flex flex-col justify-start">
          {/* Header */}
          <div className="mb-6">
            <h2 className="text-[22px] md:text-[26px] font-bold text-slate-900 tracking-tight">
              Upload your files
            </h2>
            <p className="text-[13.5px] text-slate-500 mt-1">
              Upload and organize your documents in one place.
            </p>
          </div>

          {/* Error Notification Alert Banner */}
          {errorMessage && (
            <div className="mb-4 bg-red-50 border border-red-200 text-red-700 px-4 py-3 rounded-2xl flex items-start justify-between shadow-xs animate-in fade-in duration-200">
              <div className="flex items-start gap-2.5">
                <AlertCircle className="w-5 h-5 text-red-500 shrink-0 mt-0.5" />
                <div className="text-[13px] leading-relaxed">
                  <strong className="font-semibold block text-red-800 mb-0.5">Enter only document files!</strong>
                  {errorMessage}
                </div>
              </div>
              <button
                onClick={() => setErrorMessage(null)}
                className="text-red-400 hover:text-red-700 p-1"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
          )}

          {/* Success Alert Banner */}
          {successMessage && (
            <div className="mb-4 bg-emerald-50 border border-emerald-200 text-emerald-800 px-4 py-3 rounded-2xl flex items-center justify-between shadow-xs animate-in fade-in duration-200">
              <div className="flex items-center gap-2.5 text-[13px] font-medium">
                <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
                <span>{successMessage}</span>
              </div>
              <button
                onClick={() => setSuccessMessage(null)}
                className="text-emerald-500 hover:text-emerald-800 p-1"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
          )}

          {/* Hidden File Input */}
          <input
            ref={fileInputRef}
            type="file"
            multiple
            accept=".pdf,.doc,.docx,.txt,.md,.rtf,.odt,.ipynb,.py,.r,.csv,.tsv,.xlsx,.xls,.json,.parquet,.xml"
            onChange={handleFileInputChange}
            className="hidden"
          />

          {/* Dropzone Area */}
          <div
            onDragOver={handleDragOver}
            onDragLeave={handleDragLeave}
            onDrop={handleDrop}
            onClick={triggerBrowse}
            className={`relative border-2 border-dashed rounded-[24px] p-8 md:p-12 text-center transition-all cursor-pointer select-none ${
              isShaking ? 'shake border-red-400 bg-red-50/20' : ''
            } ${
              isDragging
                ? 'border-emerald-500 bg-emerald-50/40 scale-[1.01]'
                : 'border-slate-300 hover:border-slate-400 bg-white hover:bg-slate-50/50'
            }`}
          >
            {/* Cloud Upload Icon */}
            <div className="w-16 h-16 mx-auto mb-4 flex items-center justify-center text-slate-700">
              <svg
                className="w-12 h-12 stroke-[1.6]"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
              >
                <path
                  d="M17.5 19H9a7 7 0 1 1 6.71-9h1.79a4.5 4.5 0 1 1 0 9Z"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                />
                <path
                  d="M12 12v6m0-6 2.5 2.5M12 12 9.5 14.5"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                />
              </svg>
            </div>

<<<<<<< Updated upstream
            {/* + New upload button */}
            <button
              onClick={triggerBrowse}
              disabled={isUploading}
              className="w-full bg-[#f4f5f8] hover:bg-[#eaecee] transition-all text-slate-800 text-[13.5px] font-semibold py-2.5 px-4 rounded-xl flex items-center gap-2 shadow-xs cursor-pointer mb-7 disabled:opacity-50"
            >
              {isUploading ? (
                <Loader2 className="w-4 h-4 text-slate-700 animate-spin" />
              ) : (
                <Plus className="w-4 h-4 text-slate-700 stroke-[2.5]" />
              )}
              <span>{isUploading ? 'Saving...' : 'New upload'}</span>
            </button>
=======
            {/* Text */}
            <h3 className="text-[17px] font-bold text-slate-900 mb-1">
              Drag and drop your files here
            </h3>
            <p className="text-[13px] text-slate-500 mb-4">
              or <span className="text-slate-700 font-medium underline underline-offset-2">browse files</span> from your computer
            </p>
>>>>>>> Stashed changes

            {/* Badge: Documents only */}
            <div className="inline-flex items-center justify-center mb-3">
              <span className="bg-[#d1fae5] text-[#065f46] text-[12px] font-semibold px-3 py-1 rounded-full">
                Documents only
              </span>
<<<<<<< Updated upstream
              <nav className="space-y-0.5">
                <button
                  onClick={() => setActiveTab('recent')}
                  className={`w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-[13px] font-medium transition-colors ${
                    activeTab === 'recent'
                      ? 'bg-slate-100/70 text-slate-900 font-semibold'
                      : 'text-slate-600 hover:bg-slate-50'
                  }`}
                >
                  <Clock className="w-4 h-4 text-slate-500 stroke-[1.8]" />
                  <span>Recent</span>
                </button>

                <button
                  onClick={() => setActiveTab('library')}
                  className={`w-full flex items-center justify-between px-3 py-2 rounded-lg text-[13px] font-medium transition-colors ${
                    activeTab === 'library'
                      ? 'bg-slate-100/70 text-slate-900 font-semibold'
                      : 'text-slate-600 hover:bg-slate-50'
                  }`}
                >
                  <div className="flex items-center gap-2.5">
                    <Library className="w-4 h-4 text-slate-500 stroke-[1.8]" />
                    <span>Library</span>
                  </div>
                  {uploadedFiles.length > 0 && (
                    <span className="text-[10px] font-bold bg-slate-200/70 text-slate-700 px-1.5 py-0.5 rounded-full">
                      {uploadedFiles.length}
                    </span>
                  )}
                </button>
              </nav>
            </div>

            {/* RECENT FILES Section */}
            <div>
              <div className="flex items-center justify-between px-1 mb-2.5">
                <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                  RECENT FILES
                </span>
                <button
                  onClick={fetchFiles}
                  title="Refresh from MongoDB"
                  className="text-slate-400 hover:text-slate-700 transition-colors p-0.5"
                >
                  <RefreshCw className="w-3 h-3" />
                </button>
              </div>

              <div className="space-y-1.5 max-h-[200px] overflow-y-auto pr-1">
                {recentFiles.length === 0 ? (
                  <p className="text-[11.5px] text-slate-400 px-2 py-1 italic">
                    No files uploaded yet.
                  </p>
                ) : (
                  recentFiles.map((file) => (
                    <div
                      key={file.id}
                      onClick={() => handleDownload(file.id)}
                      title={`Click to download ${file.name}`}
                      className="flex items-center gap-2.5 px-2 py-1.5 rounded-lg hover:bg-slate-50 transition-colors group cursor-pointer text-slate-700"
                    >
                      <div className="shrink-0">{renderFileIcon(file.type)}</div>
                      <span className="text-[13px] font-medium truncate text-slate-700 group-hover:text-slate-900">
                        {file.name}
                      </span>
                    </div>
                  ))
                )}
              </div>
            </div>
          </div>

          {/* Database & Intern Badge */}
          <div className="pt-4 border-t border-slate-100 mt-6 space-y-3">
            {/* MongoDB Connection Status Indicator */}
            <div
              className={`flex items-center gap-2 px-2.5 py-1.5 rounded-xl border text-[11px] font-medium transition-colors ${
                dbStatus.connected
                  ? 'bg-emerald-50/70 border-emerald-200 text-emerald-800'
                  : 'bg-amber-50/70 border-amber-200 text-amber-800'
              }`}
            >
              <Database className="w-3.5 h-3.5 shrink-0" />
              <div className="truncate flex-1">
                <span className="block font-semibold">
                  {dbStatus.connected
                    ? (dbStatus.isAtlas ? 'MongoDB Atlas Connected' : 'MongoDB Connected')
                    : 'MongoDB Offline'}
                </span>
                <span className="text-[9.5px] opacity-75 truncate block">
                  {dbStatus.connected ? `db: ${dbStatus.name || 'filespace'}` : 'Check .env / Atlas'}
                </span>
              </div>
              <span
                className={`w-2 h-2 rounded-full shrink-0 ${
                  dbStatus.connected ? 'bg-emerald-500 animate-pulse' : 'bg-amber-500'
                }`}
              />
            </div>

            <div className="flex items-center gap-2">
              <div className="w-7 h-7 rounded-full bg-emerald-100 text-emerald-800 font-bold text-xs flex items-center justify-center">
                VK
              </div>
              <div className="leading-tight">
                <p className="text-[12px] font-semibold text-slate-800">Vishali K</p>
                <p className="text-[10px] text-slate-400">AI Workflow UI & MongoDB</p>
              </div>
            </div>
          </div>
        </aside>

        {/* ================= MAIN CONTENT AREA ================= */}
        <main className="flex-1 p-6 md:p-10 flex flex-col justify-between bg-white">
          <div>
            {/* Header */}
            <div className="flex flex-col md:flex-row md:items-center justify-between gap-2 mb-6">
              <div>
                <h2 className="text-[22px] md:text-[24px] font-bold text-slate-900 tracking-tight">
                  {activeTab === 'recent' ? 'Upload your files' : 'File Library'}
                </h2>
                <p className="text-[13px] text-slate-500 mt-1">
                  {activeTab === 'recent'
                    ? 'Upload and store your documents directly in MongoDB.'
                    : `Manage and download all ${uploadedFiles.length} file(s) saved in MongoDB.`}
                </p>
              </div>

              {/* Database quick status pill */}
              <div className="flex items-center gap-2 shrink-0">
                <span
                  className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-[11px] font-semibold ${
                    dbStatus.connected
                      ? 'bg-emerald-100 text-emerald-800'
                      : 'bg-amber-100 text-amber-800'
                  }`}
                >
                  <span
                    className={`w-1.5 h-1.5 rounded-full ${
                      dbStatus.connected ? 'bg-emerald-600' : 'bg-amber-600'
                    }`}
                  />
                  {dbStatus.connected
                    ? (dbStatus.isAtlas ? 'MongoDB Atlas Active' : 'MongoDB Active')
                    : 'MongoDB Not Connected'}
                </span>
              </div>
            </div>

            {/* Error Notification Alert Banner */}
            {errorMessage && (
              <div className="mb-4 bg-red-50 border border-red-200 text-red-700 px-4 py-3 rounded-2xl flex items-start justify-between shadow-xs animate-in fade-in duration-200">
                <div className="flex items-start gap-2.5">
                  <AlertCircle className="w-5 h-5 text-red-500 shrink-0 mt-0.5" />
                  <div className="text-[13px] leading-relaxed">
                    <strong className="font-semibold block text-red-800 mb-0.5">
                      Validation / Server Notice
                    </strong>
                    {errorMessage}
                  </div>
                </div>
                <button
                  onClick={() => setErrorMessage(null)}
                  className="text-red-400 hover:text-red-700 p-1"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>
            )}

            {/* Success Alert Banner */}
            {successMessage && (
              <div className="mb-4 bg-emerald-50 border border-emerald-200 text-emerald-800 px-4 py-3 rounded-2xl flex items-center justify-between shadow-xs animate-in fade-in duration-200">
                <div className="flex items-center gap-2.5 text-[13px] font-medium">
                  <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
                  <span>{successMessage}</span>
                </div>
                <button
                  onClick={() => setSuccessMessage(null)}
                  className="text-emerald-500 hover:text-emerald-800 p-1"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>
            )}

            {/* Hidden File Input */}
            <input
              ref={fileInputRef}
              type="file"
              multiple
              accept=".pdf,.doc,.docx,.txt,.md,.rtf,.odt,.ipynb,.py,.r,.csv,.tsv,.xlsx,.xls,.json,.parquet,.xml"
              onChange={handleFileInputChange}
              className="hidden"
            />

            {/* TAB CONTENT: RECENT (UPLOAD & CURRENT FILES) */}
            {activeTab === 'recent' && (
              <>
                {/* Dropzone Area */}
                <div
                  onDragOver={handleDragOver}
                  onDragLeave={handleDragLeave}
                  onDrop={handleDrop}
                  onClick={triggerBrowse}
                  className={`relative border-2 border-dashed rounded-[24px] p-8 md:p-12 text-center transition-all cursor-pointer select-none ${
                    isShaking ? 'shake border-red-400 bg-red-50/20' : ''
                  } ${
                    isDragging
                      ? 'border-emerald-500 bg-emerald-50/40 scale-[1.01]'
                      : 'border-slate-300 hover:border-slate-400 bg-white hover:bg-slate-50/50'
                  }`}
                >
                  {isUploading ? (
                    <div className="py-4">
                      <Loader2 className="w-12 h-12 text-emerald-600 animate-spin mx-auto mb-3" />
                      <h3 className="text-[16px] font-bold text-slate-800">
                        Saving files into MongoDB...
                      </h3>
                      <p className="text-[12px] text-slate-400 mt-1">
                        Storing metadata and binary content in database
                      </p>
                    </div>
                  ) : (
                    <>
                      {/* Cloud Upload Icon */}
                      <div className="w-16 h-16 mx-auto mb-4 flex items-center justify-center text-slate-700">
                        <svg
                          className="w-12 h-12 stroke-[1.6]"
                          viewBox="0 0 24 24"
                          fill="none"
                          stroke="currentColor"
                        >
                          <path
                            d="M17.5 19H9a7 7 0 1 1 6.71-9h1.79a4.5 4.5 0 1 1 0 9Z"
                            strokeLinecap="round"
                            strokeLinejoin="round"
                          />
                          <path
                            d="M12 12v6m0-6 2.5 2.5M12 12 9.5 14.5"
                            strokeLinecap="round"
                            strokeLinejoin="round"
                          />
                        </svg>
                      </div>

                      {/* Text */}
                      <h3 className="text-[17px] font-bold text-slate-900 mb-1">
                        Drag and drop your files here
                      </h3>
                      <p className="text-[13px] text-slate-500 mb-4">
                        or{' '}
                        <span className="text-slate-700 font-medium underline underline-offset-2">
                          browse files
                        </span>{' '}
                        from your computer
                      </p>

                      {/* Badge: Documents only */}
                      <div className="inline-flex items-center justify-center mb-3">
                        <span className="bg-[#d1fae5] text-[#065f46] text-[12px] font-semibold px-3 py-1 rounded-full">
                          Documents only
                        </span>
                      </div>

                      {/* Allowed formats subtext */}
                      <p className="text-[11.5px] font-medium text-slate-400 tracking-wider">
                        PDF · DOC · DOCX · TXT · MD · IPYNB · CSV · JSON
                      </p>
                    </>
                  )}
                </div>

                {/* Footer warning text under dashed area */}
                <p className="text-[11.5px] text-slate-400 mt-3 text-left">
                  Supported files only. Images and videos are rejected. Files are saved in MongoDB.
                </p>

                {/* List of currently uploaded files if any */}
                {uploadedFiles.length > 0 && (
                  <div className="mt-6 pt-5 border-t border-slate-100">
                    <div className="flex items-center justify-between mb-3">
                      <div className="flex items-center gap-2">
                        <h4 className="text-[13px] font-bold text-slate-800">
                          Saved in MongoDB ({uploadedFiles.length})
                        </h4>
                        <span className="text-[10px] text-emerald-700 bg-emerald-50 px-2 py-0.5 rounded-full font-medium border border-emerald-200">
                          Persistent
                        </span>
                      </div>
                      <button
                        onClick={handleClearAll}
                        className="text-[11px] text-slate-400 hover:text-red-500 transition-colors"
                      >
                        Clear all from DB
                      </button>
                    </div>

                    <div className="space-y-2 max-h-[160px] overflow-y-auto pr-1">
                      {uploadedFiles.map((file) => (
                        <div
                          key={file.id}
                          className="flex items-center justify-between p-2.5 rounded-xl bg-slate-50 border border-slate-100 hover:border-slate-200 transition-all"
                        >
                          <div className="flex items-center gap-3 truncate">
                            {renderFileIcon(file.type)}
                            <div className="truncate">
                              <p className="text-[13px] font-semibold text-slate-800 truncate">
                                {file.name}
                              </p>
                              <p className="text-[11px] text-slate-400">
                                {file.size} · {file.date}
                              </p>
                            </div>
                          </div>

                          <div className="flex items-center gap-2">
                            <span className="text-[10.5px] font-medium uppercase px-2 py-0.5 rounded-md bg-emerald-50 text-emerald-700 border border-emerald-200 hidden sm:inline-block">
                              {file.status || 'Ready for Agent'}
                            </span>
                            <button
                              onClick={(e) => {
                                e.stopPropagation();
                                handleDownload(file.id);
                              }}
                              className="p-1.5 text-slate-400 hover:text-slate-700 transition-colors rounded-md hover:bg-slate-200/50"
                              title="Download from MongoDB"
                            >
                              <Download className="w-3.5 h-3.5" />
                            </button>
                            <button
                              onClick={(e) => {
                                e.stopPropagation();
                                handleDeleteFile(file.id, file.name);
                              }}
                              className="p-1.5 text-slate-400 hover:text-red-500 transition-colors rounded-md hover:bg-red-50"
                              title="Delete from MongoDB"
                            >
                              <Trash2 className="w-3.5 h-3.5" />
                            </button>
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </>
            )}

            {/* TAB CONTENT: LIBRARY (ALL FILES IN MONGODB) */}
            {activeTab === 'library' && (
              <div className="space-y-4">
                <div className="flex items-center justify-between gap-3">
                  <input
                    type="text"
                    placeholder="Search saved files in MongoDB..."
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    className="flex-1 px-3.5 py-2 text-[13px] border border-slate-200 rounded-xl focus:outline-none focus:ring-2 focus:ring-emerald-500/20 focus:border-emerald-500"
                  />
                  <button
                    onClick={fetchFiles}
                    className="flex items-center gap-1.5 px-3 py-2 text-[12px] font-semibold bg-slate-100 hover:bg-slate-200 text-slate-700 rounded-xl transition-colors"
                  >
                    <RefreshCw className="w-3.5 h-3.5" />
                    <span>Refresh</span>
                  </button>
                </div>

                <div className="border border-slate-200/70 rounded-2xl overflow-hidden bg-slate-50/50">
                  <div className="px-4 py-2.5 bg-slate-100/80 border-b border-slate-200/70 flex items-center justify-between text-[11px] font-semibold text-slate-500 uppercase tracking-wider">
                    <span>File Name</span>
                    <span>Actions</span>
                  </div>

                  <div className="divide-y divide-slate-100 max-h-[300px] overflow-y-auto bg-white">
                    {filteredFiles.length === 0 ? (
                      <div className="p-8 text-center text-slate-400 text-[13px]">
                        <HardDrive className="w-8 h-8 mx-auto mb-2 opacity-50" />
                        No files found matching your search.
                      </div>
                    ) : (
                      filteredFiles.map((file) => (
                        <div
                          key={file.id}
                          className="flex items-center justify-between px-4 py-3 hover:bg-slate-50/80 transition-colors"
                        >
                          <div className="flex items-center gap-3 truncate mr-4">
                            {renderFileIcon(file.type)}
                            <div className="truncate">
                              <p className="text-[13px] font-semibold text-slate-800 truncate">
                                {file.name}
                              </p>
                              <p className="text-[11px] text-slate-400">
                                {file.size} · Uploaded {file.date}
                              </p>
                            </div>
                          </div>

                          <div className="flex items-center gap-2 shrink-0">
                            <button
                              onClick={() => handleDownload(file.id)}
                              className="inline-flex items-center gap-1 px-2.5 py-1 text-[11px] font-semibold bg-slate-100 hover:bg-slate-200 text-slate-700 rounded-lg transition-colors"
                              title="Download file"
                            >
                              <Download className="w-3 h-3" />
                              <span className="hidden sm:inline">Download</span>
                            </button>
                            <button
                              onClick={() => handleDeleteFile(file.id, file.name)}
                              className="p-1.5 text-slate-400 hover:text-red-500 transition-colors rounded-lg hover:bg-red-50"
                              title="Delete from MongoDB"
                            >
                              <Trash2 className="w-3.5 h-3.5" />
                            </button>
                          </div>
                        </div>
                      ))
                    )}
                  </div>
                </div>
              </div>
            )}
          </div>

          {/* Hyperautomation Agent Integration Hint */}
          <div className="mt-6 pt-4 border-t border-slate-100 flex items-center justify-between text-xs text-slate-400">
            <span className="flex items-center gap-1.5 text-slate-500 font-medium">
              <Sparkles className="w-3.5 h-3.5 text-amber-500" />
              Connected to Hyperautomation AI Agent & MongoDB Store
            </span>
            <span className="text-[11px] text-slate-400">MongoDB 7.0 Persistence</span>
          </div>
        </main>
      </div>
=======
            </div>

            {/* Allowed formats subtext */}
            <p className="text-[11.5px] font-medium text-slate-400 tracking-wider">
              PDF · DOC · DOCX · TXT · MD · IPYNB
            </p>
          </div>

          {/* Footer warning text under dashed area */}
          <p className="text-[11.5px] text-slate-400 mt-3 text-left">
            Supported files only. Images and videos are not allowed.
          </p>

          {/* List of currently uploaded files if any */}
          {uploadedFiles.length > 0 && (
            <div className="mt-6 pt-5 border-t border-slate-100">
              <div className="flex items-center justify-between mb-3">
                <h4 className="text-[13px] font-bold text-slate-800">
                  Uploaded Files ({uploadedFiles.length})
                </h4>
                <button
                  onClick={() => setUploadedFiles([])}
                  className="text-[11px] text-slate-400 hover:text-red-500 transition-colors"
                >
                  Clear all
                </button>
              </div>

              <div className="space-y-2 max-h-[160px] overflow-y-auto pr-1">
                {uploadedFiles.map((file) => (
                  <div
                    key={file.id}
                    className="flex items-center justify-between p-2.5 rounded-xl bg-slate-50 border border-slate-100 hover:border-slate-200 transition-all"
                  >
                    <div className="flex items-center gap-3 truncate">
                      {renderFileIcon(file.type)}
                      <div className="truncate">
                        <p className="text-[13px] font-semibold text-slate-800 truncate">
                          {file.name}
                        </p>
                        <p className="text-[11px] text-slate-400">{file.size} · {file.date}</p>
                      </div>
                    </div>

                    <div className="flex items-center gap-2">
                      <span className="text-[10.5px] font-medium uppercase px-2 py-0.5 rounded-md bg-emerald-50 text-emerald-700 border border-emerald-200">
                        Ready for Agent
                      </span>
                      <button
                        onClick={(e) => {
                          e.stopPropagation();
                          removeUploadedFile(file.id);
                        }}
                        className="p-1 text-slate-400 hover:text-red-500 transition-colors"
                        title="Remove file"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </main>
>>>>>>> Stashed changes
    </div>
  );
}
