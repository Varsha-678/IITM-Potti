import React, { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { RefreshCw, Search } from "lucide-react";
import {
  clearAdminSession,
  extractErrorMessage,
  fetchAuditLogs,
} from "../services/api";

export default function AdminAuditLogsPage() {
  const navigate = useNavigate();
  const [actionFilter, setActionFilter] = useState("ALL");
  const [search, setSearch] = useState("");
  const [logs, setLogs] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadLogs = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const data = await fetchAuditLogs({
        action: actionFilter,
        search: search.trim() || undefined,
      });
      setLogs(data.items || []);
    } catch (err) {
      if (err?.response?.status === 401) {
        clearAdminSession();
        navigate("/admin/login", { replace: true });
        return;
      }
      setError(extractErrorMessage(err, "Failed to load audit logs."));
    } finally {
      setLoading(false);
    }
  }, [navigate, actionFilter, search]);

  useEffect(() => {
    loadLogs();
  }, [loadLogs]);

  return (
    <div className="admin-card">
      <div className="toolbar-row">
        <div>
          <h2 style={{ fontSize: "18px", fontWeight: 700 }}>Admin Audit Logs</h2>
          <p style={{ fontSize: "13px", color: "#64748b", marginTop: "2px" }}>
            Tracks admin logins, unblocking, counter resets, deletions, and exports.
          </p>
        </div>

        <button type="button" className="btn-outline" onClick={loadLogs}>
          <RefreshCw size={15} />
          Refresh
        </button>
      </div>

      <div className="toolbar-row">
        <div className="toolbar-group">
          <div className="search-box">
            <Search size={15} color="#64748b" />
            <input
              type="text"
              placeholder="Search admin, target user, or description..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </div>

          <select
            className="admin-select"
            value={actionFilter}
            onChange={(e) => setActionFilter(e.target.value)}
          >
            <option value="ALL">All Actions</option>
            <option value="ADMIN_LOGIN">ADMIN_LOGIN</option>
            <option value="ADMIN_LOGIN_FAILED">ADMIN_LOGIN_FAILED</option>
            <option value="ADMIN_LOGOUT">ADMIN_LOGOUT</option>
            <option value="UNBLOCK_USER">UNBLOCK_USER</option>
            <option value="RESET_COUNTERS">RESET_COUNTERS</option>
            <option value="DELETE_USER">DELETE_USER</option>
            <option value="EXPORT_EXCEL">EXPORT_EXCEL</option>
            <option value="EXPORT_PDF">EXPORT_PDF</option>
          </select>
        </div>
      </div>

      {error && (
        <div className="badge badge-danger" style={{ marginBottom: "12px", padding: "8px 12px" }}>
          {error}
        </div>
      )}

      {loading ? (
        <div className="empty-state">Loading audit logs...</div>
      ) : logs.length === 0 ? (
        <div className="empty-state">No audit logs recorded yet.</div>
      ) : (
        <div className="table-wrap">
          <table className="admin-table">
            <thead>
              <tr>
                <th>Timestamp</th>
                <th>Admin</th>
                <th>Action</th>
                <th>Target User</th>
                <th>Description</th>
                <th>IP</th>
              </tr>
            </thead>
            <tbody>
              {logs.map((log) => (
                <tr key={log.id}>
                  <td>{new Date(log.created_at).toLocaleString()}</td>
                  <td>{log.admin_username}</td>
                  <td>
                    <span
                      className={`badge ${
                        log.action.includes("FAILED") || log.action.includes("DELETE")
                          ? "badge-danger"
                          : log.action.includes("UNBLOCK") || log.action.includes("RESET")
                          ? "badge-success"
                          : "badge-info"
                      }`}
                    >
                      {log.action}
                    </span>
                  </td>
                  <td>{log.target_user || "—"}</td>
                  <td>{log.description}</td>
                  <td>{log.ip_address || "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
