"use client";

import { useEffect, useRef, useState } from "react";

import { api, ApiError, type AuthHeaders, type DataExplorerRows, type DataExplorerTable } from "@/lib/api";

import { DATA_EXPLORER_PAGE_SIZE, Field, selectCls } from "./adminShared";

export function DataExplorerSection({ headers, active }: { headers: AuthHeaders; active: boolean }) {
  const [tables, setTables] = useState<DataExplorerTable[] | null>(null);
  const [tablesError, setTablesError] = useState<string | null>(null);
  const [selectedTable, setSelectedTable] = useState<string>("");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [sort, setSort] = useState<string | null>(null);
  const [dir, setDir] = useState<"asc" | "desc">("asc");
  const [data, setData] = useState<DataExplorerRows | null>(null);
  const [rowsLoading, setRowsLoading] = useState(false);
  const [rowsError, setRowsError] = useState<string | null>(null);
  const hasLoadedTables = useRef(false);

  // Fetch the table list once, the first time this tab is opened.
  useEffect(() => {
    if (!active || hasLoadedTables.current || !headers) return;
    hasLoadedTables.current = true;
    api
      .listDataExplorerTables(headers)
      .then((res) => {
        setTables(res.tables);
        if (res.tables.length > 0) setSelectedTable(res.tables[0].key);
      })
      .catch((err) => setTablesError(err instanceof ApiError ? err.message : "Failed to load table list."));
  }, [active, headers]);

  // Fetch the current page of rows whenever the table/search/page changes.
  useEffect(() => {
    if (!active || !selectedTable || !headers) return;
    let cancelled = false;
    setRowsLoading(true);
    setRowsError(null);
    api
      .getDataExplorerRows(headers, selectedTable, {
        page,
        page_size: DATA_EXPLORER_PAGE_SIZE,
        q: search || undefined,
        sort,
        dir,
      })
      .then((res) => {
        if (!cancelled) setData(res);
      })
      .catch((err) => {
        if (!cancelled) setRowsError(err instanceof ApiError ? err.message : "Failed to load rows.");
      })
      .finally(() => {
        if (!cancelled) setRowsLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [active, headers, selectedTable, search, page, sort, dir]);

  // A new table clears any column sort that doesn't exist there.
  useEffect(() => {
    setSort(null);
    setDir("asc");
  }, [selectedTable]);

  function toggleSort(col: string) {
    setPage(1);
    if (sort === col) {
      setDir((d) => (d === "asc" ? "desc" : "asc"));
    } else {
      setSort(col);
      setDir("asc");
    }
  }

  function formatCell(value: unknown): string {
    if (value === null || value === undefined) return "—";
    if (typeof value === "boolean") return value ? "Yes" : "No";
    if (typeof value === "string" && /^\d{4}-\d{2}-\d{2}([T ]\d{2}:\d{2}:\d{2})?/.test(value)) {
      const d = new Date(value);
      if (!Number.isNaN(d.getTime())) {
        return value.length > 10 ? d.toLocaleString() : d.toLocaleDateString();
      }
    }
    return String(value);
  }

  if (tablesError) {
    return <p className="mt-4 text-sm text-red-600">{tablesError}</p>;
  }
  if (!tables) {
    return <p className="mt-4 text-sm text-slate-500">Loading tables…</p>;
  }

  const totalPages = data ? Math.max(1, Math.ceil(data.total / DATA_EXPLORER_PAGE_SIZE)) : 1;

  return (
    <div id="admin-explorer" className="mt-4">
      <div className="flex min-w-0 flex-wrap items-end gap-3 rounded-xl border bg-white p-4 shadow-sm" style={{ borderColor: "#eadfd8" }}>
        <Field label="Table" className="min-w-0 max-w-full">
          <select
            value={selectedTable}
            onChange={(e) => {
              setSelectedTable(e.target.value);
              setPage(1);
            }}
            className={`${selectCls} w-full min-w-0 max-w-[16rem] sm:w-auto`}
            style={{ borderColor: "var(--dt-border-medium)" }}
            aria-label="Data Explorer table"
          >
            {tables.map((t) => (
              <option key={t.key} value={t.key}>
                {t.label}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Search">
          <input
            type="search"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
            placeholder="Search…"
            aria-label="Search Data Explorer rows"
            className="w-56 dt-control"
            style={{ borderColor: "var(--dt-border-medium)" }}
          />
        </Field>
        {data && (
          <p className="pb-1.5 text-xs text-slate-500">
            {data.total} row{data.total === 1 ? "" : "s"} total
          </p>
        )}
      </div>

      {rowsError && <p className="mt-3 text-sm text-red-600">{rowsError}</p>}

      {rowsLoading && !data ? (
        <p className="mt-4 text-sm text-slate-500">Loading rows…</p>
      ) : data ? (
        <>
          <div className="mt-3 max-w-full overflow-x-auto rounded-xl border bg-white shadow-sm" style={{ borderColor: "#eadfd8" }}>
            <table className="w-full text-left text-sm">
              <thead style={{ background: "var(--dt-surface-50)" }}>
                <tr>
                  {data.columns.map((col) => {
                    const sortable = col.sortable !== false;
                    const activeSort = sort === col.key;
                    return (
                      <th
                        key={col.key}
                        className="px-4 py-2 whitespace-nowrap"
                        aria-sort={activeSort ? (dir === "asc" ? "ascending" : "descending") : "none"}
                      >
                        {sortable ? (
                          <button
                            type="button"
                            onClick={() => toggleSort(col.key)}
                            className="inline-flex items-center gap-1 font-medium hover:underline"
                          >
                            {col.label}
                            <span aria-hidden="true" className="text-xs" style={{ opacity: activeSort ? 1 : 0.3 }}>
                              {activeSort ? (dir === "asc" ? "▲" : "▼") : "▲▼"}
                            </span>
                          </button>
                        ) : (
                          col.label
                        )}
                        {col.diagnostic && <span className="ml-1 text-[10px] font-normal text-slate-400">(diagnostic)</span>}
                      </th>
                    );
                  })}
                </tr>
              </thead>
              <tbody>
                {data.rows.length === 0 ? (
                  <tr>
                    <td colSpan={data.columns.length} className="px-4 py-4 text-center text-slate-500">
                      No rows found.
                    </td>
                  </tr>
                ) : (
                  data.rows.map((row, ri) => (
                    <tr key={ri} className="border-t" style={{ borderColor: "var(--dt-border-base)" }}>
                      {data.columns.map((col) => (
                        <td key={col.key} className="px-4 py-2 whitespace-nowrap">
                          {formatCell(row[col.key])}
                        </td>
                      ))}
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>

          <div className="mt-3 flex items-center gap-3">
            <button
              type="button"
              className={selectCls}
              disabled={page <= 1 || rowsLoading}
              onClick={() => setPage((p) => Math.max(1, p - 1))}
            >
              Previous
            </button>
            <span className="text-xs text-slate-500">
              Page {data.page} of {totalPages}
            </span>
            <button
              type="button"
              className={selectCls}
              disabled={page >= totalPages || rowsLoading}
              onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
            >
              Next
            </button>
          </div>
        </>
      ) : null}
    </div>
  );
}
