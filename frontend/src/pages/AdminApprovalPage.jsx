import React, { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { RefreshCw, RotateCcw, Search, Trash2, Unlock } from "lucide-react";
import ConfirmDialog from "../components/ConfirmDialog";
import {
  clearAdminSession,
  deleteUserAttempt,
  extractErrorMessage,
  fetchAttemptRecords,
  unblockUserAttempt,
} from "../services/api";

export default function AdminApprovalPage() {
  const navigate = useNavigate();
  const [search, setSearch] = useState("");
  const [blockedOnly, setBlockedOnly] = useState(false);
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const [confirmState, setConfirmState] = useState({
    open: false,
    type: "",
    row: null,
  });
  const [actionLoading, setActionLoading] = useState(false);

  const loadAttempts = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const data = await fetchAttemptRecords({
        blocked_only: blockedOnly,
        search: search.trim() || undefined,
      });
      setItems(data.items || []);
    } catch (err) {
      if (err?.response?.status === 401) {
        clearAdminSession();
        navigate("/admin/login", { replace: true });
        return;
      }
      setError(extractErrorMessage(err, "Failed to load attempt records."));
    } finally {
      setLoading(false);
    }
  }, [navigate, blockedOnly, search]);

  useEffect(() => {
    loadAttempts();
  }, [loadAttempts]);

  const handleConfirmAction = async () => {
    const { type, row } = confirmState;
    if (!row) return;
    setActionLoading(true);
    setError("");
    setNotice("");
    try {
      if (type === "unblock") {
        await unblockUserAttempt(row.id);
        setNotice(
          `Unblocked ${row.ldap_username} (${row.whatsapp_number}) and reset counters to 0/3.`
        );
      } else if (type === "delete") {
        await deleteUserAttempt(row.id);
        setNotice(`Deleted attempt record for ${row.ldap_username}.`);
      }
      setConfirmState({ open: false, type: "", row: null });
      await loadAttempts();
    } catch (err) {
      setError(extractErrorMessage(err, "Action failed."));
    } finally {
      setActionLoading(false);
    }
  };

  return (
    <div className="admin-card">
      <div className="toolbar-row">
        <div>
          <h2 style={{ fontSize: "18px", fontWeight: 700 }}>
            Approval Section — Attempt Limits & Blocked Users
          </h2>
          <p style={{ fontSize: "13px", color: "#64748b", marginTop: "2px" }}>
            Review PostgreSQL OTP & reset counters, unblock locked users, or delete records.
          </p>
        </div>

        <button type="button" className="btn-outline" onClick={loadAttempts}>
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
              placeholder="Search user, email, or WhatsApp..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </div>

          <select
            className="admin-select"
            value={blockedOnly ? "BLOCKED" : "ALL"}
            onChange={(e) => setBlockedOnly(e.target.value === "BLOCKED")}
          >
            <option value="ALL">All Attempt Records</option>
            <option value="BLOCKED">Blocked Users Only</option>
          </select>
        </div>
      </div>

      {notice && (
        <div className="badge badge-success" style={{ marginBottom: "12px", padding: "8px 12px" }}>
          {notice}
        </div>
      )}
      {error && (
        <div className="badge badge-danger" style={{ marginBottom: "12px", padding: "8px 12px" }}>
          {error}
        </div>
      )}

      {loading ? (
        <div className="empty-state">Loading user attempt limits...</div>
      ) : items.length === 0 ? (
        <div className="empty-state">No blocked or attempted user records found.</div>
      ) : (
        <div className="table-wrap">
          <table className="admin-table">
            <thead>
              <tr>
                <th>S.No</th>
                <th>Name</th>
                <th>Email</th>
                <th>WhatsApp</th>
                <th>OTP Limit</th>
                <th>Reset Limit</th>
                <th>Status</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {items.map((row, idx) => (
                <tr key={row.id}>
                  <td>{idx + 1}</td>
                  <td>{row.name || row.ldap_username}</td>
                  <td>{row.email || "—"}</td>
                  <td>{row.whatsapp_number}</td>
                  <td>
                    <span
                      className={`badge ${
                        row.otp_attempt_count >= 3 ? "badge-danger" : "badge-info"
                      }`}
                    >
                      {row.otp_attempt_count}/3
                    </span>
                  </td>
                  <td>
                    <span
                      className={`badge ${
                        row.reset_attempt_count >= 3 ? "badge-danger" : "badge-info"
                      }`}
                    >
                      {row.reset_attempt_count}/3
                    </span>
                  </td>
                  <td>
                    {row.is_blocked ? (
                      <span className="badge badge-danger">BLOCKED</span>
                    ) : (
                      <span className="badge badge-warn">ACTIVE</span>
                    )}
                  </td>
                  <td>
                    <div className="toolbar-group">
                      <button
                        type="button"
                        className="btn-sm btn-unblock"
                        onClick={() =>
                          setConfirmState({ open: true, type: "unblock", row })
                        }
                      >
                        {row.is_blocked ? <Unlock size={13} /> : <RotateCcw size={13} />}
                        {row.is_blocked ? "UNBLOCK" : "RESET"}
                      </button>
                      <button
                        type="button"
                        className="btn-sm btn-danger"
                        onClick={() =>
                          setConfirmState({ open: true, type: "delete", row })
                        }
                      >
                        <Trash2 size={13} />
                        DELETE
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <ConfirmDialog
        open={confirmState.open}
        title={
          confirmState.type === "unblock"
            ? "Confirm Unblock & Counter Reset"
            : "Confirm Delete User Record"
        }
        message={
          confirmState.row
            ? confirmState.type === "unblock"
              ? `Reset OTP & Reset counters to 0/3 and unblock ${
                  confirmState.row.name || confirmState.row.ldap_username
                } (${confirmState.row.whatsapp_number})? Any previous OTP will be invalidated.`
              : `Delete records for ${
                  confirmState.row.name || confirmState.row.ldap_username
                } (${confirmState.row.whatsapp_number})? This action will be saved in Audit Logs.`
            : ""
        }
        confirmLabel={confirmState.type === "unblock" ? "Confirm Unblock" : "Delete"}
        confirmVariant={confirmState.type === "delete" ? "danger" : "primary"}
        loading={actionLoading}
        onConfirm={handleConfirmAction}
        onCancel={() => setConfirmState({ open: false, type: "", row: null })}
      />
    </div>
  );
}
