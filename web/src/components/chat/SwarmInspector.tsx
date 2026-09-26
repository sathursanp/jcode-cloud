"use client";

import { shortSessionName } from "@/lib/format";
import type { SessionTodoItem, SwarmWorkerSummary } from "@/lib/api";

interface PlanItem {
  id: string;
  label: string;
  status: string;
}

interface SwarmInspectorProps {
  workers: SwarmWorkerSummary[];
  todos: SessionTodoItem[];
  swarmPlan: unknown;
  /** True until the session metadata read lands; counts are partial before that, so show loading. */
  metadataLoading: boolean;
  /** True when that read failed; the totals are unknown then, so no count is claimed. */
  metadataError: boolean;
  onSelectWorker: (worker: SwarmWorkerSummary) => void;
}

/** A count is only shown once it can be trusted; a failed metadata read leaves it unknown. */
function CountChip({ completed, total, loading, failed }: { completed: number; total: number; loading: boolean; failed: boolean }) {
  if (loading) return <span className="inspector-loading" role="status">loading…</span>;
  if (failed) return null;
  return <span className="inspector-count">{completed}<span> / {total}</span></span>;
}

function planItems(plan: unknown): PlanItem[] {
  const source = Array.isArray(plan) ? plan : plan && typeof plan === "object"
    ? ((plan as Record<string, unknown>).items ?? (plan as Record<string, unknown>).nodes)
    : null;
  if (!Array.isArray(source)) return [];
  return source.map((item, index) => {
    const value = item && typeof item === "object" ? item as Record<string, unknown> : {};
    return {
      id: String(value.id ?? value.key ?? index),
      label: String(value.content ?? value.label ?? value.title ?? value.name ?? `Plan item ${index + 1}`),
      status: String(value.status ?? "pending"),
    };
  });
}

export function SwarmInspector({ workers, todos, swarmPlan, metadataLoading, metadataError, onSelectWorker }: SwarmInspectorProps) {
  const liveWorkers = workers.filter((worker) => worker.alive);
  const endedWorkers = workers.filter((worker) => !worker.alive);
  const active = liveWorkers.length;
  const plan = planItems(swarmPlan);
  return (
    <aside className="chat-inspector" aria-label="Swarm and todos">
      <section className="inspector-section">
        <header className="inspector-section-head">
          <div><p className="chat-eyebrow">coordination</p><h2>Swarm workers</h2></div>
          <CountChip completed={active} total={workers.length} loading={metadataLoading} failed={metadataError} />
        </header>
        {liveWorkers.length ? <div className="worker-list">
          {liveWorkers.map((worker) => {
            const status = worker.status.toLowerCase();
            const stateClass = /failed|error/.test(status) ? "failed" : /completed|ready|done|stopped/.test(status) ? "complete" : "running";
            const shortName = worker.short_name || shortSessionName(worker.id);
            const percent = worker.todos_total ? Math.min(100, worker.todos_completed / worker.todos_total * 100) : 0;
            return <button type="button" className="worker-card" key={worker.id} onClick={() => onSelectWorker(worker)}>
              <span className={`worker-status-dot ${stateClass}`} aria-label={stateClass} />
              <span className="worker-card-main">
                <span className="worker-name-line"><strong>{shortName}</strong><span className="worker-label">{worker.label || worker.title}</span></span>
                <span className="worker-model-line">{worker.model || worker.provider || "model unknown"} · {worker.status}</span>
                {metadataLoading ? <span className="inspector-loading" role="status">todos loading…</span> : worker.todos_total > 0 ? <span className="worker-progress"><span><i style={{ width: `${percent}%` }} /></span><small>{worker.todos_completed}/{worker.todos_total} todos</small></span> : null}
                {worker.output_tail ? <span className="worker-output">{worker.output_tail}</span> : null}
              </span>
              <span className="worker-open" aria-hidden="true">↗</span>
            </button>;
          })}
        </div> : <p className="inspector-empty" role={metadataLoading ? "status" : undefined}>{workers.length ? "No live workers." : metadataError ? "Worker metadata unavailable." : metadataLoading ? "Loading workers…" : "No workers attached to this session."}</p>}
        {endedWorkers.length ? <details>
          <summary style={{ color: "var(--cyan)" }}>ended ({endedWorkers.length})</summary>
          <div className="worker-list" style={{ color: "var(--muted)", opacity: 0.65, paddingTop: 7 }}>
            {endedWorkers.map((worker) => <div key={worker.id} style={{ fontSize: 9 }}>
              {worker.label || worker.title || "Worker"} · {shortSessionName(worker.id)} · {worker.status}
            </div>)}
          </div>
        </details> : null}
      </section>

      <section className="inspector-section inspector-todos-section">
        <header className="inspector-section-head">
          <div><p className="chat-eyebrow">execution</p><h2>Plan &amp; todos</h2></div>
          <CountChip completed={todos.filter((todo) => todo.status === "completed").length} total={todos.length} loading={metadataLoading} failed={metadataError} />
        </header>
        {plan.length ? <div className="swarm-plan-list" aria-label="Swarm plan">
          <p className="inspector-subhead">swarm plan</p>
          {plan.map((item) => <div className="plan-item" key={item.id}><span className={`todo-check ${item.status === "completed" ? "done" : item.status === "in_progress" ? "active" : ""}`} /> <span>{item.label}</span><small>{item.status.replaceAll("_", " ")}</small></div>)}
        </div> : null}
        {!todos.length && metadataError ? <p className="inspector-empty">Todo metadata unavailable.</p> : metadataLoading && !todos.length ? <p className="inspector-empty" role="status">Loading todos…</p> : todos.length ? <ul className="todo-list">
          {todos.map((todo) => <li className={`todo-item todo-${todo.status}`} key={todo.id}>
            <span className={`todo-check ${todo.status === "completed" ? "done" : todo.status === "in_progress" ? "active" : ""}`} aria-hidden="true" />
            <span className="todo-copy"><span>{todo.content}</span>{todo.confidence ? <small>{todo.confidence}</small> : null}</span>
          </li>)}
        </ul> : !plan.length ? <p className="inspector-empty">No todos recorded for this session.</p> : null}
      </section>
    </aside>
  );
}
