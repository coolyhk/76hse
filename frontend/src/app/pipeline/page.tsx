"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Clock,
  Database,
  Download,
  Loader2,
  Play,
  RefreshCw,
  XCircle,
} from "lucide-react";
import {
  fetchPipelineStatus,
  getSnapshotsCsvUrl,
  triggerManualSync,
} from "@/lib/api";
import { DISTRICTS_META } from "@/lib/districts-meta";
import type { PipelineStatusResponse } from "@/lib/types";

function StatusBadge({ status }: { status: string }) {
  const s = status.toUpperCase();
  if (s === "SUCCESS") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-emerald-600/10 border border-emerald-600/25 px-2.5 py-0.5 text-xs font-semibold text-accent-up">
        <CheckCircle2 className="h-3.5 w-3.5" />
        正常
      </span>
    );
  }
  if (s === "PARTIAL") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-amber-600/10 border border-amber-600/25 px-2.5 py-0.5 text-xs font-semibold text-accent-warn">
        <AlertTriangle className="h-3.5 w-3.5" />
        部分完成
      </span>
    );
  }
  if (s === "RUNNING") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-sky-600/10 border border-sky-600/25 px-2.5 py-0.5 text-xs font-semibold text-accent-ask">
        <Loader2 className="h-3.5 w-3.5 animate-spin" />
        執行中
      </span>
    );
  }
  if (s === "FAILED") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-red-600/10 border border-red-600/25 px-2.5 py-0.5 text-xs font-semibold text-accent-down">
        <XCircle className="h-3.5 w-3.5" />
        失敗
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 rounded-full bg-inset border border-line px-2.5 py-0.5 text-xs font-medium text-muted">
      待命
    </span>
  );
}

function summarizeTrace(trace: string | null | undefined): string {
  if (!trace) return "—";
  const lines = trace
    .split("\n")
    .map((l) => l.trim())
    .filter(Boolean);
  if (lines.length === 0) return "—";
  // If Python traceback, show the final exception line instead of "Traceback (most recent call last):"
  if (lines[0].startsWith("Traceback")) {
    return lines[lines.length - 1];
  }
  return lines[0];
}

