import React, { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  clearUserSession,
  extractErrorMessage,
  fetchAttemptStatus,
  getSavedUserProfile,
  getUserToken,
  logoutUser,
  resetWhatsappOtp,
  sendWhatsappOtp,
  submitRegistration,
  verifyWhatsappOtp,
} from "../services/api";

const INDIAN_MOBILE_REGEX = /^[6-9]\d{9}$/;

function formatCountdown(seconds) {
  const safe = Math.max(0, Number(seconds) || 0);
  const mins = Math.floor(safe / 60);
  const secs = safe % 60;
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}

export default function UserRegistrationPage() {
  const navigate = useNavigate();
  const userProfile = getSavedUserProfile();

  const [name, setName] = useState(userProfile?.name || "");
  const [email, setEmail] = useState(userProfile?.email || "");
  const [designation, setDesignation] = useState(userProfile?.designation || "");
  const [whatsappNumber, setWhatsappNumber] = useState("");
  const [whatsappError, setWhatsappError] = useState("");

  const [otpInput, setOtpInput] = useState("");
  const [otpError, setOtpError] = useState("");
  const [otpSent, setOtpSent] = useState(false);

  const [attemptState, setAttemptState] = useState({
    otp_attempt_count: 0,
    otp_max_attempts: 3,
    reset_attempt_count: 0,
    reset_max_attempts: 3,
    is_blocked: false,
    otp_active: false,
    otp_verified: false,
    expires_in_seconds: 0,
    already_registered: false,
    registration_status: null,
  });

  const [secondsLeft, setSecondsLeft] = useState(0);
  const [loadingStatus, setLoadingStatus] = useState(true);
  const [actionLoading, setActionLoading] = useState(false);
  const [banner, setBanner] = useState({ type: "", text: "" });

  const applyBackendStatus = useCallback((data) => {
    setAttemptState((prev) => ({ ...prev, ...data }));
    if (data.name && !name) setName(data.name);
    if (data.email && !email) setEmail(data.email);
    if (data.designation && !designation) setDesignation(data.designation);
    if (data.whatsapp_number) setWhatsappNumber(data.whatsapp_number);
    if (typeof data.expires_in_seconds === "number") {
      setSecondsLeft(data.expires_in_seconds);
    }
    if (data.otp_active || data.otp_verified || data.reset_attempt_count > 0 || data.otp_attempt_count > 0) {
      setOtpSent(true);
    }
  }, [name, email, designation]);

  const loadBackendStatus = useCallback(async () => {
    setLoadingStatus(true);
    try {
      const data = await fetchAttemptStatus();
      applyBackendStatus(data);
      if (data.is_blocked && data.message) {
        setBanner({ type: "error", text: data.message });
      }
    } catch (err) {
      if (err?.response?.status === 401) {
        clearUserSession();
        navigate("/", { replace: true });
        return;
      }
      setBanner({
        type: "error",
        text: extractErrorMessage(err, "Unable to fetch attempt status from backend."),
      });
    } finally {
      setLoadingStatus(false);
    }
  }, [applyBackendStatus, navigate]);

  useEffect(() => {
    if (!getUserToken()) {
      navigate("/", { replace: true });
      return;
    }
    loadBackendStatus();
  }, [navigate, loadBackendStatus]);

  useEffect(() => {
    if (secondsLeft <= 0) return;
    const timer = setInterval(() => {
      setSecondsLeft((prev) => (prev > 0 ? prev - 1 : 0));
    }, 1000);
    return () => clearInterval(timer);
  }, [secondsLeft]);

  const handleWhatsappChange = (e) => {
    const raw = e.target.value;
    if (/[^0-9]/.test(raw)) {
      setWhatsappError("Only numbers are allowed");
      return;
    }
    setWhatsappError("");
    setWhatsappNumber(raw.slice(0, 10));
  };

  const handleOtpChange = (e) => {
    const raw = e.target.value;
    if (/[^0-9]/.test(raw)) {
      setOtpError("Only numbers are allowed");
      return;
    }
    setOtpError("");
    setOtpInput(raw.slice(0, 6));
  };

  const validateFormFields = () => {
    if (!name.trim() || !email.trim() || !designation.trim()) {
      setBanner({ type: "error", text: "Please fill in Name, Email, and Designation." });
      return false;
    }
    if (!/^\S+@\S+\.\S+$/.test(email.trim())) {
      setBanner({ type: "error", text: "Please enter a valid email address." });
      return false;
    }
    if (!whatsappNumber) {
      setWhatsappError("WhatsApp mobile number is required.");
      return false;
    }
    if (!/^\d+$/.test(whatsappNumber)) {
      setWhatsappError("Only numbers are allowed");
      return false;
    }
    if (!INDIAN_MOBILE_REGEX.test(whatsappNumber)) {
      setWhatsappError("Enter a valid 10-digit Indian mobile number starting with 6-9.");
      return false;
    }
    return true;
  };

  const handleSendOtp = async () => {
    setBanner({ type: "", text: "" });
    if (!validateFormFields()) return;
    setActionLoading(true);
    try {
      const data = await sendWhatsappOtp({
        name: name.trim(),
        email: email.trim(),
        designation: designation.trim(),
        whatsapp_number: whatsappNumber,
      });
      applyBackendStatus(data);
      setOtpSent(true);
      setBanner({
        type: "info",
        text: data.message || "OTP sent to your WhatsApp number. Valid for 3 minutes.",
      });
    } catch (err) {
      setBanner({ type: "error", text: extractErrorMessage(err) });
      await loadBackendStatus();
    } finally {
      setActionLoading(false);
    }
  };

  const handleVerifyOtp = async () => {
    setBanner({ type: "", text: "" });
    if (!/^\d{6}$/.test(otpInput)) {
      setOtpError("Please enter the 6-digit numeric OTP.");
      return;
    }
    setActionLoading(true);
    try {
      const data = await verifyWhatsappOtp(whatsappNumber, otpInput);
      applyBackendStatus(data);
      setBanner({
        type: "success",
        text: data.message || "OTP verified! Click Submit Registration to finish.",
      });
    } catch (err) {
      setBanner({ type: "error", text: extractErrorMessage(err) });
      await loadBackendStatus();
    } finally {
      setActionLoading(false);
    }
  };

  const handleResetOtp = async () => {
    setBanner({ type: "", text: "" });
    if (!validateFormFields()) return;
    setActionLoading(true);
    try {
      const data = await resetWhatsappOtp({
        whatsapp_number: whatsappNumber,
        name: name.trim(),
        email: email.trim(),
        designation: designation.trim(),
      });
      setOtpInput("");
      applyBackendStatus(data);
      setBanner({
        type: "info",
        text: data.message || "A new OTP has been sent. Previous OTP is now invalid.",
      });
    } catch (err) {
      setBanner({ type: "error", text: extractErrorMessage(err) });
      await loadBackendStatus();
    } finally {
      setActionLoading(false);
    }
  };

  const handleSubmitRegistration = async (e) => {
    e.preventDefault();
    setBanner({ type: "", text: "" });
    if (!validateFormFields()) return;
    setActionLoading(true);
    try {
      const res = await submitRegistration({
        name: name.trim(),
        email: email.trim(),
        designation: designation.trim(),
        whatsapp_number: whatsappNumber,
      });
      setAttemptState((prev) => ({
        ...prev,
        already_registered: true,
        registration_status: res.registration_status,
      }));
      setBanner({
        type: "success",
        text: res.message || "WhatsApp registration completed successfully!",
      });
    } catch (err) {
      setBanner({ type: "error", text: extractErrorMessage(err) });
    } finally {
      setActionLoading(false);
    }
  };

  const handleSignOut = async () => {
    try {
      await logoutUser();
    } catch {
      // Clear local session regardless of network/expiry state
    } finally {
      clearUserSession();
      navigate("/", { replace: true });
    }
  };

  const fieldsLocked =
    attemptState.is_blocked || attemptState.already_registered || attemptState.otp_verified;

  return (
    <main className="login-page">
      <section className="login-card registration-card">
        <div className="logo-section">
          <div className="logo-circle">
            <img src="/iitm-logo.png" alt="IIT Madras Logo" className="iitm-logo" />
          </div>
          <p className="institute-title">INDIAN INSTITUTE OF TECHNOLOGY MADRAS</p>
          <h1 className="portal-title">WHATSAPP MOBILE REGISTRATION</h1>
        </div>

        <div className="card-divider" />

        <div className="user-session-bar">
          <span>
            Signed in as <strong>{userProfile?.username || attemptState.ldap_username}</strong>
          </span>
          <button type="button" className="signout-link" onClick={handleSignOut}>
            Sign Out
          </button>
        </div>

        {loadingStatus ? (
          <p className="status-message">Loading your registration status...</p>
        ) : attemptState.already_registered ? (
          <div className="alert-banner success">
            <strong>Registration Completed</strong>
            <p style={{ marginTop: "6px" }}>
              Your WhatsApp number (<strong>{whatsappNumber}</strong>) is verified and
              registered with status <strong>{attemptState.registration_status || "VERIFIED"}</strong>.
            </p>
          </div>
        ) : (
          <form onSubmit={handleSubmitRegistration}>
            <div className="form-grid">
              <div className="form-group">
                <label htmlFor="reg-name">Full Name</label>
                <input
                  id="reg-name"
                  type="text"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="Enter your full name"
                  disabled={fieldsLocked}
                  required
                />
              </div>

              <div className="form-group">
                <label htmlFor="reg-email">Institutional / Official Email</label>
                <input
                  id="reg-email"
                  type="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="name@iitm.ac.in"
                  disabled={fieldsLocked}
                  required
                />
              </div>
            </div>

            <div className="form-group">
              <label htmlFor="reg-designation">Designation / Role</label>
              <input
                id="reg-designation"
                type="text"
                value={designation}
                onChange={(e) => setDesignation(e.target.value)}
                placeholder="e.g., Faculty, Staff, Research Scholar, Student"
                disabled={fieldsLocked}
                required
              />
            </div>

            <div className="form-group">
              <label htmlFor="reg-whatsapp">WhatsApp Mobile Number (10 digits)</label>
              <div className="inline-action-row">
                <input
                  id="reg-whatsapp"
                  type="text"
                  inputMode="numeric"
                  value={whatsappNumber}
                  onChange={handleWhatsappChange}
                  placeholder="10-digit Indian mobile number"
                  disabled={fieldsLocked || otpSent}
                  required
                />
                {!otpSent && !attemptState.is_blocked && (
                  <button
                    type="button"
                    className="secondary-button"
                    onClick={handleSendOtp}
                    disabled={actionLoading}
                  >
                    {actionLoading ? "Sending..." : "Send OTP"}
                  </button>
                )}
              </div>
              {whatsappError && <p className="field-error">{whatsappError}</p>}
            </div>

            {/* PostgreSQL-persisted Attempt & Timer Panel */}
            <div className="otp-panel">
              <div className="otp-meta-row">
                <div className="counter-group">
                  <span
                    className={`counter-pill ${
                      attemptState.otp_attempt_count >= 2 ? "warn" : ""
                    }`}
                  >
                    OTP Attempts: {attemptState.otp_attempt_count}/{attemptState.otp_max_attempts}
                  </span>
                  <span
                    className={`counter-pill ${
                      attemptState.reset_attempt_count >= 2 ? "warn" : ""
                    }`}
                  >
                    Reset Attempts: {attemptState.reset_attempt_count}/{attemptState.reset_max_attempts}
                  </span>
                </div>

                {otpSent && !attemptState.otp_verified && !attemptState.is_blocked && (
                  <span className="timer-pill">
                    {secondsLeft > 0
                      ? `Expires in ${formatCountdown(secondsLeft)}`
                      : "OTP Expired"}
                  </span>
                )}
              </div>

              {attemptState.is_blocked ? (
                <div role="alert" className="alert-banner error">
                  Please contact Computer Centre to solve this problem.
                </div>
              ) : (
                otpSent &&
                !attemptState.otp_verified && (
                  <div>
                    <div className="form-group" style={{ marginBottom: "10px" }}>
                      <label htmlFor="reg-otp">Enter 6-Digit WhatsApp OTP</label>
                      <input
                        id="reg-otp"
                        type="text"
                        inputMode="numeric"
                        value={otpInput}
                        onChange={handleOtpChange}
                        placeholder="Enter 6-digit numeric OTP"
                      />
                      {otpError && <p className="field-error">{otpError}</p>}
                    </div>

                    <div className="otp-button-row">
                      <button
                        type="button"
                        className="login-button"
                        onClick={handleVerifyOtp}
                        disabled={actionLoading || secondsLeft === 0}
                      >
                        {actionLoading ? "Verifying..." : "Verify OTP"}
                      </button>
                      <button
                        type="button"
                        className="secondary-button"
                        onClick={handleResetOtp}
                        disabled={actionLoading}
                      >
                        Reset / Resend OTP
                      </button>
                    </div>
                  </div>
                )
              )}
            </div>

            {attemptState.otp_verified && !attemptState.is_blocked && (
              <button
                type="submit"
                className="login-button submit-button"
                style={{ marginTop: "18px" }}
                disabled={actionLoading}
              >
                {actionLoading ? "Submitting..." : "Submit Registration"}
              </button>
            )}
          </form>
        )}

        {banner.text && (
          <div role="alert" className={`alert-banner ${banner.type || "info"}`}>
            {banner.text}
          </div>
        )}

        <div className="support-text">
          <p>For blocked accounts or WhatsApp delivery issues, contact Computer Centre.</p>
        </div>
      </section>

      <footer className="page-footer">
        © Eservices, Computer Centre P.G.Senapathy Centre For Computing Resources
      </footer>
    </main>
  );
}
