import React, { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Eye, EyeOff, Lock } from "lucide-react";
import { adminLogin, extractErrorMessage, setAdminSession } from "../services/api";

export default function AdminLoginPage() {
  const navigate = useNavigate();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      const data = await adminLogin(username.trim(), password);
      setAdminSession(data.access_token, data.admin);
      navigate("/admin", { replace: true });
    } catch (err) {
      setError(
        extractErrorMessage(err, "Invalid username or password. Please try again.")
      );
    } finally {
      setLoading(false);
    }
  };

  return (
    <main className="admin-login-page">
      <section className="admin-login-card">
        <div className="admin-login-header">
          <img src="/iitm-logo.png" alt="IIT Madras Emblem" />
          <h1>Computer Centre Admin Portal</h1>
          <p>IIT Madras WhatsApp Registration Management</p>
        </div>

        <form onSubmit={handleSubmit}>
          <div className="admin-field">
            <label htmlFor="admin-user">Admin Username</label>
            <input
              id="admin-user"
              type="text"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              placeholder="Enter admin username"
              autoComplete="username"
              required
            />
          </div>

          <div className="admin-field">
            <label htmlFor="admin-pass">Password</label>
            <div style={{ display: "flex", gap: "8px", alignItems: "center" }}>
              <input
                id="admin-pass"
                type={showPassword ? "text" : "password"}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Enter admin password"
                autoComplete="current-password"
                required
              />
              <button
                type="button"
                className="btn-outline"
                onClick={() => setShowPassword(!showPassword)}
                aria-label={showPassword ? "Hide password" : "Show password"}
                style={{ height: "42px" }}
              >
                {showPassword ? <EyeOff size={16} /> : <Eye size={16} />}
              </button>
            </div>
          </div>

          {error && (
            <div
              role="alert"
              style={{
                backgroundColor: "#fee2e2",
                color: "#991b1b",
                border: "1px solid #fca5a5",
                borderRadius: "8px",
                padding: "10px 12px",
                fontSize: "13px",
                marginBottom: "14px",
              }}
            >
              {error}
            </div>
          )}

          <button
            type="submit"
            className="btn-primary"
            style={{ width: "100%", justifyContent: "center", height: "42px" }}
            disabled={loading}
          >
            <Lock size={15} />
            {loading ? "Authenticating..." : "Sign In to Admin Dashboard"}
          </button>
        </form>

        <div style={{ textAlign: "center", marginTop: "16px", fontSize: "13px" }}>
          <Link to="/" style={{ color: "#1e4b8f", textDecoration: "none" }}>
            ← Back to User LDAP Login
          </Link>
        </div>
      </section>
    </main>
  );
}