export default function PipelinePage() {
  const [statusData, setStatusData] = useState<PipelineStatusResponse | null>(
    null
  );
  const [loading, setLoading] = useState<boolean>(true);
  const [toast, setToast] = useState<string | null>(null);
  const [csvDistrict, setCsvDistrict] = useState<string>("");
  const [logFilter, setLogFilter] = useState<string>("ALL");
  const [expandedRunId, setExpandedRunId] = useState<number | null>(null);

  const loadStatus = useCallback(async () => {
    try {
      const res = await fetchPipelineStatus();
      setStatusData(res);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadStatus();
  }, [loadStatus]);

  useEffect(() => {
    if (!statusData?.sync_state.is_running) return;
    const id = window.setInterval(() => {
      loadStatus();
    }, 3000);
    return () => window.clearInterval(id);
  }, [statusData?.sync_state.is_running, loadStatus]);

  const handleSync = async (sources: string[]) => {
    try {
      const res = await triggerManualSync(sources);
      setToast(res.message);
      await loadStatus();
    } catch (err) {
      setToast(err instanceof Error ? err.message : "觸發同步失敗");
    }
  };

  const isRunning = Boolean(statusData?.sync_state.is_running);

  const healthSummary = useMemo(() => {
    const sources = statusData?.sources || [];
    if (sources.length === 0) return null;
    const okCount = sources.filter(
      (s) => s.last_status.toUpperCase() === "SUCCESS"
    ).length;
    const failCount = sources.filter(
      (s) => s.last_status.toUpperCase() === "FAILED"
    ).length;
    return { total: sources.length, okCount, failCount };
  }, [statusData?.sources]);

  const filteredRuns = useMemo(() => {
    const runs = statusData?.recent_runs || [];
    if (logFilter === "ALL") return runs;
    if (logFilter === "ISSUES") {
      return runs.filter((r) => {
        const s = r.status.toUpperCase();
        return s === "FAILED" || s === "PARTIAL";
      });
    }
    return runs.filter((r) => r.source.toLowerCase() === logFilter);
  }, [statusData?.recent_runs, logFilter]);

  return (
    <div className="space-y-6">
      {/* Top Control Header */}
      <section className="rounded-2xl border border-line bg-surface shadow-sm overflow-hidden">
        <div className="p-5 sm:p-6">
          <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2.5">
                <Activity className="h-5 w-5 shrink-0 text-accent-up" />
                <h1 className="text-xl font-bold tracking-tight text-ink">
                  數據管道與健康狀態
                </h1>
                {healthSummary && (
                  <span
                    className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-semibold tabular-nums ${
                      isRunning
                        ? "border-sky-600/25 bg-sky-600/10 text-accent-ask"
                        : healthSummary.failCount > 0
                        ? "border-red-600/25 bg-red-600/10 text-accent-down"
                        : "border-emerald-600/25 bg-emerald-600/10 text-accent-up"
                    }`}
                  >
                    {isRunning
                      ? `同步中 · ${statusData?.sync_state.active_source || "..."}`
                      : healthSummary.failCount > 0
                      ? `${healthSummary.failCount} 個來源異常`
                      : `${healthSummary.okCount}/${healthSummary.total} 來源正常`}
                  </span>
                )}
              </div>
              <p className="mt-1.5 text-xs text-muted">
                模組化 Adapter 架構：單一網站異常或限流時自動隔離錯誤，不影響其他地產平台更新
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-2.5">
              <button
                type="button"
                disabled={isRunning}
                onClick={() => handleSync(["all"])}
                className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-700 px-4 py-2 text-xs font-semibold text-[#FAF7F0] shadow-sm hover:bg-emerald-600 dark:bg-emerald-500 dark:text-slate-950 dark:hover:bg-emerald-400 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-500/60 disabled:opacity-50 transition"
              >
                {isRunning ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <RefreshCw className="h-4 w-4" />
                )}
                {isRunning
                  ? `同步執行中 (${statusData?.sync_state.active_source || "..."})`
                  : "全部來源立即同步"}
              </button>

              <div className="inline-flex items-center rounded-xl border border-line bg-inset/70 p-1">
                <select
                  aria-label="選擇匯出分區"
                  value={csvDistrict}
                  onChange={(e) => setCsvDistrict(e.target.value)}
                  className="bg-transparent px-2.5 py-1 text-xs text-ink focus:outline-none"
                >
                  <option value="" className="bg-surface text-ink">
                    全部十二區快照
                  </option>
                  {DISTRICTS_META.map((d) => (
                    <option
                      key={d.code}
                      value={d.code}
                      className="bg-surface text-ink"
                    >
                      {d.label}
                    </option>
                  ))}
                </select>
                <a
                  href={getSnapshotsCsvUrl(csvDistrict || undefined)}
                  download
                  className="inline-flex items-center gap-1 rounded-lg bg-surface border border-line px-3 py-1 text-xs font-semibold text-accent-ask hover:border-line-strong focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-500/50 transition"
                >
                  <Download className="h-3.5 w-3.5" />
                  匯出 CSV
                </a>
              </div>
            </div>
          </div>

          {toast && (
            <div className="mt-4 flex items-center justify-between gap-3 rounded-xl border border-sky-600/30 bg-sky-600/10 px-4 py-2.5 text-xs text-accent-ask">
              <span>{toast}</span>
              <button
                type="button"
                onClick={() => setToast(null)}
                className="text-xs font-semibold opacity-75 hover:opacity-100"
              >
                關閉
              </button>
            </div>
          )}
        </div>

        {/* Flattened Scheduler & Database Metrics Strip */}
        <div className="grid grid-cols-2 sm:grid-cols-4 border-t border-line bg-inset/40 divide-y sm:divide-y-0 sm:divide-x divide-line">
          <div className="px-5 py-3.5">
            <div className="flex items-center gap-1.5 text-xs text-muted">
              <Clock className="h-3.5 w-3.5 text-accent-up" />
              每日自動排程
            </div>
            <div className="mt-1 text-base font-bold tabular-nums text-ink">
              {statusData?.sync_state.schedule_cron || "08:30 HKT"}
            </div>
            <div className="mt-0.5 text-xs text-subtle tabular-nums truncate">
              下次：
              {statusData?.sync_state.next_scheduled_run_hkt
                ? statusData.sync_state.next_scheduled_run_hkt
                    .replace("T", " ")
                    .slice(5, 16)
                : "已啟用"}
            </div>
          </div>

          <div className="px-5 py-3.5">
            <div className="flex items-center gap-1.5 text-xs text-muted">
              <Database className="h-3.5 w-3.5 text-accent-ask" />
              實時抓取成交
            </div>
            <div className="mt-1 text-base font-bold tabular-nums text-ink">
              {(statusData?.db_totals.live_transactions || 0).toLocaleString()}{" "}
              <span className="text-xs font-normal text-muted">宗</span>
            </div>
            <div className="mt-0.5 text-xs text-subtle tabular-nums">
              含歷史共{" "}
              {(statusData?.db_totals.total_transactions || 0).toLocaleString()}{" "}
              宗
            </div>
          </div>

          <div className="px-5 py-3.5">
            <div className="text-xs text-muted">實時活躍放盤</div>
            <div className="mt-1 text-base font-bold tabular-nums text-accent-ask">
              {(statusData?.db_totals.live_listings || 0).toLocaleString()}{" "}
              <span className="text-xs font-normal text-muted">個</span>
            </div>
            <div className="mt-0.5 text-xs text-subtle tabular-nums">
              歷史快照{" "}
              {(statusData?.db_totals.total_snapshots || 0).toLocaleString()} 列
            </div>
          </div>

          <div className="px-5 py-3.5">
            <div className="text-xs text-muted">CCL 每週宏觀指數</div>
            <div className="mt-1 text-base font-bold tabular-nums text-accent-warn">
              {(statusData?.db_totals.total_ccl_rows || 0).toLocaleString()}{" "}
              <span className="text-xs font-normal text-muted">筆</span>
            </div>
            <div className="mt-0.5 text-xs text-subtle">
              SQLite WAL 高併發模式
            </div>
          </div>
        </div>
      </section>

      {/* 4 Source Health Cards */}
      <section className="grid grid-cols-1 gap-4 md:grid-cols-2">
        {loading
          ? [1, 2, 3, 4].map((i) => (
              <div
                key={i}
                className="h-44 animate-pulse rounded-2xl border border-line bg-surface"
              />
            ))
          : (statusData?.sources || []).map((src) => {
              const activeThis =
                isRunning && statusData?.sync_state.active_source === src.source;
              const effectiveStatus = activeThis ? "RUNNING" : src.last_status;
              const isFailed = effectiveStatus.toUpperCase() === "FAILED";
              const addedTotal = src.last_tx_added + src.last_listings_added;

              return (
                <article
                  key={src.source}
                  className={`flex flex-col justify-between rounded-2xl border bg-surface p-5 shadow-sm transition-colors ${
                    isFailed
                      ? "border-red-600/35"
                      : activeThis
                      ? "border-sky-600/40"
                      : "border-line hover:border-line-strong"
                  }`}
                >
                  {/* Card Header */}
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <h2 className="text-base font-bold text-ink">
                        {src.name_zh}
                      </h2>
                      <p className="mt-0.5 text-xs text-muted truncate">
                        {src.domain} ·{" "}
                        <span className="text-subtle">{src.mode}</span>
                      </p>
                    </div>
                    <StatusBadge status={effectiveStatus} />
                  </div>

                  {/* Flattened 3-Column Metrics Row */}
                  <div className="mt-4 grid grid-cols-3 gap-4 border-y border-line py-3.5">
                    <div>
                      <div className="text-xs text-muted">累計成交</div>
                      <div className="mt-1 text-lg font-bold tabular-nums text-ink">
                        {src.total_live_transactions.toLocaleString()}
                        <span className="ml-1 text-xs font-normal text-muted">
                          宗
                        </span>
                      </div>
                    </div>
                    <div>
                      <div className="text-xs text-muted">累計放盤</div>
                      <div className="mt-1 text-lg font-bold tabular-nums text-accent-ask">
                        {src.total_live_listings.toLocaleString()}
                        <span className="ml-1 text-xs font-normal text-muted">
                          個
                        </span>
                      </div>
                    </div>
                    <div>
                      <div className="text-xs text-muted">上次新增</div>
                      <div
                        className={`mt-1 text-lg font-bold tabular-nums ${
                          addedTotal > 0 ? "text-accent-up" : "text-muted"
                        }`}
                      >
                        +{addedTotal.toLocaleString()}
                        <span className="ml-1 text-xs font-normal text-muted">
                          筆
                        </span>
                      </div>
                    </div>
                  </div>

                  {/* Card Footer */}
                  <div className="mt-3.5 flex flex-wrap items-center justify-between gap-2 text-xs">
                    <span className="text-muted tabular-nums">
                      上次執行：
                      {src.last_run_at
                        ? `${src.last_run_at.replace("T", " ").slice(0, 19)}${
                            src.last_duration_ms !== null &&
                            src.last_duration_ms !== undefined
                              ? ` (${(src.last_duration_ms / 1000).toFixed(1)}s)`
                              : ""
                          }`
                        : "尚未執行"}
                    </span>

                    <button
                      type="button"
                      disabled={isRunning}
                      onClick={() => handleSync([src.source])}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-inset/70 px-3 py-1.5 font-semibold text-ink hover:border-line-strong hover:text-accent-up focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-500/50 disabled:opacity-50 transition"
                    >
                      <Play className="h-3 w-3" />
                      單獨同步
                    </button>
                  </div>
                </article>
              );
            })}
      </section>

      {/* Scraper Runs History Log Table */}
      <section className="rounded-2xl border border-line bg-surface shadow-sm overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-3 px-5 pt-5 pb-3.5">
          <div>
            <h2 className="text-base font-bold text-ink">最近爬蟲執行日誌</h2>
            <p className="mt-0.5 text-xs text-muted">
              點擊含錯誤訊息的紀錄列可展開完整 Traceback
            </p>
          </div>
          <span className="text-xs tabular-nums text-muted">
            顯示 {filteredRuns.length} 筆紀錄
          </span>
        </div>

        {/* Full-bleed Filter Band */}
        <div className="flex flex-wrap items-center gap-1.5 border-y border-line bg-inset/50 px-5 py-2.5 text-xs">
          {[
            { key: "ALL", label: "全部" },
            { key: "ISSUES", label: "僅看異常" },
            { key: "28hse", label: "28Hse" },
            { key: "centanet", label: "中原" },
            { key: "midland", label: "美聯" },
            { key: "ricacorp", label: "利嘉閣" },
          ].map((item) => {
            const active = logFilter === item.key;
            return (
              <button
                key={item.key}
                type="button"
                onClick={() => setLogFilter(item.key)}
                className={`rounded-lg px-2.5 py-1 font-medium transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-500/50 ${
                  active
                    ? "bg-surface text-ink border border-line-strong shadow-xs"
                    : "text-muted hover:text-ink border border-transparent"
                }`}
              >
                {item.label}
              </button>
            );
          })}
        </div>

        <div className="overflow-x-auto px-5 pb-4">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-line text-muted">
                <th className="py-3 pr-3 font-medium">ID</th>
                <th className="py-3 px-3 font-medium">開始時間 (HKT)</th>
                <th className="py-3 px-3 font-medium">來源</th>
                <th className="py-3 px-3 font-medium">觸發</th>
                <th className="py-3 px-3 font-medium">狀態</th>
                <th className="py-3 px-3 text-right font-medium">新增成交</th>
                <th className="py-3 px-3 text-right font-medium">新增放盤</th>
                <th className="py-3 px-3 text-right font-medium">耗時</th>
                <th className="py-3 pl-3 font-medium">備註 / 錯誤摘要</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {filteredRuns.length === 0 ? (
                <tr>
                  <td colSpan={9} className="py-10 text-center text-muted">
                    目前篩選條件下暫無執行紀錄
                  </td>
                </tr>
              ) : (
                filteredRuns.map((run) => {
                  const hasTrace = Boolean(run.error_trace);
                  const isExpanded = expandedRunId === run.id;
                  return (
                    <React.Fragment key={run.id}>
                      <tr
                        onClick={() => {
                          if (hasTrace) {
                            setExpandedRunId(isExpanded ? null : run.id);
                          }
                        }}
                        className={`text-ink transition-colors ${
                          hasTrace
                            ? "cursor-pointer hover:bg-hover/50"
                            : "hover:bg-hover/30"
                        }`}
                      >
                        <td className="py-3 pr-3 tabular-nums text-muted whitespace-nowrap">
                          #{run.id}
                        </td>
                        <td className="py-3 px-3 tabular-nums whitespace-nowrap">
                          {run.started_at.replace("T", " ").slice(0, 19)}
                        </td>
                        <td className="py-3 px-3 font-semibold uppercase whitespace-nowrap">
                          {run.source}
                        </td>
                        <td className="py-3 px-3 text-muted whitespace-nowrap">
                          {run.trigger_type}
                        </td>
                        <td className="py-3 px-3 whitespace-nowrap">
                          <StatusBadge status={run.status} />
                        </td>
                        <td className="py-3 px-3 text-right tabular-nums whitespace-nowrap">
                          +{run.tx_added}
                        </td>
                        <td className="py-3 px-3 text-right tabular-nums whitespace-nowrap">
                          +{run.listings_added}
                        </td>
                        <td className="py-3 px-3 text-right tabular-nums text-muted whitespace-nowrap">
                          {run.duration_ms !== null &&
                          run.duration_ms !== undefined
                            ? `${(run.duration_ms / 1000).toFixed(1)}s`
                            : "—"}
                        </td>
                        <td className="py-3 pl-3 max-w-xs text-muted">
                          {hasTrace ? (
                            <div className="flex items-center gap-1.5">
                              {isExpanded ? (
                                <ChevronDown className="h-3.5 w-3.5 shrink-0 text-accent-down" />
                              ) : (
                                <ChevronRight className="h-3.5 w-3.5 shrink-0 text-muted" />
                              )}
                              <span className="truncate font-mono text-xs text-ink">
                                {summarizeTrace(run.error_trace)}
                              </span>
                            </div>
                          ) : (
                            "—"
                          )}
                        </td>
                      </tr>
                      {hasTrace && isExpanded && (
                        <tr className="bg-inset/60">
                          <td colSpan={9} className="px-4 py-3">
                            <pre className="max-h-64 overflow-auto whitespace-pre-wrap break-all rounded-lg border border-line bg-surface p-3 font-mono text-xs text-muted leading-relaxed">
                              {run.error_trace}
                            </pre>
                          </td>
                        </tr>
                      )}
                    </React.Fragment>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
