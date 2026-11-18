import React, { useState, useRef } from 'react';
import {
  FileText,
  Code,
  FileSpreadsheet,
  FileCode2,
  Clock,
  Library,
  Plus,
  UploadCloud,
  CheckCircle2,
  AlertCircle,
  X,
  File,
  Layers,
  Sparkles,
  Trash2,
  ArrowRight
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
  // Initial recent files matching user mockup
  const [recentFiles, setRecentFiles] = useState([
    {
      id: '1',
      name: 'Project_Report.pdf',
      type: 'pdf',
      size: '2.4 MB',
      date: 'Today, 2:15 PM'
    },
    {
      id: '2',
      name: 'Titanic_ML.ipynb',
      type: 'ipynb',
      size: '840 KB',
      date: 'Yesterday'
    },
    {
      id: '3',
      name: 'Documentation.docx',
      type: 'docx',
      size: '1.1 MB',
      date: 'Nov 16'
    }
  ]);

  const [uploadedFiles, setUploadedFiles] = useState([]);
  const [isDragging, setIsDragging] = useState(false);
  const [errorMessage, setErrorMessage] = useState(null);
  const [successMessage, setSuccessMessage] = useState(null);
  const [isShaking, setIsShaking] = useState(false);
  const [activeTab, setActiveTab] = useState('recent');
  const fileInputRef = useRef(null);

  // Helper to get extension
  const getFileExtension = (filename) => {
    return filename.slice((filename.lastIndexOf(".") - 1 >>> 0) + 2).toLowerCase();
  };

  // Helper to format file size
  const formatFileSize = (bytes) => {
    if (bytes === 0) return '0 Bytes';
    const k = 1024;
    const sizes = ['Bytes', 'KB', 'MB', 'GB'];
    const i = Math.floor(Math.log(bytes) / Math.log(k));
    return parseFloat((bytes / Math.pow(k, i)).toFixed(1)) + ' ' + sizes[i];
  };

  // File Validation
  const validateAndProcessFiles = (files) => {
    if (!files || files.length === 0) return;

    let rejectedFiles = [];
    let acceptedFiles = [];

    Array.from(files).forEach((file) => {
      const ext = getFileExtension(file.name);
      
      // Check if it's a valid document or dataset file
      if (ALLOWED_EXTENSIONS.includes(ext)) {
        acceptedFiles.push({
          id: `${Date.now()}-${Math.random().toString(36).substr(2, 9)}`,
          name: file.name,
          type: ext,
          size: formatFileSize(file.size),
          date: 'Just now',
          fileObj: file
        });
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
      setUploadedFiles((prev) => [...acceptedFiles, ...prev]);
      
      // Also prepend to Recent Files in sidebar
      setRecentFiles((prev) => [...acceptedFiles, ...prev]);

      setSuccessMessage(
        `Successfully uploaded ${acceptedFiles.length} file${acceptedFiles.length > 1 ? 's' : ''}!`
      );
      if (rejectedFiles.length === 0) {
        setErrorMessage(null);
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
      e.target.value = ''; // Reset input to allow re-selection of the same file
    }
  };

  const triggerBrowse = () => {
    if (fileInputRef.current) {
      fileInputRef.current.click();
    }
  };

  const removeUploadedFile = (id) => {
    setUploadedFiles((prev) => prev.filter((f) => f.id !== id));
  };

  // Helper to render file icon by type
  const renderFileIcon = (type) => {
    const ext = type.toLowerCase();
    if (ext === 'pdf') {
      return (
        <span className="w-5 h-5 flex items-center justify-center bg-red-500 text-white rounded text-[9px] font-bold tracking-tighter shadow-sm">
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
        <span className="w-5 h-5 flex items-center justify-center bg-blue-500 text-white rounded text-[8px] font-bold tracking-tighter shadow-sm">
          DOC
        </span>
      );
    }
    if (ext === 'csv' || ext === 'xlsx' || ext === 'xls') {
      return (
        <span className="w-5 h-5 flex items-center justify-center bg-emerald-600 text-white rounded text-[8px] font-bold tracking-tighter shadow-sm">
          XLS
        </span>
      );
    }
    return (
      <FileText className="w-4 h-4 text-slate-500" />
    );
  };

  return (
    <div className="min-h-screen bg-[#f3f4f7] flex items-center justify-center p-4 md:p-8">
      {/* Outer Card Container */}
      <div className="w-full max-w-[980px] bg-white rounded-[28px] shadow-[0_4px_30px_rgba(0,0,0,0.04)] border border-slate-200/70 overflow-hidden flex flex-col md:flex-row min-h-[580px]">
        
        {/* ================= LEFT SIDEBAR ================= */}
        <aside className="w-full md:w-[250px] p-6 border-b md:border-b-0 md:border-r border-slate-100 flex flex-col justify-between bg-white select-none">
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
              <div className="space-y-1.5 max-h-[220px] overflow-y-auto pr-1">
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
        <main className="flex-1 p-6 md:p-10 flex flex-col justify-between bg-white">
          <div>
            {/* Header */}
            <div className="mb-6">
              <h2 className="text-[22px] md:text-[24px] font-bold text-slate-900 tracking-tight">
                Upload your files
              </h2>
              <p className="text-[13px] text-slate-500 mt-1">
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

              {/* Text */}
              <h3 className="text-[17px] font-bold text-slate-900 mb-1">
                Drag and drop your files here
              </h3>
              <p className="text-[13px] text-slate-500 mb-4">
                or <span className="text-slate-700 font-medium underline underline-offset-2">browse files</span> from your computer
              </p>

              {/* Badge: Documents only */}
              <div className="inline-flex items-center justify-center mb-3">
                <span className="bg-[#d1fae5] text-[#065f46] text-[12px] font-semibold px-3 py-1 rounded-full">
                  Documents only
                </span>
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

          {/* Hyperautomation Agent Integration Hint */}
          <div className="mt-6 pt-4 border-t border-slate-100 flex items-center justify-between text-xs text-slate-400">
            <span className="flex items-center gap-1.5 text-slate-500 font-medium">
              <Sparkles className="w-3.5 h-3.5 text-amber-500" />
              Connected to Hyperautomation AI Agent Workflow
            </span>
            <span className="text-[11px] text-slate-400">Sprint 1–2 Deliverable</span>
          </div>
        </main>
      </div>
    </div>
  );
}
