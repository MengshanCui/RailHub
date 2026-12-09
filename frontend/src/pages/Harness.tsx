import { Link, NavLink, Route, Routes } from "react-router-dom";
import RunList from "../harness/RunList";
import RunDetail from "../harness/RunDetail";
import Tests from "../harness/Tests";
import Compare from "../harness/Compare";
import Knowledge from "../harness/Knowledge";
import EvaluationPage from "../harness/EvaluationPage";
import "../harness/workspace.css";

const sections = [
  { to: "/harness", label: "任务运行", end: true },
  { to: "/harness/tests", label: "固定测试" },
  { to: "/harness/compare", label: "版本对比" },
  { to: "/harness/knowledge", label: "知识库诊断" },
];
export default function Harness() {
  return <div className="workspace">
    <nav className="ws-topbar" aria-label="RailHub 主导航"><div className="ws-topbar-inner"><Link className="ws-brand" to="/">Rail<span>Hub</span></Link><span className="ws-topbar-divider" /><span className="ws-workspace-title">Harness 工作台</span><Link className="ws-chat-link" to="/chat">返回聊天 ↗</Link></div></nav>
    <div className="ws-layout"><aside className="ws-sidebar"><p className="ws-sidebar-title">运行与检查</p><nav aria-label="工作台页面">{sections.map((item) => <NavLink key={item.to} to={item.to} end={item.end}>{item.label}</NavLink>)}</nav><div className="ws-sidebar-bottom"><p>聊天页提交任务，后台负责执行。这里读取同一份运行记录。</p><Link to="/harness/code-tasks">独立代码任务实验 ↗</Link></div></aside>
      <main className="ws-main"><Routes><Route index element={<RunList />} /><Route path="runs/:runId" element={<RunDetail />} /><Route path="tests" element={<Tests />} /><Route path="tests/:testRunId" element={<Tests />} /><Route path="compare" element={<Compare />} /><Route path="knowledge" element={<Knowledge />} /><Route path="evaluations/:evaluationId" element={<EvaluationPage />} /><Route path="*" element={<section className="ws-card ws-panel"><h1>未找到此工作台页面</h1><Link className="ws-link" to="/harness">查看运行记录</Link></section>} /></Routes></main>
    </div>
  </div>;
}
