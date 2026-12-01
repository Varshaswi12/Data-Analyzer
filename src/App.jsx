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
  Send,
  ChevronDown,
  ChevronRight,
  XCircle,
  Pencil,
  LogOut
} from 'lucide-react';
import LoginPage from './components/LoginPage';

// List of allowed document and dataset extensions
const ALLOWED_EXTENSIONS = [
  'pdf', 'doc', 'docx', 'txt', 'md', 'rtf', 'odt',
  'ipynb', 'py', 'r',
  'csv', 'tsv', 'xlsx', 'xls', 'json', 'parquet', 'xml'
];

// Helper to format **bold** and [Source] inline tags cleanly
function renderInlineFormatting(text) {
  const tokens = text.split(/(\*\*[^*]+\*\*|\[[^\]]+\.(?:xlsx|xls|csv|pdf|docx|doc|txt|json|ipynb)[^\]]*\])/gi);
  return tokens.map((part, i) => {
    if (part.startsWith('**') && part.endsWith('**')) {
      return (
        <strong key={i} className="font-semibold text-[#0f172a]">
          {part.slice(2, -2)}
        </strong>
      );
    }
    if (part.startsWith('[') && part.endsWith(']')) {
      return (
        <span
          key={i}
          className="inline-block mx-0.5 px-1.5 py-0.5 rounded bg-[#eef4fc] text-[#3b5984] text-[11px] font-medium align-baseline"
        >
          {part.slice(1, -1)}
        </span>
      );
    }
    return <React.Fragment key={i}>{part}</React.Fragment>;
  });
}

