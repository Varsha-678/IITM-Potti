import React, { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  checkBackendHealth,
  extractErrorMessage,
  loginWithLdap,
  setUserSession,
} from "../services/api";

export default function UserLoginPage() {
  const navigate = useNavigate();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [message, setMessage] = useState("");
  const [loading, setLoading] = useState(false);

  const handleLogin = async (e) => {
    e.preventDefault();
    setMessage("");
    setLoading(true);

    try {
      await checkBackendHealth();
      const data = await loginWithLdap(username.trim(), password);
      setUserSession(data.access_token, data.user);
      navigate("/register", { replace: true });
    } catch (error) {
      setMessage(
        extractErrorMessage(error, "Login failed. Please verify your LDAP credentials.")
      );
    } finally {
      setLoading(false);
    }
  };

  return (
    <main className="login-page">
      <section className="login-card">
        <div className="logo-section">
          <div className="logo-circle">
            <img
              src="/iitm-logo.png"
              alt="IIT Madras Logo"
              className="iitm-logo"
            />
          </div>

          <p className="institute-title">
            INDIAN INSTITUTE OF TECHNOLOGY MADRAS
          </p>
          <h1 className="portal-title">WHATSAPP REGISTRATION PORTAL</h1>
          <p className="portal-subtitle">
            Authenticate using your institute LDAP credentials to link your
            WhatsApp number for official communications.
          </p>
        </div>

        <div className="card-divider" />

        <div className="login-heading">
          <h2>User Login</h2>
        </div>

        <form onSubmit={handleLogin}>
          <div className="form-group">
            <label htmlFor="username">LDAP Username</label>
            <input
              id="username"
              type="text"
              placeholder="e.g., cs21b001 or emp1234"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              autoComplete="username"
              required
            />
          </div>

          <div className="form-group">
            <label htmlFor="password">Password</label>
            <div className="password-wrapper">
              <input
                id="password"
                type={showPassword ? "text" : "password"}
                placeholder="Enter your password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                autoComplete="current-password"
                required
              />
              <button
                type="button"
                className="toggle-password"
                onClick={() => setShowPassword(!showPassword)}
                aria-label={showPassword ? "Hide password" : "Show password"}
              >
                {showPassword ? (
                  <svg
                    width="20"
                    height="20"
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="#1c1917"
                    strokeWidth="2"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                  >
                    <path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94" />
                    <path d="M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19" />
                    <line x1="1" y1="1" x2="23" y2="23" />
                  </svg>
                ) : (
                  <svg
                    width="20"
                    height="20"
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="#1c1917"
                    strokeWidth="2.2"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                  >
                    <path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z" />
                    <circle cx="12" cy="12" r="3" fill="#1c1917" />
                  </svg>
                )}
              </button>
            </div>
          </div>

          <button type="submit" className="login-button" disabled={loading}>
            {loading ? "Signing In..." : "Sign In"}
            {!loading && <span className="arrow"> →</span>}
          </button>

          {message && (
            <div role="alert" className="alert-banner error">
              {message}
            </div>
          )}
        </form>

        <div className="support-text">
          <p>Use your LDAP credentials.</p>
          <p>For support, contact Computer Centre.</p>
        </div>

        <div className="portal-links">
          <Link to="/admin/login">Computer Centre Admin Login</Link>
        </div>
      </section>

      <footer className="page-footer">
        © Eservices, Computer Centre P.G.Senapathy Centre For Computing Resources
      </footer>
    </main>
  );
}
