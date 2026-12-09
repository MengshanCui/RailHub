import React, { useState, useRef, useEffect, useCallback } from "react";
import {
  Navbar, NavbarBrand, NavbarContent, NavbarItem, Link,
  Button, Card, CardBody, Input, Divider, Spinner
} from "@heroui/react";
import { Icon } from "@iconify/react";
import { Link as RouterLink } from "react-router-dom";
import { api, errorMessage, post, Run, RunPage, terminalStatuses } from "../harness/api";
import { AnswerText, ConnectionNotice, ErrorNotice, EventTimeline, EvidenceList, RunOutcome } from "../harness/components";
import { useRun } from "../harness/useRun";
import "../harness/workspace.css";

const navItems = [
  { name: "Home", href: "/" },
  { name: "News", href: "/news" },
  { name: "Research", href: "/research" },
  { name: "Members", href: "/members" },
  { name: "Teaching", href: "/teaching" },
  { name: "Publications", href: "/publications" },
  { name: "Resources", href: "/resources" },
  { name: "Chat", href: "/chat" },
  { name: "Harness", href: "/harness" }
];

type CreateRun = { input: string; session_id: string; mode: "agent"; idempotency_key: string };
interface Message {
  id: string;
  role: "user" | "assistant";
  content: string;
  run?: Run;
  request?: CreateRun;
  submissionError?: string;
}

const suggestedQuestions = [
  {
    icon: "mdi:account-tie",
    label: "Who is Professor Liu?",
    question: "Who is Professor Xiang Liu?"
  },
  {
    icon: "mdi:train",
    label: "Research areas",
    question: "What are the main research areas of the Rutgers Rail Program?"
  },
  {
    icon: "mdi:school",
    label: "Courses offered",
    question: "What courses does Professor Liu teach at Rutgers?"
  },
  {
    icon: "mdi:account-group",
    label: "Lab members",
    question: "Who are the current members of the Rail Program?"
  },
  {
    icon: "mdi:map-marker",
    label: "Station info",
    question: "What stations are in New Jersey?"
  },
  {
    icon: "mdi:newspaper",
    label: "Latest news",
    question: "What are the latest news and events from the Rail Program?"
  }
];

function ChatRun({ initialRun, onState }: { initialRun: Run; onState: (runId: string, status: string) => void }) {
  const { run, events, connection, error, reconnect, refresh, draft } = useRun(initialRun.run_id, initialRun);
  const [cancelling, setCancelling] = useState(false);
  const [cancelError, setCancelError] = useState("");
  useEffect(() => { if (run) onState(run.run_id, run.status); }, [run?.run_id, run?.status, onState]);
  const evidence = run?.evidence ?? [];
  const answer = run?.answer ?? draft.text;
  async function cancel() {
    if (!run || cancelling) return;
    setCancelling(true); setCancelError("");
    try { await post<Run>(`/api/runs/${encodeURIComponent(run.run_id)}/cancel`); await refresh(); }
    catch (cause) { setCancelError(errorMessage(cause)); }
    finally { setCancelling(false); }
  }
  return <div className="rail-chat-runtime">
    {run && <div className="mb-3"><RunOutcome run={run} /></div>}
    {answer ? <AnswerText text={answer} evidence={evidence} prefix={`chat-${initialRun.run_id}`} /> : <p className="text-sm text-gray-500">
      {run?.status === "queued" ? "任务已保存，等待执行。" : run?.status === "running" ? "任务正在后台执行。" : run?.status === "cancelling" ? "已请求停止，等待当前调用结束。" : run?.status === "cancelled" ? "任务已停止。" : run?.status === "interrupted" ? "任务执行中断，可在完整记录中查看恢复条件。" : run?.status === "failed" ? "这次任务未能完成，请查看下面的实际错误。" : connection === "loading" ? "正在读取执行记录…" : "这次运行没有保存回答。"}
    </p>}
    {answer && run && run.answer == null && terminalStatuses.has(run.status) && <p className="ws-muted mt-2">上方是中止前留下的生成草稿，未作为最终回答保存。</p>}
    <ErrorNotice error={run?.error}>{run?.error?.code && <code>{run.error.code}</code>}</ErrorNotice>
    {evidence.length > 0 && <details className="ws-section-details"><summary>查看来源 · {evidence.length} 个已保存片段</summary><EvidenceList evidence={evidence} prefix={`chat-${initialRun.run_id}`} compact /></details>}
    <details className="ws-section-details"><summary>执行过程 · {events.length} 条事件</summary><ConnectionNotice connection={connection} error={error} retry={reconnect} /><EventTimeline events={events} compact /></details>
    {(connection === "reconnecting" || connection === "error") && <p className="ws-muted">记录连接暂时中断，任务状态以后台为准。可展开执行过程重连。</p>}
    <ErrorNotice error={cancelError} />
    <div className="ws-actions mt-2">
      <RouterLink className="ws-link text-xs" to={`/harness/runs/${encodeURIComponent(initialRun.run_id)}`}>查看完整记录 →</RouterLink>
      {run && ["queued", "running"].includes(run.status) && <button className="ws-button ws-button-small ws-button-danger" onClick={() => void cancel()} disabled={cancelling}>{cancelling ? "正在请求停止…" : "停止任务"}</button>}
      {run?.status === "cancelling" && <span className="ws-muted">正在停止，不再安排后续调用。</span>}
    </div>
  </div>;
}

