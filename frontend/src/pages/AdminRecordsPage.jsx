import React, { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  Download,
  Eye,
  FileSpreadsheet,
  RefreshCw,
  Search,
  Trash2,
} from "lucide-react";
import ConfirmDialog from "../components/ConfirmDialog";
import {
  clearAdminSession,
  deleteRegistrationRecord,
  downloadExportFile,
  extractErrorMessage,
  fetchRegistrations,
} from "../services/api";

export default function AdminRecordsPage() {
  const navigate = useNavigate();
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("ALL");
  const [sortBy, setSortBy] = useState("created_at");
  const [sortDir, setSortDir] = useState("desc");
  const [page, setPage] = useState(1);
  const pageSize = 10;

  const [records, setRecords] = useState([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const [selectedRecord, setSelectedRecord] = useState(null);
  const [deleteTarget, setDeleteTarget] = useState(null);
  const [actionLoading, setActionLoading] = useState(false);

  const loadRecords = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const data = await fetchRegistrations({
        search: search.trim() || undefined,
        status: statusFilter,
        sort_by: sortBy,
        sort_dir: sortDir,
        page,
        page_size: pageSize,
      });
      setRecords(data.items || []);
      setTotal(data.total || 0);
    } catch (err) {
      if (err?.response?.status === 401) {
        clearAdminSession();
        navigate("/admin/login", { replace: true });
        return;
      }
      setError(extractErrorMessage(err, "Failed to load registration records."));
    } finally {
      setLoading(false);
    }
  }, [navigate, search, statusFilter, sortBy, sortDir, page]);

  useEffect(() => {
    loadRecords();
  }, [loadRecords]);

  const handleSort = (column) => {
    if (sortBy === column) {
      setSortDir((prev) => (prev === "asc" ? "desc" : "asc"));
    } else {
      setSortBy(column);
      setSortDir("asc");
    }
    setPage(1);
  };

  const handleExport = async (type) => {
    setError("");
    try {
      await downloadExportFile(type, {
        search: search.trim() || undefined,
        status: statusFilter,
      });
    } catch (err) {
      setError(extractErrorMessage(err, `Failed to export ${type.toUpperCase()}.`));
    }
  };

  const confirmDelete = async () => {
    if (!deleteTarget) return;
    setActionLoading(true);
    try {
      await deleteRegistrationRecord(deleteTarget.id);
      setNotice(`Deleted registration for ${deleteTarget.name}.`);
      setDeleteTarget(null);
      await loadRecords();
    } catch (err) {
      setError(extractErrorMessage(err, "Failed to delete registration."));
    } finally {
      setActionLoading(false);
    }
  };

  const totalPages = Math.max(1, Math.ceil(total / pageSize));

  return (
    <div className="admin-card">
      <div className="toolbar-row">
        <div>
          <h2 style={{ fontSize: "18px", fontWeight: 700 }}>User Registration Records</h2>
          <p style={{ fontSize: "13px", color: "#64748b", marginTop: "2px" }}>
            Search, filter, inspect, and export verified IIT Madras WhatsApp registrations.
          </p>
        </div>

        <div className="toolbar-group">
          <button type="button" className="btn-outline" onClick={loadRecords}>
            <RefreshCw size={15} />
            Refresh
          </button>
          <button
            type="button"
            className="btn-outline"
            onClick={() => handleExport("excel")}
          >
            <FileSpreadsheet size={15} />
            Export Excel
          </button>
          <button
            type="button"
            className="btn-primary"
            onClick={() => handleExport("pdf")}
          >
            <Download size={15} />
            Export PDF
          </button>
        </div>
      </div>

      <div className="toolbar-row">
        <div className="toolbar-group">
          <div className="search-box">
            <Search size={15} color="#64748b" />
            <input
              type="text"
              placeholder="Search by name, email, or WhatsApp..."
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setPage(1);
              }}
            />
          </div>

          <select
            className="admin-select"
            value={statusFilter}
            onChange={(e) => {
              setStatusFilter(e.target.value);
              setPage(1);
            }}
          >
            <option value="ALL">All Statuses</option>
            <option value="VERIFIED">VERIFIED</option>
            <option value="PENDING">PENDING</option>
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
        <div className="empty-state">Loading records from PostgreSQL...</div>
      ) : records.length === 0 ? (
        <div className="empty-state">No registration records match your current filter.</div>
      ) : (
        <div className="table-wrap">
          <table className="admin-table">
            <thead>
              <tr>
                <th>S.No</th>
                <th style={{ cursor: "pointer" }} onClick={() => handleSort("name")}>
                  Name
                </th>
                <th style={{ cursor: "pointer" }} onClick={() => handleSort("email")}>
                  Email
                </th>
                <th
                  style={{ cursor: "pointer" }}
                  onClick={() => handleSort("whatsapp_number")}
                >
                  WhatsApp Number
                </th>
                <th style={{ cursor: "pointer" }} onClick={() => handleSort("designation")}>
                  Designation
                </th>
                <th>Status</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {records.map((row, idx) => (
                <tr key={row.id}>
                  <td>{(page - 1) * pageSize + idx + 1}</td>
                  <td>{row.name}</td>
                  <td>{row.email}</td>
                  <td>{row.whatsapp_number}</td>
                  <td>{row.designation}</td>
                  <td>
                    <span className="badge badge-success">{row.registration_status}</span>
                  </td>
                  <td>
                    <div className="toolbar-group">
                      <button
                        type="button"
                        className="btn-sm btn-info"
                        onClick={() => setSelectedRecord(row)}
                      >
                        <Eye size={13} />
                        View
                      </button>
                      <button
                        type="button"
                        className="btn-sm btn-danger"
                        onClick={() => setDeleteTarget(row)}
                      >
                        <Trash2 size={13} />
                        Delete
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <div className="pagination-row">
        <span>
          Showing {records.length} of {total} record(s)
        </span>
        <div className="toolbar-group">
          <button
            type="button"
            className="btn-outline"
            disabled={page <= 1}
            onClick={() => setPage((p) => Math.max(1, p - 1))}
          >
            Previous
          </button>
          <span>
            Page {page} of {totalPages}
          </span>
          <button
            type="button"
            className="btn-outline"
            disabled={page >= totalPages}
            onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
          >
            Next
          </button>
        </div>
      </div>

      {selectedRecord && (
        <div className="modal-backdrop" role="dialog" aria-modal="true">
          <div className="modal-card">
            <h3>Registration Details</h3>
            <p>
              <strong>LDAP Username:</strong> {selectedRecord.ldap_username}
              <br />
              <strong>Name:</strong> {selectedRecord.name}
              <br />
              <strong>Email:</strong> {selectedRecord.email}
              <br />
              <strong>Designation:</strong> {selectedRecord.designation}
              <br />
              <strong>WhatsApp Number:</strong> {selectedRecord.whatsapp_number}
              <br />
              <strong>Status:</strong> {selectedRecord.registration_status}
              <br />
              <strong>Registered At:</strong>{" "}
              {new Date(selectedRecord.created_at).toLocaleString()}
            </p>
            <div className="modal-actions">
              <button
                type="button"
                className="btn-primary"
                onClick={() => setSelectedRecord(null)}
              >
                Close
              </button>
            </div>
          </div>
        </div>
      )}

      <ConfirmDialog
        open={Boolean(deleteTarget)}
        title="Delete Registration Record"
        message={
          deleteTarget
            ? `Are you sure you want to delete the registration for ${deleteTarget.name} (${deleteTarget.whatsapp_number})? This action will be recorded in Audit Logs.`
            : ""
        }
        confirmLabel="Delete"
        confirmVariant="danger"
        loading={actionLoading}
        onConfirm={confirmDelete}
        onCancel={() => setDeleteTarget(null)}
      />
    </div>
  );
}
