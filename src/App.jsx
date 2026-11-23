import React, { useState, useEffect, useRef } from 'react';
import {
  FileText,
  Library,
  MessageSquare,
  Plus,
  CheckCircle2,
  AlertCircle,
  X,
  Trash2,
  Download,
  Database,
  RefreshCw,
  Loader2,
  HardDrive,
  Mic,
  MicOff,
  Paperclip,
  Send
} from 'lucide-react';

// List of allowed document and dataset extensions
const ALLOWED_EXTENSIONS = [
  'pdf', 'doc', 'docx', 'txt', 'md', 'rtf', 'odt',
  'ipynb', 'py', 'r',
  'csv', 'tsv', 'xlsx', 'xls', 'json', 'parquet', 'xml'
];

export default function App() {
  const [uploadedFiles, setUploadedFiles] = useState([]);
  const [stagedFiles, setStagedFiles] = useState([]);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState(null);
  const [successMessage, setSuccessMessage] = useState(null);
  const [activeTab, setActiveTab] = useState('chat');
  const [searchQuery, setSearchQuery] = useState('');
  const [promptText, setPromptText] = useState('');
  const [isRecording, setIsRecording] = useState(false);

  // Conversation & Agent State
  const [conversations, setConversations] = useState([]);
  const [activeConversationId, setActiveConversationId] = useState(null);
  const [messages, setMessages] = useState([]);

  const [dbStatus, setDbStatus] = useState({
    connected: false,
    checking: true,
    name: '',
    host: '',
    isAtlas: false
  });

  const fileInputRef = useRef(null);
  const speechRecognitionRef = useRef(null);
  const chatEndRef = useRef(null);

  useEffect(() => () => {
    speechRecognitionRef.current?.stop();
  }, []);

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, isSubmitting]);

  const toggleVoiceRecording = () => {
    if (isRecording) {
      speechRecognitionRef.current?.stop();
      return;
    }

    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRecognition) {
      setErrorMessage('Voice dictation is not supported in this browser. You can still type your prompt.');
      return;
    }

    const recognition = new SpeechRecognition();
    recognition.continuous = true;
    recognition.interimResults = false;
    recognition.lang = navigator.language || 'en-US';
    recognition.onstart = () => setIsRecording(true);
    recognition.onresult = (event) => {
      const transcript = Array.from(event.results)
        .slice(event.resultIndex)
        .filter((result) => result.isFinal)
        .map((result) => result[0].transcript.trim())
        .filter(Boolean)
        .join(' ');

      if (transcript) {
        setPromptText((current) => `${current}${current.trim() ? ' ' : ''}${transcript}`);
      }
    };
    recognition.onerror = (event) => {
      setIsRecording(false);
      setErrorMessage(
        event.error === 'not-allowed'
          ? 'Microphone access was denied. Allow microphone access in your browser to dictate a prompt.'
          : `Voice dictation stopped: ${event.error}. Please try again or type your prompt.`
      );
    };
    recognition.onend = () => setIsRecording(false);
    speechRecognitionRef.current = recognition;

    try {
      recognition.start();
      setErrorMessage(null);
    } catch (error) {
      setErrorMessage(`Could not start voice dictation: ${error.message}`);
    }
  };

  const getFileExtension = (filename) => {
    return filename.slice((filename.lastIndexOf('.') - 1 >>> 0) + 2).toLowerCase();
  };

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

  const fetchFiles = async () => {
    try {
      const res = await fetch('/api/files');
      if (res.ok) {
        const data = await res.json();
        if (data.success && Array.isArray(data.files)) {
          setUploadedFiles(data.files);
        }
      }
    } catch (err) {
      console.error('Failed to load files from database:', err);
    }
  };

  const fetchConversations = async () => {
    try {
      const res = await fetch('/api/chat');
      if (res.ok) {
        const data = await res.json();
        if (data.success && Array.isArray(data.conversations)) {
          setConversations(data.conversations);
        }
      }
    } catch {
      // Chat route may not be mounted yet
    }
  };

  useEffect(() => {
    checkHealth();
    fetchFiles();
    fetchConversations();
  }, []);

  // Validate selected files and stage them (do NOT upload until prompt is submitted)
  const handleStageFiles = (files) => {
    if (!files || files.length === 0) return;

    const rejectedFiles = [];
    const acceptedFiles = [];

    Array.from(files).forEach((file) => {
      const ext = getFileExtension(file.name);
      if (ALLOWED_EXTENSIONS.includes(ext)) {
        acceptedFiles.push(file);
      } else {
        rejectedFiles.push(file.name);
      }
    });

    if (rejectedFiles.length > 0) {
      setErrorMessage(
        'Invalid input: Enter only document or dataset files (PDF, DOC, DOCX, IPYNB, CSV, TXT, MD, etc.). Images, videos, and unsupported formats are not allowed.'
      );
    } else {
      setErrorMessage(null);
    }

    if (acceptedFiles.length > 0) {
      setStagedFiles((prev) => {
        const existingNames = new Set(prev.map((f) => `${f.name}-${f.size}`));
        const uniqueNew = acceptedFiles.filter((f) => !existingNames.has(`${f.name}-${f.size}`));
        return [...prev, ...uniqueNew];
      });
      setActiveTab('chat');
      if (!promptText.trim()) {
        setSuccessMessage(
          `${acceptedFiles.length} file(s) attached. Type what you want to generate in the prompt box and press Enter.`
        );
      }
    }
  };

  const removeStagedFile = (indexToRemove) => {
    setStagedFiles((prev) => prev.filter((_, idx) => idx !== indexToRemove));
  };

  const handleFileInputChange = (e) => {
    if (e.target.files && e.target.files.length > 0) {
      handleStageFiles(e.target.files);
      e.target.value = '';
    }
  };

  const triggerBrowse = () => {
    if (fileInputRef.current) {
      fileInputRef.current.click();
    }
  };

  // Submit prompt + any staged files (triggered by Enter key or Send prompt button)
  const handleSubmitWorkflow = async () => {
    const trimmedPrompt = promptText.trim();

    if (!trimmedPrompt) {
      setErrorMessage('Prompt is required: Please describe what you want to generate or analyze before submitting.');
      return;
    }

    if (isSubmitting) return;

    try {
      setIsSubmitting(true);
      setErrorMessage(null);
      setSuccessMessage(null);

      let newlyUploadedIds = [];

      // 1. Upload staged files to MongoDB first (only now that prompt is provided)
      if (stagedFiles.length > 0) {
        const formData = new FormData();
        stagedFiles.forEach((file) => {
          formData.append('files', file);
        });

        const uploadRes = await fetch('/api/files/upload', {
          method: 'POST',
          body: formData
        });
        const uploadResult = await uploadRes.json();

        if (!uploadRes.ok || !uploadResult.success) {
          throw new Error(uploadResult.message || 'Failed to upload attached files to MongoDB.');
        }

        newlyUploadedIds = (uploadResult.files || []).map((f) => f.id);
        setStagedFiles([]);
        await fetchFiles();
        await checkHealth();
      }

      // Optimistically render user message in chat
      const userMsg = {
        role: 'user',
        content: trimmedPrompt,
        attachedNames: stagedFiles.map((f) => f.name)
      };
      setMessages((prev) => [...prev, userMsg]);
      setPromptText('');

      // 2. Send prompt + fileIds to backend AI Agent (/api/chat)
      const chatRes = await fetch('/api/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          prompt: trimmedPrompt,
          conversationId: activeConversationId,
          fileIds: newlyUploadedIds
        })
      });

      const chatData = await chatRes.json();

      if (!chatRes.ok || !chatData.success) {
        throw new Error(chatData.detail || chatData.message || 'Agent failed to process your prompt.');
      }

      if (chatData.conversation?._id) {
        setActiveConversationId(chatData.conversation._id);
      }

      if (Array.isArray(chatData.conversation?.messages)) {
        setMessages(chatData.conversation.messages);
      } else if (chatData.reply) {
        setMessages((prev) => [
          ...prev,
          { role: 'assistant', content: chatData.reply, workflowMeta: chatData.meta }
        ]);
      }

      if (chatData.generatedPdf) {
        await fetchFiles();
      }

      await fetchConversations();
    } catch (err) {
      console.error('Workflow submission error:', err);
      setErrorMessage(err.message || 'Unable to reach backend server.');
    } finally {
      setIsSubmitting(false);
    }
  };

  // Submit on Enter (allow Shift+Enter for new lines)
  const handlePromptKeyDown = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSubmitWorkflow();
    }
  };

  const handleLoadConversation = async (id) => {
    try {
      const res = await fetch(`/api/chat/${id}`);
      const data = await res.json();
      if (res.ok && data.success && data.conversation) {
        setActiveConversationId(data.conversation._id);
        setMessages(data.conversation.messages || []);
        setActiveTab('chat');
      }
    } catch {
      setErrorMessage('Failed to load conversation history.');
    }
  };

  const handleNewChat = () => {
    setActiveConversationId(null);
    setMessages([]);
    setPromptText('');
    setStagedFiles([]);
    setErrorMessage(null);
    setSuccessMessage(null);
    setActiveTab('chat');
  };

  const handleDeleteFile = async (id, name) => {
    try {
      const res = await fetch(`/api/files/${id}`, { method: 'DELETE' });
      const data = await res.json();
      if (res.ok && data.success) {
        setUploadedFiles((prev) => prev.filter((f) => f.id !== id));
        setSuccessMessage(`File "${name}" removed from MongoDB.`);
      } else {
        setErrorMessage(data.message || 'Failed to delete file from database.');
      }
    } catch {
      setErrorMessage('Failed to connect to database to delete file.');
    }
  };

  const handleClearAll = async () => {
    if (uploadedFiles.length === 0) return;
    if (!window.confirm('Are you sure you want to delete all saved files from MongoDB?')) return;

    try {
      const res = await fetch('/api/files', { method: 'DELETE' });
      const data = await res.json();
      if (res.ok && data.success) {
        setUploadedFiles([]);
        setSuccessMessage('All files deleted from MongoDB.');
      } else {
        setErrorMessage(data.message || 'Failed to clear files.');
      }
    } catch {
      setErrorMessage('Failed to connect to database to clear files.');
    }
  };

  const handleDownload = (id) => {
    window.open(`/api/files/${id}/download`, '_blank');
  };

  const renderFileIcon = (type) => {
    const ext = (type || '').toLowerCase();
    if (ext === 'pdf') {
      return (
        <span className="w-8 h-8 flex items-center justify-center bg-[#edf1f7] text-[#53627a] rounded-lg text-[8px] font-bold tracking-tight">
          PDF
        </span>
      );
    }
    if (ext === 'ipynb' || ext === 'py' || ext === 'r') {
      return (
        <span className="w-8 h-8 flex items-center justify-center bg-[#eaf0f7] text-[#526783] rounded-lg font-bold text-xs">
          &lt;/&gt;
        </span>
      );
    }
    if (ext === 'doc' || ext === 'docx') {
      return (
        <span className="w-8 h-8 flex items-center justify-center bg-[#edf1f7] text-[#53627a] rounded-lg text-[8px] font-bold tracking-tight">
          DOC
        </span>
      );
    }
    if (ext === 'csv' || ext === 'xlsx' || ext === 'xls') {
      return (
        <span className="w-8 h-8 flex items-center justify-center bg-[#eaf0f7] text-[#526783] rounded-lg text-[8px] font-bold tracking-tight">
          XLS
        </span>
      );
    }
    if (ext === 'json') {
      return (
        <span className="w-8 h-8 flex items-center justify-center bg-[#eff1f5] text-[#657187] rounded-lg text-[8px] font-bold tracking-tight">
          JSON
        </span>
      );
    }
    return <FileText className="w-4 h-4 text-slate-500" />;
  };

  const filteredFiles = uploadedFiles.filter((f) =>
    f.name.toLowerCase().includes(searchQuery.toLowerCase())
  );

  const canSubmit = promptText.trim().length > 0 && !isSubmitting;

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
              <p className="text-[10px] text-[#8994a4] mt-0.5">Document workspace</p>
            </div>
          </div>

          {/* + New chat / attach files button */}
          <button
            onClick={handleNewChat}
            disabled={isSubmitting}
            className="w-full bg-[#172033] hover:bg-[#26324a] transition-all text-white text-[13px] font-semibold py-3 px-4 rounded-xl flex items-center justify-center gap-2 shadow-[0_10px_24px_rgba(23,32,51,0.18)] cursor-pointer mb-7 disabled:opacity-50"
          >
            <Plus className="w-4 h-4 text-white stroke-[2.5]" />
            <span>New task</span>
          </button>

          {/* WORKSPACE Section */}
          <div className="mb-6">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 block px-1 mb-2">
              WORKSPACE
            </span>
            <nav className="space-y-0.5">
              <button
                onClick={() => setActiveTab('chat')}
                className={`w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-[13px] font-medium transition-colors ${
                  activeTab === 'chat'
                    ? 'bg-[#e9eef6] text-[#172033] font-semibold'
                    : 'text-[#68718a] hover:bg-[#f2f4f8]'
                }`}
              >
                <MessageSquare className="w-4 h-4 text-slate-500 stroke-[1.8]" />
                <span>Chat</span>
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

          <section className="mt-8">
            <p className="px-1 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
              Chat history
            </p>
            {conversations.length === 0 ? (
              <div className="mt-3 rounded-xl border border-[#e4e9f0] bg-[#f7f9fc] px-3 py-4">
                <div className="mb-2 flex h-8 w-8 items-center justify-center rounded-lg bg-white text-[#71839d] shadow-sm">
                  <MessageSquare className="h-4 w-4" />
                </div>
                <p className="text-[12px] font-semibold text-[#526078]">No conversations yet</p>
                <p className="mt-1 text-[10px] leading-4 text-[#929cac]">
                  Your recent conversations will appear here.
                </p>
              </div>
            ) : (
              <div className="mt-2 space-y-1 max-h-48 overflow-y-auto">
                {conversations.map((conv) => (
                  <button
                    key={conv._id}
                    onClick={() => handleLoadConversation(conv._id)}
                    className={`w-full text-left px-3 py-2 rounded-lg text-[12px] truncate transition-colors ${
                      activeConversationId === conv._id
                        ? 'bg-[#e9eef6] text-[#172033] font-semibold'
                        : 'text-[#68718a] hover:bg-[#f2f4f8]'
                    }`}
                  >
                    {conv.title}
                  </button>
                ))}
              </div>
            )}
          </section>
        </div>

        {/* Database & User Badge */}
        <div className="pt-4 border-t border-[#e1e6ee] mt-6 space-y-3">
          <div
            className={`flex items-center gap-2 px-2.5 py-1.5 rounded-xl border text-[11px] font-medium transition-colors ${
              dbStatus.connected
                ? 'bg-[#f1f5fb] border-[#dce5f1] text-[#526783]'
                : 'bg-[#f6f3ed] border-[#ebe3d5] text-[#857149]'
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
                dbStatus.connected ? 'bg-[#4f7db8] animate-pulse' : 'bg-[#c28a3a]'
              }`}
            />
          </div>

          <div className="flex items-center gap-2">
            <div className="w-7 h-7 rounded-full bg-[#e6eef9] text-[#42628b] font-bold text-xs flex items-center justify-center">
              VK
            </div>
            <div className="leading-tight">
              <p className="text-[12px] font-semibold text-slate-800">Vishali K</p>
              <p className="text-[10px] text-slate-400">Personal workspace</p>
            </div>
          </div>
        </div>
      </aside>

      {/* ================= MAIN CONTENT AREA ================= */}
      <main className="flex-1 h-full overflow-y-auto p-5 pt-7 md:p-9 md:pt-10 lg:p-10 flex flex-col justify-between bg-[#f3f5f9]">
        <div className="max-w-5xl w-full mx-auto flex-1 flex flex-col justify-start">
          {/* Header */}
          <div className="flex flex-col md:flex-row md:items-center justify-between gap-3 mb-7">
            <div>
              <h2 className="text-[24px] md:text-[32px] font-bold text-[#172033] tracking-[-0.03em]">
                {activeTab === 'chat' ? 'Your workspace' : 'File library'}
              </h2>
              <p className="text-[13px] text-[#788397] mt-1.5">
                {activeTab === 'chat'
                  ? 'Describe what you want to generate, attach files if needed, and press Enter.'
                  : `Manage and download all ${uploadedFiles.length} file(s) saved in MongoDB.`}
              </p>
            </div>

            <div className="flex items-center gap-2 shrink-0">
              <span
                className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-[11px] font-semibold ${
                  dbStatus.connected
                    ? 'bg-[#edf4ff] text-[#526783] border border-[#d8e5f5]'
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
            <div className="mb-4 bg-red-50 border border-red-200 text-red-700 px-4 py-3 rounded-2xl flex items-start justify-between shadow-xs">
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
            <div className="mb-4 bg-[#eef6ff] border border-[#d6e5f8] text-[#456486] px-4 py-3 rounded-2xl flex items-center justify-between shadow-sm">
              <div className="flex items-center gap-2.5 text-[13px] font-medium">
                <CheckCircle2 className="w-4 h-4 text-[#4f7db8] shrink-0" />
                <span>{successMessage}</span>
              </div>
              <button
                onClick={() => setSuccessMessage(null)}
                className="text-[#8298b4] hover:text-[#456486] p-1"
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

          {activeTab === 'chat' && (
            <div className="flex-1 flex flex-col justify-between gap-4">
              {/* Conversation Messages Feed */}
              {messages.length > 0 && (
                <div className="space-y-4 mb-4 max-h-[52vh] overflow-y-auto pr-1">
                  {messages.map((msg, index) => (
                    <div
                      key={index}
                      className={`rounded-2xl p-4 md:p-5 ${
                        msg.role === 'user'
                          ? 'bg-[#172033] text-white ml-auto max-w-2xl shadow-sm'
                          : 'bg-white border border-[#dce4ef] text-[#172033] mr-auto max-w-3xl shadow-[0_8px_24px_rgba(23,32,51,0.05)]'
                      }`}
                    >
                      <div className="text-[10px] font-semibold uppercase tracking-wider opacity-60 mb-1.5">
                        {msg.role === 'user' ? 'You' : 'FileSpace Agent'}
                      </div>
                      <div className="text-[14px] leading-relaxed whitespace-pre-wrap">
                        {msg.content}
                      </div>

                      {/* Inline Pie Charts & Bar Graphs */}
                      {msg.workflowMeta?.charts?.length > 0 && (
                        <div className="mt-4 grid grid-cols-1 md:grid-cols-2 gap-3">
                          {msg.workflowMeta.charts.map((chart, chIdx) => (
                            <div
                              key={chart.id || chIdx}
                              className="rounded-xl border border-[#dce4ef] bg-[#f8fafd] p-3"
                            >
                              <p className="text-[11px] font-semibold text-[#172033] mb-2">
                                {chart.title}
                              </p>
                              {chart.imageBase64 && (
                                <img
                                  src={chart.imageBase64}
                                  alt={chart.title}
                                  className="w-full h-auto rounded-lg bg-white border border-slate-100"
                                />
                              )}
                            </div>
                          ))}
                        </div>
                      )}

                      {/* Downloadable PDF Report Card */}
                      {msg.workflowMeta?.generatedPdf?.downloadUrl && (
                        <div className="mt-4 flex items-center justify-between gap-3 rounded-xl border border-[#c7daf5] bg-[#eef5ff] px-3.5 py-2.5">
                          <div className="flex items-center gap-2.5 truncate">
                            <span className="w-8 h-8 shrink-0 flex items-center justify-center rounded-lg bg-[#172033] text-white text-[9px] font-bold">
                              PDF
                            </span>
                            <div className="truncate">
                              <p className="text-[12px] font-semibold text-[#172033] truncate">
                                {msg.workflowMeta.generatedPdf.fileName}
                              </p>
                              <p className="text-[10px] text-[#526783]">
                                Complete report with charts · Ready to download
                              </p>
                            </div>
                          </div>
                          <a
                            href={msg.workflowMeta.generatedPdf.downloadUrl}
                            download={msg.workflowMeta.generatedPdf.fileName}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex items-center gap-1.5 shrink-0 rounded-lg bg-[#172033] hover:bg-[#26324a] px-3 py-1.5 text-[11px] font-semibold text-white transition-colors shadow-xs"
                          >
                            <Download className="w-3.5 h-3.5" />
                            <span>Download PDF</span>
                          </a>
                        </div>
                      )}

                      {msg.workflowMeta?.citations?.length > 0 && (
                        <div className="mt-3 pt-2.5 border-t border-slate-100 flex flex-wrap gap-1.5">
                          {msg.workflowMeta.citations.map((cite, cIdx) => (
                            <span
                              key={cIdx}
                              className="text-[10px] font-medium bg-[#eef4fc] text-[#42628b] px-2 py-0.5 rounded-md"
                            >
                              {cite}
                            </span>
                          ))}
                        </div>
                      )}
                    </div>
                  ))}
                  {isSubmitting && (
                    <div className="bg-white border border-[#dce4ef] text-[#526783] rounded-2xl p-4 max-w-md flex items-center gap-2.5 text-[13px]">
                      <Loader2 className="w-4 h-4 animate-spin text-[#4f7db8]" />
                      <span>Extracting documents, generating charts & building report...</span>
                    </div>
                  )}
                  <div ref={chatEndRef} />
                </div>
              )}

              {/* Prompt Input Box (Prompt Required + Enter to Submit) */}
              <section className="mb-6 rounded-[22px] border border-[#dce4ef] bg-white p-4 md:p-5 shadow-[0_16px_40px_rgba(23,32,51,0.07)]">
                <div className="flex items-center justify-between mb-2">
                  <label
                    htmlFor="task-prompt"
                    className="block text-[11px] font-semibold uppercase tracking-[0.12em] text-[#7d899b]"
                  >
                    Your prompt <span className="text-red-500">*</span>
                  </label>
                  <span className="text-[11px] text-[#98a3b3]">
                    Press <strong>Enter</strong> to submit · <strong>Shift + Enter</strong> for new line
                  </span>
                </div>

                {/* Staged / Attached File Chips (Pending Prompt Submission) */}
                {stagedFiles.length > 0 && (
                  <div className="mb-3 flex flex-wrap gap-2">
                    {stagedFiles.map((file, idx) => (
                      <span
                        key={`${file.name}-${idx}`}
                        className="inline-flex items-center gap-1.5 rounded-lg bg-[#eef4fc] border border-[#d6e4f7] px-2.5 py-1 text-[11px] font-medium text-[#2c4669]"
                      >
                        <FileText className="w-3.5 h-3.5 text-[#4f7db8]" />
                        <span className="max-w-[180px] truncate">{file.name}</span>
                        <button
                          type="button"
                          onClick={() => removeStagedFile(idx)}
                          className="text-[#7891b2] hover:text-red-600 ml-0.5"
                          title="Remove attached file"
                        >
                          <X className="w-3 h-3" />
                        </button>
                      </span>
                    ))}
                  </div>
                )}

                <textarea
                  id="task-prompt"
                  value={promptText}
                  onChange={(event) => setPromptText(event.target.value)}
                  onKeyDown={handlePromptKeyDown}
                  placeholder="Required: Describe what you want to generate or analyze from your files..."
                  rows={3}
                  className="w-full resize-none bg-transparent px-0 py-1 text-[14px] leading-6 text-[#172033] placeholder:text-[#a0a9b7] focus:outline-none"
                />

                <div className="mt-3 flex flex-wrap items-center justify-between gap-3 border-t border-[#edf0f4] pt-3">
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={triggerBrowse}
                      disabled={isSubmitting}
                      className="inline-flex items-center gap-2 rounded-lg px-3 py-2 text-[12px] font-medium text-[#68768b] transition-colors hover:bg-[#f3f6fa] hover:text-[#263b5b] disabled:opacity-50"
                      aria-label="Attach files"
                    >
                      <Paperclip className="h-4 w-4" />
                      {stagedFiles.length > 0 ? `Attach more (${stagedFiles.length})` : 'Add files'}
                    </button>
                    <button
                      type="button"
                      onClick={toggleVoiceRecording}
                      className={`inline-flex items-center gap-2 rounded-lg px-3 py-2 text-[12px] font-medium transition-colors ${
                        isRecording
                          ? 'bg-[#fff0f0] text-[#b74747] hover:bg-[#ffe7e7]'
                          : 'text-[#68768b] hover:bg-[#f3f6fa] hover:text-[#263b5b]'
                      }`}
                      aria-label={isRecording ? 'Stop voice dictation' : 'Start voice dictation'}
                      aria-pressed={isRecording}
                    >
                      {isRecording ? <MicOff className="h-4 w-4" /> : <Mic className="h-4 w-4" />}
                      {isRecording ? 'Stop dictation' : 'Record'}
                      {isRecording && <span className="h-2 w-2 animate-pulse rounded-full bg-[#c75151]" />}
                    </button>
                  </div>

                  <button
                    type="button"
                    onClick={handleSubmitWorkflow}
                    disabled={!canSubmit}
                    title={
                      !promptText.trim()
                        ? 'Type a prompt first to submit'
                        : 'Submit prompt and attached files (Enter)'
                    }
                    className={`inline-flex items-center gap-2 rounded-xl bg-[#172033] px-4 py-2.5 text-[12px] font-semibold text-white transition-all ${
                      canSubmit
                        ? 'hover:bg-[#26324a] cursor-pointer shadow-sm'
                        : 'cursor-not-allowed opacity-45'
                    }`}
                  >
                    {isSubmitting ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    ) : (
                      <Send className="h-3.5 w-3.5" />
                    )}
                    {isSubmitting ? 'Processing...' : 'Send prompt'}
                  </button>
                </div>
              </section>
            </div>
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
                  onClick={handleClearAll}
                  disabled={uploadedFiles.length === 0}
                  className="flex items-center gap-1.5 rounded-xl border border-[#e4e8ef] bg-white px-3 py-3 text-[12px] font-semibold text-[#788397] transition-colors hover:border-[#f0d7d7] hover:bg-[#fff8f8] hover:text-[#b74747] disabled:cursor-not-allowed disabled:opacity-40"
                  title="Clear all saved files"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                  <span className="hidden sm:inline">Clear all</span>
                </button>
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