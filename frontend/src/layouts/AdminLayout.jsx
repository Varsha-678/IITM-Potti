import React, { useEffect, useState } from "react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import {
  History,
  LayoutDashboard,
  LogOut,
  Moon,
  ShieldAlert,
  Sun,
  UserCheck,
  Users,
} from "lucide-react";
import {
  adminLogout,
  clearAdminSession,
  getAdminToken,
  getSavedAdminProfile,
} from "../services/api";

export default function AdminLayout() {
  const navigate = useNavigate();
  const [darkMode, setDarkMode] = useState(false);
  const adminProfile = getSavedAdminProfile();

  useEffect(() => {
    if (!getAdminToken()) {
      navigate("/admin/login", { replace: true });
    }
  }, [navigate]);

  const handleLogout = async () => {
    try {
      await adminLogout();
    } catch {
      // Clear local admin token regardless
    } finally {
      clearAdminSession();
      navigate("/admin/login", { replace: true });
    }
  };

  return (
    <div className={`admin-shell ${darkMode ? "dark" : ""}`}>
      <aside className="admin-sidebar">
        <div className="sidebar-brand">
          <img src="/iitm-logo.png" alt="IIT Madras" className="sidebar-logo" />
          <div>
            <div className="sidebar-brand-title">IIT Madras</div>
            <div className="sidebar-brand-sub">Computer Centre Admin</div>
          </div>
        </div>

        <nav className="sidebar-nav">
          <NavLink
            to="/admin"
            end
            className={({ isActive }) => `sidebar-link ${isActive ? "active" : ""}`}
          >
            <LayoutDashboard size={18} />
            Dashboard Overview
          </NavLink>
          <NavLink
            to="/admin/records"
            className={({ isActive }) => `sidebar-link ${isActive ? "active" : ""}`}
          >
            <Users size={18} />
            User Records
          </NavLink>
          <NavLink
            to="/admin/approvals"
            className={({ isActive }) => `sidebar-link ${isActive ? "active" : ""}`}
          >
            <ShieldAlert size={18} />
            Approval Section
          </NavLink>
          <NavLink
            to="/admin/audit-logs"
            className={({ isActive }) => `sidebar-link ${isActive ? "active" : ""}`}
          >
            <History size={18} />
            Audit Logs
          </NavLink>
        </nav>

        <div className="sidebar-footer">
          <button type="button" className="sidebar-logout-btn" onClick={handleLogout}>
            <LogOut size={16} />
            Logout
          </button>
        </div>
      </aside>

      <div className="admin-main">
        <header className="admin-topbar">
          <div>
            <div className="topbar-title">Welcome Back, Admin!</div>
            <div className="topbar-sub">
              IIT Madras WhatsApp Mobile Number Collection Management
            </div>
          </div>

          <div className="topbar-actions">
            <button
              type="button"
              className="icon-btn"
              onClick={() => setDarkMode((prev) => !prev)}
              title="Toggle light/dark theme"
            >
              {darkMode ? <Sun size={16} /> : <Moon size={16} />}
              {darkMode ? "Light" : "Dark"}
            </button>
            <div className="admin-profile-pill">
              <UserCheck size={16} />
              <span>{adminProfile?.username || "Admin"}</span>
            </div>
          </div>
        </header>

        <main className="admin-content">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
