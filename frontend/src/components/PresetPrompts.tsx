// 空白对话页的 3 个一键演示快捷提问卡片
import { BarChart3, Gauge, GitPullRequest } from "lucide-react";

interface Props {
  onSelect: (prompt: string) => void;
  disabled?: boolean;
}

export const PRESET_PROMPTS: { icon: typeof BarChart3; title: string; desc: string; prompt: string }[] = [
  {
    icon: BarChart3,
    title: "Top 3 接管场景统计",
    desc: "聚合近期接管率最高的场景并分析天气分布",
    prompt: "统计近期接管率最高的 Top 3 场景，并分析主要集中在哪类天气下？",
  },
  {
    icon: Gauge,
    title: "P0 案例详情 + 运动学曲线",
    desc: "查询 NHTSA-ADS-30270-16196-v1 并查看事件详情",
    prompt: "查出 P0 级接管案例 NHTSA-ADS-30270-16196-v1 的详情，并画出接管前后 10 秒的车速与 TTC 变化曲线。",
  },
  {
    icon: GitPullRequest,
    title: "ODD 判定 + 创建仿真工单",
    desc: "对照规范判定是否超出 ODD，并为规划模块建单",
    prompt: "对照 ODD 规范判断 NHTSA-ADS-30270-16196-v1 是否超出设计运行域，若未超出，请为规划模块创建一条仿真回归工单。",
  },
];

export default function PresetPrompts({ onSelect, disabled }: Props) {
  return (
    <div className="mx-auto w-full max-w-3xl px-4 py-10">
      <div className="mb-8 text-center">
        <div className="mb-3 inline-flex items-center gap-2 rounded-full border border-accent/30 bg-accent/10 px-3 py-1 text-[11px] font-medium text-accent">
          <span className="h-1.5 w-1.5 rounded-full bg-accent pulse-dot" />
          AD Data-Loop Copilot · 已就绪
        </div>
        <h1 className="text-2xl font-semibold tracking-tight text-slate-50">
          智驾路测 Corner Case 挖掘与仿真闭环
        </h1>
        <p className="mt-2 text-[13px] leading-relaxed text-slate-400">
          多工具协同 Agent：规范 RAG 检索 · 路测接管日志查询 · 运动学时序图表 · 仿真回归工单闭环
        </p>
      </div>

      <div className="grid gap-3 md:grid-cols-3">
        {PRESET_PROMPTS.map((p, idx) => {
          const Icon = p.icon;
          return (
            <button
              key={idx}
              type="button"
              disabled={disabled}
              onClick={() => onSelect(p.prompt)}
              className="group rounded-xl border border-cockpit-700 bg-cockpit-850 p-4 text-left transition-all hover:border-accent/50 hover:bg-cockpit-800 disabled:cursor-not-allowed disabled:opacity-50"
            >
              <div className="mb-3 flex h-8 w-8 items-center justify-center rounded-lg border border-accent/25 bg-accent/10">
                <Icon size={16} className="text-accent" />
              </div>
              <div className="mb-1 text-[13px] font-medium text-slate-100 group-hover:text-accent">{p.title}</div>
              <p className="text-[12px] leading-relaxed text-slate-400">{p.desc}</p>
              <p className="mt-3 line-clamp-2 text-[11px] leading-relaxed text-slate-500">“{p.prompt}”</p>
            </button>
          );
        })}
      </div>

      <div className="mt-8 grid grid-cols-2 gap-2 text-[11px] text-slate-500 md:grid-cols-4">
        {[
          ["adas_spec_rag", "ODD 规范 / 安全标准"],
          ["roadtest_telemetry_sql", "接管日志 / CAN 摘要"],
          ["render_kinematics_chart", "车速 / TTC 双轴曲线"],
          ["create_sim_issue", "仿真回归工单"],
        ].map(([name, desc]) => (
          <div key={name} className="rounded-lg border border-cockpit-700 bg-cockpit-900 px-2.5 py-2">
            <div className="font-mono text-[11px] text-sky-400">{name}</div>
            <div className="mt-0.5 text-slate-500">{desc}</div>
          </div>
        ))}
      </div>
    </div>
  );
}