function savedSession() {
  try {
    const value = sessionStorage.getItem("railhub.chat.session");
    if (value) return value;
    const id = crypto.randomUUID(); sessionStorage.setItem("railhub.chat.session", id); return id;
  } catch { return crypto.randomUUID(); }
}

export default function Chat() {
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [restoring, setRestoring] = useState(true);
  const [activeRunId, setActiveRunId] = useState<string | null>(null);
  const [sessionId, setSessionId] = useState(savedSession);
  const [historyError, setHistoryError] = useState("");
  const [historyTotal, setHistoryTotal] = useState(0);
  const [restoreRevision, setRestoreRevision] = useState(0);
  const submitLock = useRef(false);
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const loading = submitting || restoring || activeRunId !== null;

  useEffect(() => {
    const controller = new AbortController();
    setRestoring(true); setHistoryError("");
    api<RunPage>(`/api/runs?session_id=${encodeURIComponent(sessionId)}&limit=100&offset=0`, { signal: controller.signal })
      .then((page) => {
        if (controller.signal.aborted) return;
        const runs = [...page.items].sort((a, b) => new Date(a.created_at).getTime() - new Date(b.created_at).getTime());
        setMessages(runs.flatMap((run): Message[] => [{ id: `${run.run_id}:user`, role: "user", content: run.input }, { id: `${run.run_id}:assistant`, role: "assistant", content: "", run }]));
        setActiveRunId(runs.find((run) => !terminalStatuses.has(run.status))?.run_id ?? null);
        setHistoryTotal(page.total);
      })
      .catch((cause) => { if (!controller.signal.aborted) setHistoryError(errorMessage(cause)); })
      .finally(() => { if (!controller.signal.aborted) setRestoring(false); });
    return () => controller.abort();
  }, [sessionId, restoreRevision]);

  const onRunState = useCallback((runId: string, status: string) => {
    if (terminalStatuses.has(status)) setActiveRunId((current) => current === runId ? null : current);
  }, []);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  async function submitRun(request: CreateRun, messageId: string) {
    if (submitLock.current) return;
    submitLock.current = true; setSubmitting(true);
    setMessages((current) => current.map((message) => message.id === messageId ? { ...message, submissionError: undefined } : message));
    try {
      const run = await post<Run>("/api/runs", request);
      if (!run?.run_id) throw new Error("服务没有返回运行 ID，无法确认提交状态。");
      setMessages((current) => current.map((message) => message.id === messageId ? { ...message, run, request: undefined } : message));
      setActiveRunId(terminalStatuses.has(run.status) ? null : run.run_id);
    } catch (cause) {
      setMessages((current) => current.map((message) => message.id === messageId ? { ...message, submissionError: errorMessage(cause) } : message));
    } finally {
      submitLock.current = false; setSubmitting(false);
    }
  }

  const sendMessage = async (text?: string) => {
    const msgText = (text || input).trim();
    if (!msgText || loading || submitLock.current) return;
    const request: CreateRun = { input: msgText, session_id: sessionId, mode: "agent", idempotency_key: crypto.randomUUID() };
    const id = request.idempotency_key;
    setMessages((current) => [...current, { id: `${id}:user`, role: "user", content: msgText }, { id: `${id}:assistant`, role: "assistant", content: "", request }]);
    setInput("");
    await submitRun(request, `${id}:assistant`);
  };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      sendMessage();
    }
  };

  const clearChat = () => {
    if (loading) return;
    setMessages([]);
    const id = crypto.randomUUID();
    try { sessionStorage.setItem("railhub.chat.session", id); } catch { /* Server records remain accessible in Harness. */ }
    setSessionId(id); setActiveRunId(null); setHistoryTotal(0);
  };

  return (
    <div className="min-h-screen bg-gradient-to-b from-gray-50 to-white flex flex-col">
      {/* Navigation */}
      <Navbar maxWidth="xl" className="bg-black/90 backdrop-blur-md supports-[backdrop-filter]:bg-black/60">
        <NavbarBrand>
          <Link href="/" className="font-bold text-white text-xl flex items-center gap-2">
            <Icon icon="gravity-ui:atom" className="text-2xl text-[#A31F34]" />
            Rutgers Rail Program
          </Link>
        </NavbarBrand>
        <NavbarContent className="hidden lg:flex gap-4" justify="center">
          {navItems.map((item) => (
            <NavbarItem key={item.href} isActive={item.href === "/chat"}>
              <Link
                href={item.href}
                className={item.href === "/chat" ? "text-[#A31F34] font-semibold" : "text-white hover:text-[#A31F34] transition-colors"}
              >
                {item.name}
              </Link>
            </NavbarItem>
          ))}
        </NavbarContent>
        <NavbarContent justify="end">
          <NavbarItem>
            <Link href="/chat" className="text-white lg:hidden">Chat</Link>
          </NavbarItem>
        </NavbarContent>
      </Navbar>

      {/* Hero Section */}
      <div className="relative">
        <div className="absolute inset-0 bg-[url('https://picsum.photos/1920/500')] bg-cover bg-center" />
        <div className="absolute inset-0 bg-gradient-to-r from-black/80 to-black/40" />
        <div className="relative min-h-[280px] flex items-center justify-center">
          <div className="text-center text-white px-4 space-y-4">
            <div className="flex items-center justify-center gap-3">
              <div className="p-3 rounded-full bg-white/10 backdrop-blur-sm">
                <Icon icon="mdi:robot-happy-outline" className="text-3xl" />
              </div>
            </div>
            <h1 className="text-4xl md:text-5xl font-bold bg-clip-text text-transparent bg-gradient-to-r from-white to-gray-300">
              AI Research Assistant
            </h1>
            <p className="text-lg md:text-xl max-w-2xl mx-auto text-gray-200">
              Ask questions about our research, members, courses, and rail data
            </p>
          </div>
        </div>
      </div>

      {/* Main Content */}
      <div className="flex-1 max-w-5xl w-full mx-auto px-4 py-10 flex flex-col gap-6">

        <div className="rail-chat-runtime">
          <ErrorNotice error={historyError}><button className="ws-button ws-button-small" onClick={() => setRestoreRevision((value) => value + 1)}>重新读取会话记录</button></ErrorNotice>
          {restoring && <p className="ws-muted" role="status">正在恢复本次会话的运行记录…</p>}
          {historyTotal > 100 && <p className="ws-muted">这里显示最近 100 次运行。<RouterLink className="ws-link" to={`/harness?session_id=${encodeURIComponent(sessionId)}`}>查看本会话全部记录</RouterLink></p>}
        </div>

        {/* Empty State — Suggested Questions */}
        {messages.length === 0 && (
          <div className="space-y-6">
            <div className="text-center space-y-2">
              <h2 className="text-2xl font-bold text-gray-800">How can I help you today?</h2>
              <p className="text-gray-500">Choose a topic below or type your own question</p>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
              {suggestedQuestions.map((item) => (
                <Card
                  key={item.label}
                  isPressable
                  className="group border border-gray-200/70 hover:border-[#A31F34]/40 hover:shadow-md transition-all duration-300 bg-white"
                  onPress={() => sendMessage(item.question)}
                  isDisabled={loading}
                >
                  <CardBody className="p-5 flex flex-row items-start gap-4">
                    <div className="p-2.5 rounded-xl bg-[#A31F34]/10 text-[#A31F34] group-hover:bg-[#A31F34] group-hover:text-white transition-colors flex-shrink-0">
                      <Icon icon={item.icon} className="text-xl" />
                    </div>
                    <div className="flex-1 min-w-0">
                      <p className="font-semibold text-gray-800 group-hover:text-[#A31F34] transition-colors">
                        {item.label}
                      </p>
                      <p className="text-sm text-gray-500 mt-1 line-clamp-2">
                        {item.question}
                      </p>
                    </div>
                    <Icon
                      icon="lucide:arrow-right"
                      className="text-gray-300 group-hover:text-[#A31F34] group-hover:translate-x-1 transition-all mt-1 flex-shrink-0"
                    />
                  </CardBody>
                </Card>
              ))}
            </div>
          </div>
        )}

        {/* Chat Messages */}
        {messages.length > 0 && (
          <Card className="flex-1 border border-gray-200/70 shadow-sm bg-white">
            <div className="flex items-center justify-between px-5 py-3 border-b border-gray-100">
              <div className="flex items-center gap-2 text-gray-600">
                <Icon icon="mdi:chat-outline" className="text-lg text-[#A31F34]" />
                <span className="text-sm font-medium">Conversation</span>
                <span className="text-xs text-gray-400">({messages.length} messages)</span>
              </div>
              <Button
                size="sm"
                variant="light"
                className="text-gray-400 hover:text-[#A31F34]"
                startContent={<Icon icon="mdi:chat-plus-outline" className="text-base" />}
                onPress={clearChat}
                isDisabled={loading}
              >
                New chat
              </Button>
            </div>
            <CardBody className="p-5 overflow-y-auto" style={{ minHeight: "380px", maxHeight: "55vh" }}>
              {messages.map((msg) => (
                <div
                  key={msg.id}
                  className={`flex mb-5 ${msg.role === "user" ? "justify-end" : "justify-start"}`}
                >
                  <div className={`flex items-start gap-3 max-w-[80%] ${msg.role === "user" ? "flex-row-reverse" : ""}`}>
                    <div
                      className={`w-9 h-9 rounded-full flex items-center justify-center flex-shrink-0 shadow-sm ${
                        msg.role === "user"
                          ? "bg-gradient-to-br from-[#A31F34] to-[#8A1B2D] text-white"
                          : "bg-gray-100 text-gray-500 border border-gray-200"
                      }`}
                    >
                      <Icon
                        icon={msg.role === "user" ? "mdi:account" : "mdi:robot-happy-outline"}
                        className="text-lg"
                      />
                    </div>
                    <div>
                      <div className={`text-xs mb-1 ${msg.role === "user" ? "text-right" : "text-left"} text-gray-400`}>
                        {msg.role === "user" ? "You" : "Rail AI Assistant"}
                      </div>
                      <div
                        className={`px-4 py-3 rounded-2xl whitespace-pre-wrap text-sm leading-relaxed shadow-sm ${
                          msg.role === "user"
                            ? "bg-gradient-to-br from-[#A31F34] to-[#8A1B2D] text-white rounded-tr-md"
                            : "bg-gray-50 text-gray-800 border border-gray-100 rounded-tl-md"
                        }`}
                      >
                        {msg.role === "user" ? msg.content : msg.run ? <ChatRun initialRun={msg.run} onState={onRunState} /> : msg.submissionError ? <div className="rail-chat-runtime"><ErrorNotice error={msg.submissionError} /><p className="ws-muted">尚未确认提交结果。重试会沿用同一请求标识，避免重复创建任务。</p>{msg.request && <button className="ws-button ws-button-small" onClick={() => void submitRun(msg.request!, msg.id)} disabled={loading}>重试同一次提交</button>}</div> : <span className="flex items-center gap-2"><Spinner size="sm" color="default" />正在提交任务…</span>}
                      </div>
                    </div>
                  </div>
                </div>
              ))}

              <div ref={messagesEndRef} />
            </CardBody>
          </Card>
        )}

        {/* Input Area */}
        <div className="sticky bottom-0 bg-gradient-to-t from-gray-50 via-gray-50 to-transparent pt-4 pb-2">
          <Card className="border border-gray-200/70 shadow-md">
            <CardBody className="p-3">
              <div className="flex gap-3 items-center">
                <div className="flex-1">
                  <Input
                    aria-label="Question for RailHub"
                    maxLength={16000}
                    value={input}
                    onValueChange={setInput}
                    onKeyDown={handleKeyDown}
                    placeholder="Ask about our research, members, courses, or rail data..."
                    size="lg"
                    variant="flat"
                    classNames={{
                      input: "text-sm",
                      inputWrapper: "bg-gray-50 hover:bg-gray-100 focus-within:!bg-white focus-within:ring-2 focus-within:ring-[#A31F34]/20 shadow-none",
                    }}
                    startContent={<Icon icon="mdi:magnify" className="text-gray-400 text-lg" />}
                    isDisabled={loading}
                  />
                </div>
                <Button
                  aria-label="Send question"
                  size="lg"
                  className="bg-gradient-to-r from-[#A31F34] to-[#8A1B2D] text-white hover:opacity-90 px-6 shadow-md shadow-[#A31F34]/20"
                  onPress={() => sendMessage()}
                  isLoading={loading}
                  isDisabled={!input.trim() || loading}
                >
                  <Icon icon="mdi:send" className="text-xl" />
                </Button>
              </div>
              <p className="text-xs text-gray-400 mt-2 text-center">
                RailHub · View the sources and execution record for each answer
              </p>
            </CardBody>
          </Card>
        </div>
      </div>

      {/* Footer — matching site-wide footer */}
      <footer className="bg-black text-white py-16">
        <div className="max-w-7xl mx-auto px-4">
          <div className="flex flex-col md:flex-row justify-between gap-12 mb-12">
            <div className="space-y-4 max-w-md">
              <div className="flex items-center gap-2">
                <Icon icon="gravity-ui:atom" className="text-3xl text-[#A31F34]" />
                <h3 className="text-2xl font-bold">Rutgers Rail Program</h3>
              </div>
              <p className="text-gray-400">
                Advancing knowledge and educating students in science, technology, and other areas of scholarship.
              </p>
            </div>
            <div className="grid grid-cols-2 md:grid-cols-3 gap-8">
              <div>
                <h4 className="font-bold text-lg mb-4">Quick Links</h4>
                <ul className="space-y-2">
                  {navItems.slice(0, 3).map((item) => (
                    <li key={item.href}>
                      <Link href={item.href} className="text-gray-400 hover:text-white transition-colors">
                        {item.name}
                      </Link>
                    </li>
                  ))}
                </ul>
              </div>
              <div>
                <h4 className="font-bold text-lg mb-4">Resources</h4>
                <ul className="space-y-2">
                  {navItems.slice(3).map((item) => (
                    <li key={item.href}>
                      <Link href={item.href} className="text-gray-400 hover:text-white transition-colors">
                        {item.name}
                      </Link>
                    </li>
                  ))}
                </ul>
              </div>
              <div>
                <h4 className="font-bold text-lg mb-4">Contact Us</h4>
                <ul className="space-y-2">
                  <li className="flex items-start gap-2">
                    <Icon icon="lucide:phone" className="text-gray-400 mt-1" />
                    <div>
                      <p className="text-gray-400 font-medium">Phone:</p>
                      <p className="text-gray-400">848-445-2868</p>
                    </div>
                  </li>
                  <li className="flex items-start gap-2">
                    <Icon icon="lucide:mail" className="text-gray-400 mt-1" />
                    <div>
                      <p className="text-gray-400 font-medium">Email:</p>
                      <a href="mailto:xiang.liu@rutgers.edu" className="text-gray-400 hover:text-white transition-colors">
                        xiang.liu@rutgers.edu
                      </a>
                    </div>
                  </li>
                  <li className="flex items-start gap-2">
                    <Icon icon="lucide:map-pin" className="text-gray-400 mt-1" />
                    <div>
                      <p className="text-gray-400 font-medium">Office:</p>
                      <p className="text-gray-400">500 Bartholomew Road,</p>
                      <p className="text-gray-400">Room 428D,</p>
                      <p className="text-gray-400">Piscataway, NJ 08854</p>
                    </div>
                  </li>
                </ul>
              </div>
            </div>
          </div>
          <Divider className="bg-white/10" />
          <div className="mt-8 text-center text-gray-400">
            <p>&copy; {new Date().getFullYear()} Rutgers Rail Program</p>
          </div>
        </div>
      </footer>
    </div>
  );
}