// Renders Markdown sections, styled tables, bullet lists, and INLINE [[CHART:id]] cards
function RichReportRenderer({ content = '', charts = [] }) {
  const chartMap = new Map();
  (charts || []).forEach((ch, idx) => {
    const id = ch.id || `chart_${idx + 1}`;
    chartMap.set(id, ch);
  });

  const renderedIds = new Set();
  const blocks = content.split(/(\[\[CHART:[^\]]+\]\])/g);

  const renderMarkdownSegment = (segment, segKey) => {
    const lines = segment.split('\n');
    const elements = [];
    let i = 0;

    while (i < lines.length) {
      const line = lines[i];
      const trimmed = line.trim();

      if (!trimmed) {
        i++;
        continue;
      }

      // Markdown Table
      if (trimmed.startsWith('|')) {
        const tableLines = [];
        while (i < lines.length && lines[i].trim().startsWith('|')) {
          tableLines.push(lines[i].trim());
          i++;
        }

        const parsedRows = tableLines
          .map((rowStr) =>
            rowStr
              .replace(/^\|/, '')
              .replace(/\|$/, '')
              .split('|')
              .map((c) => c.trim())
          )
          .filter((cells) => !cells.every((c) => /^:?-{2,}:?$/.test(c)));

        if (parsedRows.length > 0) {
          const headers = parsedRows[0];
          const bodyRows = parsedRows.slice(1);
          elements.push(
            <div
              key={`${segKey}-tbl-${i}`}
              className="my-3.5 overflow-x-auto rounded-xl border border-[#dce4ef] shadow-2xs"
            >
              <table className="min-w-full border-collapse text-left text-[12px]">
                <thead>
                  <tr className="bg-[#172033] text-white">
                    {headers.map((h, hIdx) => (
                      <th
                        key={hIdx}
                        className="px-3 py-2.5 font-semibold tracking-tight whitespace-nowrap border-r border-slate-700/60 last:border-r-0"
                      >
                        {h.replace(/\*\*/g, '')}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#e6ecf4] bg-white">
                  {bodyRows.map((row, rIdx) => {
                    const isTotalRow = row.some((c) => /\*\*total\*\*/i.test(c) || /^total$/i.test(c));
                    return (
                      <tr
                        key={rIdx}
                        className={
                          isTotalRow
                            ? 'bg-[#eef4fc] font-semibold text-[#172033]'
                            : rIdx % 2 === 1
                            ? 'bg-[#f9fbfd]'
                            : 'bg-white'
                        }
                      >
                        {row.map((cell, cIdx) => (
                          <td
                            key={cIdx}
                            className="px-3 py-2 text-[#1e293b] border-r border-[#eef2f7] last:border-r-0 whitespace-nowrap"
                          >
                            {renderInlineFormatting(cell)}
                          </td>
                        ))}
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          );
        }
        continue;
      }

      // Headings
      if (trimmed.startsWith('#### ')) {
        elements.push(
          <h4 key={`${segKey}-h4-${i}`} className="text-[13.5px] font-bold text-[#1e293b] mt-4 mb-1.5">
            {renderInlineFormatting(trimmed.slice(5))}
          </h4>
        );
        i++;
        continue;
      }
      if (trimmed.startsWith('### ')) {
        elements.push(
          <h3
            key={`${segKey}-h3-${i}`}
            className="text-[15px] font-bold text-[#172033] mt-5 mb-2 pb-1 border-b border-[#e8eef6]"
          >
            {renderInlineFormatting(trimmed.slice(4))}
          </h3>
        );
        i++;
        continue;
      }
      if (trimmed.startsWith('## ')) {
        elements.push(
          <h2 key={`${segKey}-h2-${i}`} className="text-[16.5px] font-bold text-[#172033] mt-5 mb-2">
            {renderInlineFormatting(trimmed.slice(3))}
          </h2>
        );
        i++;
        continue;
      }

      // Bullet list group
      if (trimmed.startsWith('- ') || trimmed.startsWith('* ')) {
        const items = [];
        while (
          i < lines.length &&
          (lines[i].trim().startsWith('- ') || lines[i].trim().startsWith('* '))
        ) {
          items.push(lines[i].trim().slice(2));
          i++;
        }
        elements.push(
          <ul key={`${segKey}-ul-${i}`} className="my-2.5 space-y-1.5 pl-4 list-disc marker:text-[#4f7db8]">
            {items.map((item, liIdx) => (
              <li key={liIdx} className="text-[13.5px] leading-relaxed text-[#273449]">
                {renderInlineFormatting(item)}
              </li>
            ))}
          </ul>
        );
        continue;
      }

      // Numbered list group
      if (/^\d+\.\s+/.test(trimmed)) {
        const items = [];
        while (i < lines.length && /^\d+\.\s+/.test(lines[i].trim())) {
          items.push(lines[i].trim().replace(/^\d+\.\s+/, ''));
          i++;
        }
        elements.push(
          <ol key={`${segKey}-ol-${i}`} className="my-2.5 space-y-1.5 pl-5 list-decimal marker:font-semibold marker:text-[#4f7db8]">
            {items.map((item, liIdx) => (
              <li key={liIdx} className="text-[13.5px] leading-relaxed text-[#273449]">
                {renderInlineFormatting(item)}
              </li>
            ))}
          </ol>
        );
        continue;
      }

      // Regular paragraph
      elements.push(
        <p key={`${segKey}-p-${i}`} className="text-[13.5px] leading-relaxed text-[#273449] my-2">
          {renderInlineFormatting(trimmed)}
        </p>
      );
      i++;
    }

    return elements;
  };

  const renderChartCard = (chart, key) => (
    <div
      key={key}
      className="my-4 rounded-xl border border-[#d6e2f2] bg-[#f8fafd] p-3.5 shadow-2xs max-w-xl"
    >
      <div className="flex items-center justify-between mb-2">
        <p className="text-[12px] font-bold text-[#172033]">{chart.title}</p>
        <span className="text-[10px] font-semibold uppercase tracking-wider text-[#5b708f] bg-white border border-[#e1e8f2] px-2 py-0.5 rounded-md">
          {chart.type || 'chart'}
        </span>
      </div>
      {chart.imageBase64 && (
        <img
          src={chart.imageBase64}
          alt={chart.title}
          className="w-full h-auto rounded-lg bg-white border border-slate-100"
        />
      )}
    </div>
  );

  return (
    <div>
      {blocks.map((block, idx) => {
        const match = block.match(/^\[\[CHART:([^\]]+)\]\]$/);
        if (match) {
          const cid = match[1].trim();
          const chartObj = chartMap.get(cid);
          if (chartObj) {
            renderedIds.add(cid);
            return renderChartCard(chartObj, `inline-chart-${cid}-${idx}`);
          }
          return null;
        }
        return <React.Fragment key={`seg-${idx}`}>{renderMarkdownSegment(block, `seg-${idx}`)}</React.Fragment>;
      })}

      {/* Fallback only for older saved messages that predated inline [[CHART:...]] anchors */}
      {charts &&
        charts
          .filter((ch, idx) => !renderedIds.has(ch.id || `chart_${idx + 1}`))
          .map((ch, idx) => renderChartCard(ch, `fallback-chart-${idx}`))}
    </div>
  );
}

// Reusable ChatGPT-style collapsible execution dropdown component
function ExecutionDropdown({
  steps = [],
  totalSeconds = null,
  isRunning = false,
  activeElapsed = '0.0',
  hasError = false
}) {
  const [isOpen, setIsOpen] = useState(false);

  if (!steps || steps.length === 0) return null;

  const runningStep = steps.find((s) => s.status === 'running');
  const failedStep = steps.find((s) => s.status === 'failed');
  const lastStep = steps[steps.length - 1];

  let headerText = '';
  if (isRunning && runningStep) {
    headerText = `${runningStep.label} (${activeElapsed}s)`;
  } else if (failedStep || hasError) {
    headerText = `Failed at "${failedStep ? failedStep.label.replace(/^Failed:\s*/i, '') : lastStep?.label}"${
      totalSeconds != null ? ` • ${totalSeconds}s` : ''
    }`;
  } else {
    headerText = `Completed ${steps.length} step${steps.length > 1 ? 's' : ''}${
      totalSeconds != null ? ` in ${totalSeconds}s` : ''
    }`;
  }

  return (
    <div className="mb-2.5">
      <button
        type="button"
        onClick={() => setIsOpen((prev) => !prev)}
        className={`inline-flex items-center gap-1.5 rounded-lg px-2 py-1 text-[11.5px] font-medium transition-colors cursor-pointer ${
          failedStep || hasError
            ? 'text-red-600 hover:bg-red-50/80'
            : 'text-[#64748b] hover:bg-[#f1f5f9] hover:text-[#1e293b]'
        }`}
      >
        {isRunning ? (
          <Loader2 className="w-3.5 h-3.5 animate-spin text-[#4f7db8] shrink-0" />
        ) : failedStep || hasError ? (
          <XCircle className="w-3.5 h-3.5 text-red-500 shrink-0" />
        ) : null}

        <span className={isRunning ? 'animate-pulse font-semibold text-[#334155]' : ''}>
          {headerText}
        </span>

        {isOpen ? (
          <ChevronDown className="w-3.5 h-3.5 opacity-70 shrink-0" />
        ) : (
          <ChevronRight className="w-3.5 h-3.5 opacity-70 shrink-0" />
        )}
      </button>

      {isOpen && (
        <div className="mt-1.5 ml-1 pl-3 border-l-2 border-[#e2e8f0] space-y-1.5 py-1">
          {steps.map((step, idx) => {
            const isStepRunning = step.status === 'running';
            const isStepFailed = step.status === 'failed';
            return (
              <div key={step.stepId || idx} className="text-[11.5px]">
                <div className="flex items-center justify-between gap-4">
                  <div className="flex items-center gap-2 truncate">
                    {isStepRunning ? (
                      <Loader2 className="w-3 h-3 animate-spin text-[#4f7db8] shrink-0" />
                    ) : isStepFailed ? (
                      <XCircle className="w-3 h-3 text-red-500 shrink-0" />
                    ) : (
                      <CheckCircle2 className="w-3 h-3 text-[#2d6a4f] shrink-0" />
                    )}
                    <span
                      className={`truncate ${
                        isStepFailed
                          ? 'font-semibold text-red-600'
                          : isStepRunning
                          ? 'font-semibold text-[#1e293b]'
                          : 'text-[#475569]'
                      }`}
                    >
                      {step.label}
                    </span>
                  </div>

                  <span
                    className={`shrink-0 font-mono text-[10.5px] ${
                      isStepFailed
                        ? 'text-red-600 font-semibold'
                        : isStepRunning
                        ? 'text-[#2b5ea8] font-semibold'
                        : 'text-[#64748b]'
                    }`}
                  >
                    {isStepRunning ? `${activeElapsed}s...` : `${step.duration}s`}
                  </span>
                </div>

                {isStepFailed && step.error && (
                  <p className="mt-1 ml-5 text-[11px] text-red-600 bg-red-50 border border-red-100 rounded-md px-2 py-1">
                    {step.error}
                  </p>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

export default function App() {
  // Authentication State
  const [currentUser, setCurrentUser] = useState(() => {
    try {
      const saved = localStorage.getItem('filespace_user');
      return saved ? JSON.parse(saved) : null;
    } catch {
      return null;
    }
  });
  const [authToken, setAuthToken] = useState(() => localStorage.getItem('filespace_token') || null);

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

  // Inline Prompt Edit State (ChatGPT / Gemini style)
  const [editingIndex, setEditingIndex] = useState(null);
  const [editingText, setEditingText] = useState('');

  // Live Task Execution & Timestamp Tracking
  const [liveSteps, setLiveSteps] = useState([]);
  const [activeStepStart, setActiveStepStart] = useState(null);
  const [nowTick, setNowTick] = useState(Date.now());

  const fileInputRef = useRef(null);
  const speechRecognitionRef = useRef(null);
  const chatEndRef = useRef(null);

  useEffect(() => () => {
    speechRecognitionRef.current?.stop();
  }, []);

  useEffect(() => {
    if (editingIndex === null) {
      chatEndRef.current?.scrollIntoView({ behavior: 'smooth' });
    }
  }, [messages, isSubmitting, liveSteps, editingIndex]);

  // Live 100ms ticker for active task elapsed time
  useEffect(() => {
    if (!isSubmitting) return;
    const interval = setInterval(() => {
      setNowTick(Date.now());
    }, 100);
    return () => clearInterval(interval);
  }, [isSubmitting]);

  const handleAuthSuccess = (user, token) => {
    setCurrentUser(user);
    setAuthToken(token);
  };

  const handleLogout = () => {
    localStorage.removeItem('filespace_token');
    localStorage.removeItem('filespace_user');
    setCurrentUser(null);
    setAuthToken(null);
    setUploadedFiles([]);
    setConversations([]);
    setActiveConversationId(null);
    setMessages([]);
    setStagedFiles([]);
    setEditingIndex(null);
    setEditingText('');
    setErrorMessage(null);
    setSuccessMessage(null);
  };

  // Authenticated fetch wrapper that automatically injects JWT and handles 401 session expiry
  const authFetch = async (url, options = {}) => {
    const token = localStorage.getItem('filespace_token');
    const headers = {
      ...(options.headers || {}),
      ...(token ? { Authorization: `Bearer ${token}` } : {})
    };
    const res = await fetch(url, { ...options, headers });
    if (res.status === 401) {
      handleLogout();
    }
    return res;
  };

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

  const fetchFiles = async () => {
    try {
      const res = await authFetch('/api/files/');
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
      const res = await authFetch('/api/chat/');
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
    if (!currentUser || !authToken) return;
    fetchFiles();
    fetchConversations();
  }, [currentUser, authToken]);

  // Show Login / Sign Up page if user is not logged in
  if (!currentUser || !authToken) {
    return <LoginPage onAuthSuccess={handleAuthSuccess} />;
  }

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

  const startEditingMessage = (index, currentContent) => {
    if (isSubmitting) return;
    setEditingIndex(index);
    setEditingText(currentContent);
    setErrorMessage(null);
  };

  const cancelEditingMessage = () => {
    setEditingIndex(null);
    setEditingText('');
  };

  // Submit new prompt OR edited prompt (with editIndex)
  const handleSubmitWorkflow = async (overridePrompt = null, editIndex = null) => {
    const rawPrompt = overridePrompt !== null ? overridePrompt : promptText;
    const trimmedPrompt = rawPrompt.trim();

    if (!trimmedPrompt) {
      setErrorMessage('Prompt is required: Please describe what you want to generate or analyze before submitting.');
      return;
    }

    if (isSubmitting) return;

    let trackedSteps = [];
    let currentUploadStart = null;

    try {
      setIsSubmitting(true);
      setErrorMessage(null);
      setSuccessMessage(null);
      setLiveSteps([]);

      const isEditing = editIndex !== null && editIndex >= 0;
      const originalTargetMsg = isEditing ? messages[editIndex] : null;
      const inheritedFileIds = isEditing ? (originalTargetMsg?.fileIds || []) : [];
      const inheritedAttachments = isEditing
        ? (originalTargetMsg?.attachments?.length > 0
            ? originalTargetMsg.attachments
            : (originalTargetMsg?.attachedNames || []).map((name) => ({
                originalName: name,
                extension: getFileExtension(name)
              })))
        : [];

      let newlyUploadedIds = [...inheritedFileIds];
      const filesToUpload = isEditing ? [] : [...stagedFiles];

      const initialAttachments = isEditing
        ? inheritedAttachments
        : filesToUpload.map((f) => ({
            originalName: f.name,
            extension: getFileExtension(f.name)
          }));

      const userMsg = {
        role: 'user',
        content: trimmedPrompt,
        fileIds: newlyUploadedIds,
        attachments: initialAttachments,
        attachedNames: initialAttachments.map((a) => a.originalName)
      };

      if (isEditing) {
        setMessages((prev) => [...prev.slice(0, editIndex), userMsg]);
        setEditingIndex(null);
        setEditingText('');
      } else {
        setMessages((prev) => [...prev, userMsg]);
        setPromptText('');
      }

      if (filesToUpload.length > 0) {
        currentUploadStart = performance.now();
        setActiveStepStart(Date.now());
        trackedSteps = [
          {
            stepId: 'upload',
            label: `Uploading & parsing ${filesToUpload.length} attached file(s)`,
            status: 'running',
            duration: null
          }
        ];
        setLiveSteps([...trackedSteps]);

        const formData = new FormData();
        filesToUpload.forEach((file) => {
          formData.append('files', file);
        });

        const uploadRes = await authFetch('/api/files/upload', {
          method: 'POST',
          body: formData
        });
        const uploadResult = await uploadRes.json().catch(() => ({}));

        if (!uploadRes.ok || !uploadResult.success) {
          const uploadDur = Number(((performance.now() - currentUploadStart) / 1000).toFixed(2));
          const failReason = uploadResult.detail || uploadResult.message || 'Failed to upload attached files.';
          trackedSteps = [
            {
              stepId: 'upload',
              label: `Failed: Uploading & parsing ${filesToUpload.length} attached file(s)`,
              error: failReason,
              status: 'failed',
              duration: uploadDur
            }
          ];
          setLiveSteps([...trackedSteps]);
          throw new Error(failReason);
        }

        const uploadSec = Number(((performance.now() - currentUploadStart) / 1000).toFixed(2));
        trackedSteps = [
          {
            stepId: 'upload',
            label: `Uploaded & extracted ${filesToUpload.length} file(s)`,
            status: 'done',
            duration: uploadSec
          }
        ];
        setLiveSteps([...trackedSteps]);

        newlyUploadedIds = (uploadResult.files || []).map((f) => f.id);
        setStagedFiles([]);
        await fetchFiles();
      }

      const streamRes = await authFetch('/api/chat/stream', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          prompt: trimmedPrompt,
          conversationId: activeConversationId,
          fileIds: newlyUploadedIds,
          editMessageIndex: isEditing ? editIndex : null
        })
      });

      if (!streamRes.ok || !streamRes.body) {
        const errBody = await streamRes.json().catch(() => ({}));
        throw new Error(errBody.detail || errBody.message || 'Agent failed to process your prompt.');
      }

      const reader = streamRes.body.getReader();
      const decoder = new TextDecoder('utf-8');
      let buffer = '';

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;

        buffer += decoder.decode(value, { stream: true });
        const events = buffer.split('\n\n');
        buffer = events.pop() || '';

        for (const rawEvent of events) {
          const line = rawEvent
            .split('\n')
            .find((l) => l.startsWith('data: '));
          if (!line) continue;

          const eventData = JSON.parse(line.slice(6));

          if (eventData.type === 'step_start') {
            setActiveStepStart(Date.now());
            trackedSteps = [
              ...trackedSteps.filter((s) => s.stepId !== eventData.stepId),
              {
                stepId: eventData.stepId,
                label: eventData.label,
                status: 'running',
                duration: null
              }
            ];
            setLiveSteps([...trackedSteps]);
          } else if (eventData.type === 'step_done') {
            setActiveStepStart(null);
            trackedSteps = trackedSteps.map((s) =>
              s.stepId === eventData.stepId
                ? {
                    ...s,
                    label: eventData.label,
                    status: 'done',
                    duration: eventData.duration
                  }
                : s
            );
            setLiveSteps([...trackedSteps]);
          } else if (eventData.type === 'step_failed') {
            setActiveStepStart(null);
            const uploadStep = trackedSteps.find((s) => s.stepId === 'upload');
            const mergedSteps = [
              ...(uploadStep ? [uploadStep] : []),
              ...(eventData.executionSteps || [])
            ];
            trackedSteps = mergedSteps;
            setLiveSteps([...mergedSteps]);

            setMessages((prev) => [
              ...prev,
              {
                role: 'assistant',
                content: `Execution stopped because a step failed:\n${eventData.detail}`,
                workflowMeta: {
                  executionSteps: mergedSteps,
                  totalSeconds: eventData.totalSeconds,
                  failed: true
                }
              }
            ]);
            setLiveSteps([]);
            setErrorMessage(eventData.detail);
            return;
          } else if (eventData.type === 'complete') {
            const uploadStep = trackedSteps.find((s) => s.stepId === 'upload');
            const finalSteps = [
              ...(uploadStep ? [uploadStep] : []),
              ...(eventData.executionSteps || [])
            ];

            if (eventData.conversation?._id) {
              setActiveConversationId(eventData.conversation._id);
            }
            if (Array.isArray(eventData.conversation?.messages)) {
              const updatedMsgs = eventData.conversation.messages.map((m, idx, arr) =>
                idx === arr.length - 1 && m.role === 'assistant'
                  ? {
                      ...m,
                      workflowMeta: {
                        ...m.workflowMeta,
                        executionSteps: finalSteps
                      }
                    }
                  : m
              );
              setMessages(updatedMsgs);
            } else if (eventData.reply) {
              setMessages((prev) => [
                ...prev,
                {
                  role: 'assistant',
                  content: eventData.reply,
                  workflowMeta: { ...eventData.meta, executionSteps: finalSteps }
                }
              ]);
            }

            setLiveSteps([]);
            if (eventData.generatedPdf) {
              await fetchFiles();
            }
            await fetchConversations();
          } else if (eventData.type === 'error') {
            throw new Error(eventData.detail || 'Agent execution error.');
          }
        }
      }
    } catch (err) {
      console.error('Workflow submission error:', err);
      const errMsg = err.message || 'Unable to reach backend server.';
      setErrorMessage(errMsg);
      if (trackedSteps.length > 0) {
        setMessages((prev) => [
          ...prev,
          {
            role: 'assistant',
            content: `Task failed: ${errMsg}`,
            workflowMeta: {
              executionSteps: trackedSteps,
              failed: true
            }
          }
        ]);
        setLiveSteps([]);
      }
    } finally {
      setIsSubmitting(false);
      setActiveStepStart(null);
    }
  };

  const handlePromptKeyDown = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSubmitWorkflow();
    }
  };

  const handleEditKeyDown = (e, index) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSubmitWorkflow(editingText, index);
    } else if (e.key === 'Escape') {
      e.preventDefault();
      cancelEditingMessage();
    }
  };

  const handlePasteFiles = (e) => {
    const clipboard = e.clipboardData;
    if (!clipboard) return;

    const pastedFiles = [];

    if (clipboard.files && clipboard.files.length > 0) {
      pastedFiles.push(...Array.from(clipboard.files));
    } else if (clipboard.items && clipboard.items.length > 0) {
      Array.from(clipboard.items).forEach((item) => {
        if (item.kind === 'file') {
          const file = item.getAsFile();
          if (file) pastedFiles.push(file);
        }
      });
    }

    if (pastedFiles.length > 0) {
      e.preventDefault();
      handleStageFiles(pastedFiles);
    }
  };

  const handleLoadConversation = async (id) => {
    try {
      const res = await authFetch(`/api/chat/${id}`);
      const data = await res.json();
      if (res.ok && data.success && data.conversation) {
        setActiveConversationId(data.conversation._id);
        setMessages(data.conversation.messages || []);
        setEditingIndex(null);
        setEditingText('');
        setLiveSteps([]);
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
    setEditingIndex(null);
    setEditingText('');
    setLiveSteps([]);
    setErrorMessage(null);
    setSuccessMessage(null);
    setActiveTab('chat');
  };

  const handleDeleteFile = async (id, name) => {
    try {
      const res = await authFetch(`/api/files/${id}`, { method: 'DELETE' });
      const data = await res.json();
      if (res.ok && data.success) {
        setUploadedFiles((prev) => prev.filter((f) => f.id !== id));
        setSuccessMessage(`File "${name}" removed from Library.`);
      } else {
        setErrorMessage(data.message || 'Failed to delete file.');
      }
    } catch {
      setErrorMessage('Failed to connect to server to delete file.');
    }
  };

  const handleClearAll = async () => {
    if (uploadedFiles.length === 0) return;
    if (!window.confirm('Are you sure you want to delete all saved files?')) return;

    try {
      const res = await authFetch('/api/files/', { method: 'DELETE' });
      const data = await res.json();
      if (res.ok && data.success) {
        setUploadedFiles([]);
        setSuccessMessage('All files deleted.');
      } else {
        setErrorMessage(data.message || 'Failed to clear files.');
      }
    } catch {
      setErrorMessage('Failed to connect to server to clear files.');
    }
  };

  const handleDownload = (id) => {
    const token = localStorage.getItem('filespace_token');
    const query = token ? `?token=${encodeURIComponent(token)}` : '';
    window.open(`/api/files/${id}/download${query}`, '_blank');
  };

  const getAuthenticatedPdfUrl = (rawUrl) => {
    if (!rawUrl) return '#';
    const token = localStorage.getItem('filespace_token');
    if (!token || rawUrl.includes('token=')) return rawUrl;
    const separator = rawUrl.includes('?') ? '&' : '?';
    return `${rawUrl}${separator}token=${encodeURIComponent(token)}`;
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
  const activeElapsedSeconds = activeStepStart
    ? ((nowTick - activeStepStart) / 1000).toFixed(1)
    : '0.0';

  return (
    <div className="h-screen w-full bg-[#eef1f5] flex flex-col md:flex-row overflow-hidden">
      {/* ================= LEFT SIDEBAR ================= */}
      <aside className="w-full md:w-60 lg:w-64 shrink-0 p-5 md:p-6 border-b md:border-b-0 md:border-r border-[#dfe4ea] flex flex-col justify-between bg-[#fbfcfd] select-none h-auto md:h-full overflow-hidden">
        <div className="flex-1 flex flex-col min-h-0">
          {/* Logo */}
          <div className="flex items-center gap-3 mb-7 shrink-0">
            <div className="w-9 h-9 rounded-xl bg-[#172033] text-white flex items-center justify-center shadow-[0_8px_20px_rgba(23,32,51,0.18)]">
              <Database className="w-[17px] h-[17px] stroke-[1.8]" />
            </div>
            <div>
              <h1 className="text-[15px] font-bold text-[#172033] tracking-tight leading-tight">FileSpace</h1>
              <p className="text-[10px] text-[#8994a4] mt-0.5">Document workspace</p>
            </div>
          </div>

          {/* + New task button */}
          <button
            onClick={handleNewChat}
            disabled={isSubmitting}
            className="w-full shrink-0 bg-[#172033] hover:bg-[#26324a] transition-all text-white text-[13px] font-semibold py-3 px-4 rounded-xl flex items-center justify-center gap-2 shadow-[0_10px_24px_rgba(23,32,51,0.18)] cursor-pointer mb-6 disabled:opacity-50"
          >
            <Plus className="w-4 h-4 text-white stroke-[2.5]" />
            <span>New task</span>
          </button>

          {/* WORKSPACE Section */}
          <div className="mb-5 shrink-0">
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

          {/* CHAT HISTORY Section — stretches all the way to the user badge */}
          <section className="flex-1 flex flex-col min-h-0 mt-2">
            <p className="px-1 text-[11px] font-semibold uppercase tracking-wider text-slate-400 shrink-0">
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
              <div className="mt-2 flex-1 overflow-y-auto space-y-1 pr-1">
                {conversations.map((conv) => (
                  <button
                    key={conv._id}
                    onClick={() => handleLoadConversation(conv._id)}
                    className={`w-full text-left px-3 py-2 rounded-lg text-[12.5px] truncate transition-colors cursor-pointer ${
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

        {/* User Badge & Logout */}
        <div className="pt-4 border-t border-[#e1e6ee] mt-4 shrink-0 flex items-center justify-between gap-2">
          <div className="flex items-center gap-2 truncate">
            <div className="w-7 h-7 shrink-0 rounded-full bg-[#e6eef9] text-[#42628b] font-bold text-xs flex items-center justify-center">
              {currentUser.initials || 'U'}
            </div>
            <div className="leading-tight truncate">
              <p className="text-[12px] font-semibold text-slate-800 truncate">
                {currentUser.name}
              </p>
              <p className="text-[10px] text-slate-400 truncate">
                {currentUser.email || 'Personal workspace'}
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={handleLogout}
            title="Log out"
            className="p-1.5 rounded-lg text-slate-400 hover:text-red-600 hover:bg-red-50 transition-colors shrink-0 cursor-pointer"
          >
            <LogOut className="w-4 h-4" />
          </button>
        </div>
      </aside>

      {/* ================= MAIN CONTENT AREA ================= */}
      <main className="flex-1 h-full overflow-y-auto p-5 pt-7 md:p-9 md:pt-10 lg:p-10 flex flex-col justify-between bg-[#f3f5f9]">
        <div className="max-w-5xl w-full mx-auto flex-1 flex flex-col justify-start">
          {/* Header */}
          <div className="mb-7">
            <h2 className="text-[24px] md:text-[32px] font-bold text-[#172033] tracking-[-0.03em]">
              {activeTab === 'chat' ? 'Your workspace' : 'File library'}
            </h2>
            <p className="text-[13px] text-[#788397] mt-1.5">
              {activeTab === 'chat'
                ? 'Describe what you want to generate, attach or paste files if needed, and press Enter.'
                : `Manage and download all ${uploadedFiles.length} saved file(s).`}
            </p>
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
              {(messages.length > 0 || isSubmitting) && (
                <div className="space-y-4 mb-4 max-h-[56vh] overflow-y-auto pr-1">
                  {messages.map((msg, index) => {
                    const userAttachments =
                      msg.attachments?.length > 0
                        ? msg.attachments
                        : (msg.attachedNames || []).map((name) => ({
                            originalName: name,
                            extension: getFileExtension(name)
                          }));
                    const isEditingThis = msg.role === 'user' && editingIndex === index;

                    return (
                      <div
                        key={index}
                        className={`group rounded-2xl p-4 md:p-6 ${
                          msg.role === 'user'
                            ? isEditingThis
                              ? 'bg-[#172033] text-white ml-auto w-full max-w-2xl shadow-md ring-2 ring-[#4f7db8]/50'
                              : 'bg-[#172033] text-white ml-auto max-w-2xl shadow-sm'
                            : 'bg-white border border-[#dce4ef] text-[#172033] mr-auto max-w-4xl shadow-[0_8px_24px_rgba(23,32,51,0.05)]'
                        }`}
                      >
                        <div className="flex items-center justify-between gap-3 mb-1.5">
                          <span className="text-[10px] font-semibold uppercase tracking-wider opacity-60">
                            {msg.role === 'user' ? 'You' : 'FileSpace Agent'}
                          </span>

                          {msg.role === 'user' && !isEditingThis && !isSubmitting && (
                            <button
                              type="button"
                              onClick={() => startEditingMessage(index, msg.content)}
                              title="Edit prompt and regenerate"
                              className="inline-flex items-center gap-1 rounded-lg px-2 py-0.5 text-[11px] font-medium text-slate-300 opacity-75 hover:opacity-100 hover:bg-white/10 hover:text-white transition-all cursor-pointer"
                            >
                              <Pencil className="w-3 h-3" />
                              <span>Edit</span>
                            </button>
                          )}
                        </div>

                        {/* ChatGPT-style Single-Line Collapsible Execution Dropdown */}
                        {msg.role === 'assistant' && msg.workflowMeta?.executionSteps?.length > 0 && (
                          <ExecutionDropdown
                            steps={msg.workflowMeta.executionSteps}
                            totalSeconds={msg.workflowMeta.totalSeconds}
                            hasError={Boolean(msg.workflowMeta.failed)}
                          />
                        )}

                        {msg.role === 'user' ? (
                          <div>
                            {userAttachments.length > 0 && (
                              <div className="flex flex-wrap gap-2 mb-2.5">
                                {userAttachments.map((file, fIdx) => (
                                  <div
                                    key={file.id || `${file.originalName}-${fIdx}`}
                                    className="inline-flex items-center gap-2 rounded-xl bg-white/10 border border-white/15 px-3 py-1.5 text-[12px] text-white"
                                  >
                                    <FileText className="w-3.5 h-3.5 text-[#8ab4f8] shrink-0" />
                                    <span className="font-medium truncate max-w-[220px]">
                                      {file.originalName}
                                    </span>
                                    {file.extension && (
                                      <span className="text-[9.5px] font-bold uppercase px-1.5 py-0.5 rounded bg-white/15 text-slate-200">
                                        {file.extension}
                                      </span>
                                    )}
                                  </div>
                                ))}
                              </div>
                            )}

                            {isEditingThis ? (
                              <div className="space-y-2.5">
                                <textarea
                                  value={editingText}
                                  onChange={(e) => setEditingText(e.target.value)}
                                  onKeyDown={(e) => handleEditKeyDown(e, index)}
                                  rows={3}
                                  autoFocus
                                  className="w-full resize-none rounded-xl bg-white/10 border border-white/20 px-3 py-2 text-[14px] leading-relaxed text-white placeholder:text-slate-400 focus:outline-none focus:border-[#8ab4f8]"
                                />
                                <div className="flex items-center justify-between gap-2">
                                  <span className="text-[10.5px] text-slate-400">
                                    Editing regenerates responses below this prompt
                                  </span>
                                  <div className="flex items-center gap-2">
                                    <button
                                      type="button"
                                      onClick={cancelEditingMessage}
                                      className="rounded-lg px-3 py-1.5 text-[11.5px] font-medium text-slate-300 hover:bg-white/10 hover:text-white transition-colors cursor-pointer"
                                    >
                                      Cancel
                                    </button>
                                    <button
                                      type="button"
                                      onClick={() => handleSubmitWorkflow(editingText, index)}
                                      disabled={!editingText.trim()}
                                      className="inline-flex items-center gap-1.5 rounded-lg bg-[#4f7db8] hover:bg-[#5e8cc7] disabled:opacity-45 px-3 py-1.5 text-[11.5px] font-semibold text-white transition-colors cursor-pointer"
                                    >
                                      <Send className="w-3 h-3" />
                                      <span>Save &amp; Submit</span>
                                    </button>
                                  </div>
                                </div>
                              </div>
                            ) : (
                              <div className="text-[14px] leading-relaxed whitespace-pre-wrap">
                                {msg.content}
                              </div>
                            )}
                          </div>
                        ) : (
                          <RichReportRenderer
                            content={msg.content}
                            charts={msg.workflowMeta?.charts || []}
                          />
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
                                  Complete report with inline charts · Ready to download
                                </p>
                              </div>
                            </div>
                            <a
                              href={getAuthenticatedPdfUrl(msg.workflowMeta.generatedPdf.downloadUrl)}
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
                          <div className="mt-4 pt-3 border-t border-slate-100 flex flex-wrap gap-1.5">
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
                    );
                  })}

                  {/* Live ChatGPT-Style Single-Step Thinking Bubble */}
                  {isSubmitting && (
                    <div className="bg-white border border-[#dce4ef] text-[#172033] rounded-2xl px-4 py-3 mr-auto max-w-2xl shadow-[0_8px_24px_rgba(23,32,51,0.05)]">
                      <div className="text-[10px] font-semibold uppercase tracking-wider opacity-60 mb-1">
                        FileSpace Agent
                      </div>
                      {liveSteps.length > 0 ? (
                        <ExecutionDropdown
                          steps={liveSteps}
                          isRunning={true}
                          activeElapsed={activeElapsedSeconds}
                        />
                      ) : (
                        <div className="inline-flex items-center gap-2 text-[12px] text-[#526783]">
                          <Loader2 className="w-3.5 h-3.5 animate-spin text-[#4f7db8]" />
                          <span>Thinking...</span>
                        </div>
                      )}
                    </div>
                  )}
                  <div ref={chatEndRef} />
                </div>
              )}

              {/* Clean Prompt Input Box */}
              <section
                onPaste={handlePasteFiles}
                className="mb-6 rounded-[22px] border border-[#dce4ef] bg-white p-4 md:p-5 shadow-[0_16px_40px_rgba(23,32,51,0.07)]"
              >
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

                {/* Staged / Attached File Chips */}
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
                  onPaste={handlePasteFiles}
                  placeholder="Required: Describe what you want to generate or analyze from your files (or paste files with Ctrl+V)..."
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
                    onClick={() => handleSubmitWorkflow()}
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

          {/* TAB CONTENT: LIBRARY */}
          {activeTab === 'library' && (
            <div className="space-y-4">
              <div className="flex items-center justify-between gap-3">
                <input
                  type="text"
                  placeholder="Search saved files..."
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
                              {file.indexedChunks > 0 && ` · ${file.indexedChunks} RAG chunks`}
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
                            title="Delete file"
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