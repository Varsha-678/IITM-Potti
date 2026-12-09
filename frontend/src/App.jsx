import React from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import "./App.css";
import "./styles/admin.css";
import AdminLayout from "./layouts/AdminLayout";
import AdminApprovalPage from "./pages/AdminApprovalPage";
import AdminAuditLogsPage from "./pages/AdminAuditLogsPage";
import AdminDashboardPage from "./pages/AdminDashboardPage";
import AdminLoginPage from "./pages/AdminLoginPage";
import AdminRecordsPage from "./pages/AdminRecordsPage";
import UserLoginPage from "./pages/UserLoginPage";
import UserRegistrationPage from "./pages/UserRegistrationPage";

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        {/* User Portal */}
        <Route path="/" element={<UserLoginPage />} />
        <Route path="/register" element={<UserRegistrationPage />} />

        {/* Admin Portal */}
        <Route path="/admin/login" element={<AdminLoginPage />} />
        <Route path="/admin" element={<AdminLayout />}>
          <Route index element={<AdminDashboardPage />} />
          <Route path="records" element={<AdminRecordsPage />} />
          <Route path="approvals" element={<AdminApprovalPage />} />
          <Route path="audit-logs" element={<AdminAuditLogsPage />} />
        </Route>

        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  );
}
