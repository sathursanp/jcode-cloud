"use client";

import type { SessionTodoItem, SwarmWorkerSummary } from "@/lib/api";

function planItems(plan: unknown): Array<{ id: string; label: string; status: string }> {
  const source = Array.isArray(plan) ? plan : plan && typeof plan === "object" ? ((plan as Record<string, unknown>).items ?? (plan as Record<string, unknown>).nodes) : null;
  if (!Array.isArray(source)) return [];
  return source.map((item, index) => {
    const value = item && typeof item === "object" ? item as Record<string, unknown> : {};
    return { id: String(value.id ?? value.key ?? index), label: String(value.content ?? value.label ?? value.title ?? value.name ?? `Plan item ${index + 1}`), status: String(value.status ?? "pending") };
  });
}

function Count({ completed, total, loading, error }: { completed: number; total: number; loading: boolean; error: boolean }) {
  if (loading) return <span className="inspector-count">…</span>;
  if (error) return <span className="inspector-count">—</span>;
  return <span className="inspector-count">{completed}<small> / {total}</small></span>;
}

export function SwarmInspector({ workers, todos, plan, loading, error, onSelectWorker }: {
  workers: SwarmWorkerSummary[];
  todos: SessionTodoItem[];
  plan: unknown;
  loading: boolean;
  error: boolean;
  onSelectWorker: (worker: SwarmWorkerSummary) => void;
}) {
  const live = workers.filter((worker) => worker.alive);
  const ended = workers.filter((worker) => !worker.alive);
  const items = planItems(plan);
  return <aside className="chat-inspector" aria-label="Swarm and session context">
    <section className="inspector-section">
      <header className="inspector-section-head"><div><p className="chat-eyebrow">coordination</p><h2>Swarm workers</h2></div><Count completed={live.length} total={workers.length} loading={loading} error={error} /></header>
      {live.length ? <div className="worker-list">{live.map((worker) => {
        const state = /failed|error/i.test(worker.status) ? "failed" : /completed|ready|done|stopped/i.test(worker.status) ? "complete" : "running";
        const percent = worker.todos_total ? Math.min(100, worker.todos_completed / worker.todos_total * 100) : 0;
        return <button type="button" className="worker-card" key={worker.id} onClick={() => onSelectWorker(worker)}>
          <i className={`worker-status-dot worker-status-dot--${state}`} aria-label={state} />
          <span className="worker-card-main"><span className="worker-name-line"><strong>{worker.short_name || worker.id.slice(-8)}</strong><span>{worker.label || worker.title}</span></span>
            <span className="worker-model-line">{worker.model || worker.provider || "Model unknown"} · {worker.status}</span>
            {worker.todos_total > 0 ? <span className="worker-progress"><i><b style={{ width: `${percent}%` }} /></i><small>{worker.todos_completed}/{worker.todos_total} todos</small></span> : null}
            {worker.output_tail ? <span className="worker-output">{worker.output_tail}</span> : null}
          </span><span aria-hidden="true">↗</span>
        </button>;
      })}</div> : <p className="inspector-empty">{loading ? "Loading worker metadata…" : error ? "Worker metadata unavailable." : workers.length ? "No live workers." : "No workers attached to this session."}</p>}
      {ended.length ? <details className="ended-workers"><summary>Ended workers · {ended.length}</summary>{ended.map((worker) => <button type="button" key={worker.id} onClick={() => onSelectWorker(worker)}>{worker.label || worker.title} · {worker.short_name || worker.id.slice(-8)} · {worker.status}</button>)}</details> : null}
    </section>
    <section className="inspector-section">
      <header className="inspector-section-head"><div><p className="chat-eyebrow">execution</p><h2>Plan &amp; todos</h2></div><Count completed={todos.filter((todo) => todo.status === "completed").length} total={todos.length} loading={loading} error={error} /></header>
      {items.length ? <div className="swarm-plan-list"><p className="inspector-subhead">Swarm plan</p>{items.map((item) => <div className="plan-item" key={item.id}><i className={`todo-check${item.status === "completed" ? " done" : item.status === "in_progress" ? " active" : ""}`} /><span>{item.label}</span><small>{item.status.replaceAll("_", " ")}</small></div>)}</div> : null}
      {todos.length ? <ul className="todo-list">{todos.map((todo) => <li className="todo-item" key={todo.id}><i className={`todo-check${todo.status === "completed" ? " done" : todo.status === "in_progress" ? " active" : ""}`} /><span><span>{todo.content}</span>{todo.confidence ? <small>{todo.confidence}</small> : null}</span></li>)}</ul>
        : <p className="inspector-empty">{loading ? "Loading todos…" : error ? "Todo metadata unavailable." : items.length ? "No todos recorded." : "No plan or todos recorded."}</p>}
    </section>
  </aside>;
}
