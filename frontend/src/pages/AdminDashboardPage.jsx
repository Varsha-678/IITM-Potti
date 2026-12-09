import React, { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  CheckCircle2,
  Clock,
  Download,
  FileSpreadsheet,
  RefreshCw,
  ShieldAlert,
  Users,
} from "lucide-react";
import {
  clearAdminSession,
  downloadExportFile,
  extractErrorMessage,
  fetchDashboardStats,
  fetchRegistrations,
} from "../services/api";

export default function AdminDashboardPage() {
  const navigate = useNavigate();
  const [stats, setStats] = useState({
    total_registered_users: 0,
    total_verified_users: 0,
    blocked_users: 0,
    pending_registrations: 0,
  });
  const [recent, setRecent] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadDashboard = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [kpiData, recData] = await Promise.all([
        fetchDashboardStats(),
        fetchRegistrations({ page: 1, page_size: 5 }),
      ]);
      setStats(kpiData);
      setRecent(recData.items || []);
    } catch (err) {
      if (err?.response?.status === 401) {
        clearAdminSession();
        navigate("/admin/login", { replace: true });
        return;
      }
      setError(extractErrorMessage(err, "Failed to load dashboard data."));
    } finally {
      setLoading(false);
    }
  }, [navigate]);

  useEffect(() => {
    loadDashboard();
  }, [loadDashboard]);

  const handleExport = async (type) => {
    try {
      await downloadExportFile(type);
    } catch (err) {
      setError(extractErrorMessage(err, `Failed to export ${type.toUpperCase()}.`));
    }
  };

  return (
    <div>
      <div className="toolbar-row">
        <h2 style={{ fontSize: "18px", fontWeight: 700 }}>Dashboard Overview</h2>
        <div className="toolbar-group">
          <button type="button" className="btn-outline" onClick={loadDashboard}>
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

      {error && (
        <div className="admin-card" style={{ borderColor: "#fca5a5", color: "#b91c1c", marginBottom: "16px" }}>
          {error}
        </div>
      )}

      <div className="kpi-grid">
        <div className="admin-card">
          <div className="kpi-header">
            <span className="kpi-label">Total Registered Users</span>
            <span className="kpi-icon-box">
              <Users size={18} />
            </span>
          </div>
          <div className="kpi-value">{loading ? "—" : stats.total_registered_users}</div>
        </div>

        <div className="admin-card">
          <div className="kpi-header">
            <span className="kpi-label">Total Verified Users</span>
            <span className="kpi-icon-box success">
              <CheckCircle2 size={18} />
            </span>
          </div>
          <div className="kpi-value">{loading ? "—" : stats.total_verified_users}</div>
        </div>

        <div className="admin-card">
          <div className="kpi-header">
            <span className="kpi-label">Blocked Users</span>
            <span className="kpi-icon-box danger">
              <ShieldAlert size={18} />
            </span>
          </div>
          <div className="kpi-value">{loading ? "—" : stats.blocked_users}</div>
        </div>

        <div className="admin-card">
          <div className="kpi-header">
            <span className="kpi-label">Pending Registrations</span>
            <span className="kpi-icon-box warn">
              <Clock size={18} />
            </span>
          </div>
          <div className="kpi-value">{loading ? "—" : stats.pending_registrations}</div>
        </div>
      </div>

      <div className="admin-card">
        <div className="toolbar-row">
          <h3 style={{ fontSize: "15.5px", fontWeight: 700 }}>Recent Registrations</h3>
          <button
            type="button"
            className="btn-outline"
            onClick={() => navigate("/admin/records")}
          >
            View All Records →
          </button>
        </div>

        {recent.length === 0 ? (
          <div className="empty-state">No registrations recorded in PostgreSQL yet.</div>
        ) : (
          <div className="table-wrap">
            <table className="admin-table">
              <thead>
                <tr>
                  <th>S.No</th>
                  <th>Name</th>
                  <th>Email</th>
                  <th>WhatsApp Number</th>
                  <th>Designation</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {recent.map((row, idx) => (
                  <tr key={row.id}>
                    <td>{idx + 1}</td>
                    <td>{row.name}</td>
                    <td>{row.email}</td>
                    <td>{row.whatsapp_number}</td>
                    <td>{row.designation}</td>
                    <td>
                      <span className="badge badge-success">{row.registration_status}</span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
