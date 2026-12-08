import React, { useState, useRef, useEffect } from "react";
import {
  Navbar, NavbarBrand, NavbarContent, NavbarItem, Link,
  Button, Card, CardBody, Input, Divider, Spinner
} from "@heroui/react";
import { Icon } from "@iconify/react";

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

const API_URL = "/v1/chat/completions";

interface Message {
  role: "user" | "assistant";
  content: string;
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

export default function Chat() {
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [sessionId, setSessionId] = useState(() => crypto.randomUUID());
  const messagesEndRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  const sendMessage = async (text?: string) => {
    const msgText = (text || input).trim();
    if (!msgText || loading) return;

    const userMsg: Message = { role: "user", content: msgText };
    setMessages((prev) => [...prev, userMsg]);
    setInput("");
    setLoading(true);

    try {
      const res = await fetch(API_URL, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          input: msgText,
          session_id: sessionId,
          stream: false,
        }),
      });

      if (!res.ok) {
        if (res.status === 503) {
          setMessages((prev) => [...prev, {
            role: "assistant", content: "Ask RailHub needs a model API key. The local Harness can run mock tasks now.",
          }]);
          return;
        }
        throw new Error(`Server error: ${res.status}`);
      }

      const data = await res.json();
      if (typeof data.message !== "string" || !data.message.trim()) {
        throw new Error("The server returned an empty response.");
      }
      setMessages((prev) => [...prev, { role: "assistant", content: data.message }]);
    } catch {
      setMessages((prev) => [...prev, {
        role: "assistant",
        content: "The assistant could not answer. Try sending your question again.",
      }]);
    } finally {
      setLoading(false);
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      sendMessage();
    }
  };

  const clearChat = () => {
    setMessages([]);
    setSessionId(crypto.randomUUID());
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
                startContent={<Icon icon="mdi:delete-outline" className="text-base" />}
                onPress={clearChat}
                isDisabled={loading}
              >
                Clear
              </Button>
            </div>
            <CardBody className="p-5 overflow-y-auto" style={{ minHeight: "380px", maxHeight: "55vh" }}>
              {messages.map((msg, idx) => (
                <div
                  key={idx}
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
                        {msg.content}
                      </div>
                    </div>
                  </div>
                </div>
              ))}

              {loading && (
                <div className="flex items-start gap-3 mb-5">
                  <div className="w-9 h-9 rounded-full bg-gray-100 border border-gray-200 flex items-center justify-center flex-shrink-0">
                    <Icon icon="mdi:robot-happy-outline" className="text-lg text-gray-500" />
                  </div>
                  <div>
                    <div className="text-xs mb-1 text-gray-400">Rail AI Assistant</div>
                    <div className="bg-gray-50 border border-gray-100 px-4 py-3 rounded-2xl rounded-tl-md flex items-center gap-2">
                      <Spinner size="sm" color="default" />
                      <span className="text-sm text-gray-400">Thinking...</span>
                    </div>
                  </div>
                </div>
              )}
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
                  size="lg"
                  className="bg-gradient-to-r from-[#A31F34] to-[#8A1B2D] text-white hover:opacity-90 px-6 shadow-md shadow-[#A31F34]/20"
                  onPress={() => sendMessage()}
                  isLoading={loading}
                  isDisabled={!input.trim()}
                >
                  <Icon icon="mdi:send" className="text-xl" />
                </Button>
              </div>
              <p className="text-xs text-gray-400 mt-2 text-center">
                Powered by RAG + LangChain  |  Responses are generated from the Rutgers Rail Program knowledge base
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
