import React, { useState, useEffect, useRef } from 'react';
import {
  FileText,
  Clock,
  Library,
  Plus,
  CheckCircle2,
  AlertCircle,
  X,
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
    host: '',
    isAtlas: false
  });

  const fileInputRef = useRef(null);

  // Helper to extract file extension
  const getFileExtension = (filename) => {
    return filename.slice((filename.lastIndexOf('.') - 1 >>> 0) + 2).toLowerCase();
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
      e.target.value = '';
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
        <span className="w-8 h-8 flex items-center justify-center bg-[#f1f1ed] text-[#55564f] rounded-lg text-[8px] font-bold tracking-tight">
          PDF
        </span>
      );
    }
    if (ext === 'ipynb' || ext === 'py' || ext === 'r') {
      return (
        <span className="w-8 h-8 flex items-center justify-center bg-[#eef1ec] text-[#5f6658] rounded-lg font-bold text-xs">
          &lt;/&gt;
        </span>
      );
    }
    if (ext === 'doc' || ext === 'docx') {
      return (
        <span className="w-8 h-8 flex items-center justify-center bg-[#ecefee] text-[#55564f] rounded-lg text-[8px] font-bold tracking-tight">
          DOC
        </span>
      );
    }
    if (ext === 'csv' || ext === 'xlsx' || ext === 'xls') {
      return (
        <span className="w-8 h-8 flex items-center justify-center bg-[#eaf0e7] text-[#5f6658] rounded-lg text-[8px] font-bold tracking-tight">
          XLS
        </span>
      );
    }
    if (ext === 'json') {
      return (
        <span className="w-8 h-8 flex items-center justify-center bg-[#f1eee8] text-[#696458] rounded-lg text-[8px] font-bold tracking-tight">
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
    <div className="h-screen w-full bg-[#eef1f5] flex flex-col md:flex-row overflow-hidden">
      {/* ================= LEFT SIDEBAR ================= */}
      <aside className="w-full md:w-60 lg:w-64 shrink-0 p-5 md:p-6 border-b md:border-b-0 md:border-r border-[#dfe4ea] flex flex-col justify-between bg-[#fbfcfd] select-none h-auto md:h-full overflow-y-auto">
        <div>
          {/* Logo */}
          <div className="flex items-center gap-3 mb-8">
            <div className="w-9 h-9 rounded-xl bg-[#172033] text-white flex items-center justify-center shadow-[0_8px_20px_rgba(23,32,51,0.18)]">
              <Database className="w-[17px] h-[17px] stroke-[1.8]" />
            </div>
            <div>
              <h1 className="text-[15px] font-bold text-[#172033] tracking-tight leading-tight">FileSpace</h1>
              <p className="text-[10px] text-[#9a9b94] mt-0.5">Document workspace</p>
            </div>
          </div>

          {/* + New upload button */}
          <button
            onClick={triggerBrowse}
            disabled={isUploading}
            className="w-full bg-[#172033] hover:bg-[#26324a] transition-all text-white text-[13px] font-semibold py-3 px-4 rounded-xl flex items-center justify-center gap-2 shadow-[0_10px_24px_rgba(23,32,51,0.18)] cursor-pointer mb-7 disabled:opacity-50"
          >
            {isUploading ? (
              <Loader2 className="w-4 h-4 text-white animate-spin" />
            ) : (
              <Plus className="w-4 h-4 text-white stroke-[2.5]" />
            )}
            <span>{isUploading ? 'Saving...' : 'New upload'}</span>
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
                    ? 'bg-[#e9eef6] text-[#172033] font-semibold'
                    : 'text-[#68718a] hover:bg-[#f2f4f8]'
                }`}
              >
                <Clock className="w-4 h-4 text-slate-500 stroke-[1.8]" />
                <span>Recent</span>
              </button>

              <button
                onClick={() => setActiveTab('library')}
                className={`w-full flex items-center justify-between px-3 py-2 rounded-lg text-[13px] font-medium transition-colors ${
                  activeTab === 'library'
                    ? 'bg-[#e9eef6] text-[#172033] font-semibold'
                    : 'text-[#68718a] hover:bg-[#f2f4f8]'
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

            <div className="space-y-1.5 max-h-[calc(100vh-420px)] overflow-y-auto pr-1">
              {recentFiles.length === 0 ? (
                <p className="text-[11.5px] text-slate-400 px-2 py-1 italic">
                  {isLoading ? 'Loading files...' : 'No files uploaded yet.'}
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

        {/* Database & User Badge */}
        <div className="pt-4 border-t border-[#e5e6df] mt-6 space-y-3">
          {/* MongoDB Connection Status Indicator */}
          <div
            className={`flex items-center gap-2 px-2.5 py-1.5 rounded-xl border text-[11px] font-medium transition-colors ${
              dbStatus.connected
                ? 'bg-[#eef1ea] border-[#dde3d7] text-[#616958]'
                : 'bg-[#f3f1ec] border-[#e5e1d8] text-[#777268]'
            }`}
          >
            <Database className="w-3.5 h-3.5 shrink-0" />
            <div className="truncate flex-1">
              <span className="block font-semibold">
                {dbStatus.connected
                  ? dbStatus.isAtlas
                    ? 'MongoDB Atlas Connected'
                    : 'MongoDB Connected'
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
      <main className="flex-1 h-full overflow-y-auto p-5 md:p-8 lg:p-10 flex flex-col justify-between bg-[#eef1f5]">
        <div className="max-w-5xl w-full mx-auto flex-1 flex flex-col justify-start">
          {/* Header */}
          <div className="flex flex-col md:flex-row md:items-center justify-between gap-3 mb-7">
            <div>
              <h2 className="text-[24px] md:text-[32px] font-bold text-[#172033] tracking-[-0.03em]">
                {activeTab === 'recent' ? 'Upload your files' : 'File Library'}
              </h2>
              <p className="text-[13px] text-[#85877f] mt-1.5">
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
                    ?                                         'bg-[#edf4ff] text-[#526783] border border-[#d8e5f5]'
                    : 'bg-[#fff4df] text-[#856d3d] border border-[#eedfb9]'
                }`}
              >
                <span
                  className={`w-1.5 h-1.5 rounded-full ${
                    dbStatus.connected ? 'bg-[#4f7db8]' : 'bg-[#c28a3a]'
                  }`}
                />
                {dbStatus.connected
                  ? dbStatus.isAtlas
                    ? 'MongoDB Atlas Active'
                    : 'MongoDB Active'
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
                className={`relative border border-dashed rounded-[22px] p-8 md:p-10 lg:p-12 text-center transition-all cursor-pointer select-none shadow-[0_18px_50px_rgba(23,32,51,0.08)] ${
                  isShaking ? 'shake border-red-400 bg-red-50/20' : ''
                } ${
                  isDragging
                    ? 'border-[#4f7db8] bg-[#edf4ff] scale-[1.01]'
                    : 'border-[#b9c6d8] hover:border-[#7e9bc1] bg-white hover:bg-[#fbfdff]'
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
                    <div className="w-14 h-14 mx-auto mb-5 flex items-center justify-center rounded-2xl border border-[#dae3ef] bg-[#eef4fb] text-[#4f7097]">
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
                    <h3 className="text-[17px] font-bold text-[#172033] mb-1.5">
                      Drag and drop your files here
                    </h3>
                    <p className="text-[13px] text-[#85877f] mb-5">
                      or{' '}
                      <span className="text-[#3d638f] font-semibold underline underline-offset-4">
                        browse files
                      </span>{' '}
                      from your computer
                    </p>

                    {/* Badge: Documents only */}
                    <div className="inline-flex items-center justify-center mb-3">
                      <span className="bg-[#edf4ff] text-[#4f7097] text-[11px] font-semibold px-3 py-1.5 rounded-full border border-[#d8e5f5]">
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
                <div className="mt-6 pt-5 border-t border-[#e5e6df]">
                  <div className="flex items-center justify-between mb-3">
                    <div className="flex items-center gap-2">
                      <h4 className="text-[13px] font-bold text-slate-800">
                        Saved in MongoDB ({uploadedFiles.length})
                      </h4>
                      <span className="text-[10px] text-[#526783] bg-[#edf4ff] px-2 py-1 rounded-full font-medium border border-[#d8e5f5]">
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

                  <div className="space-y-2 max-h-[200px] overflow-y-auto pr-1">
                    {uploadedFiles.map((file) => (
                      <div
                        key={file.id}
                        className="flex items-center justify-between p-3 rounded-xl bg-white border border-[#e8e9e3] hover:border-[#d8dad1] transition-all"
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
                  className="flex-1 px-4 py-3 text-[13px] bg-white border border-[#d8e0ea] rounded-xl focus:outline-none focus:ring-2 focus:ring-[#4f7db8]/10 focus:border-[#7e9bc1]"
                />
                <button
                  onClick={fetchFiles}
                  className="flex items-center gap-1.5 px-4 py-3 text-[12px] font-semibold bg-[#172033] hover:bg-[#26324a] text-white rounded-xl transition-colors"
                >
                  <RefreshCw className="w-3.5 h-3.5" />
                  <span>Refresh</span>
                </button>
              </div>

              <div className="border border-[#dde5ef] rounded-2xl overflow-hidden bg-white shadow-[0_16px_40px_rgba(23,32,51,0.06)]">
                <div className="px-5 py-3 bg-[#f7f9fc] border-b border-[#e3e8ef] flex items-center justify-between text-[10px] font-semibold text-[#8b96a8] uppercase tracking-[0.12em]">
                  <span>File Name</span>
                  <span>Actions</span>
                </div>

                <div className="divide-y divide-slate-100 max-h-[340px] overflow-y-auto bg-white">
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

      </main>
    </div>
  );
}