import axios from "axios";

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || "";

const USER_TOKEN_KEY = "iitm_user_access_token";
const USER_PROFILE_KEY = "iitm_user_profile";
const ADMIN_TOKEN_KEY = "iitm_admin_access_token";
const ADMIN_PROFILE_KEY = "iitm_admin_profile";

export const api = axios.create({
  baseURL: API_BASE_URL,
  headers: { "Content-Type": "application/json" },
  timeout: 15000,
});

// Session helpers (only authentication token & LDAP identity; NEVER OTP/attempt counters)
export function getUserToken() {
  return sessionStorage.getItem(USER_TOKEN_KEY);
}

export function setUserSession(token, user) {
  sessionStorage.setItem(USER_TOKEN_KEY, token);
  sessionStorage.setItem(USER_PROFILE_KEY, JSON.stringify(user));
}

export function getSavedUserProfile() {
  const raw = sessionStorage.getItem(USER_PROFILE_KEY);
  if (!raw) return null;
  try {
    return JSON.parse(raw);
  } catch {
    return null;
  }
}

export function clearUserSession() {
  sessionStorage.removeItem(USER_TOKEN_KEY);
  sessionStorage.removeItem(USER_PROFILE_KEY);
}

export function getAdminToken() {
  return sessionStorage.getItem(ADMIN_TOKEN_KEY);
}

export function setAdminSession(token, admin) {
  sessionStorage.setItem(ADMIN_TOKEN_KEY, token);
  sessionStorage.setItem(ADMIN_PROFILE_KEY, JSON.stringify(admin));
}

export function getSavedAdminProfile() {
  const raw = sessionStorage.getItem(ADMIN_PROFILE_KEY);
  if (!raw) return null;
  try {
    return JSON.parse(raw);
  } catch {
    return null;
  }
}

export function clearAdminSession() {
  sessionStorage.removeItem(ADMIN_TOKEN_KEY);
  sessionStorage.removeItem(ADMIN_PROFILE_KEY);
}

function userAuthHeaders() {
  const token = getUserToken();
  return token ? { Authorization: `Bearer ${token}` } : {};
}

function adminAuthHeaders() {
  const token = getAdminToken();
  return token ? { Authorization: `Bearer ${token}` } : {};
}

export function extractErrorMessage(err, fallback = "Request failed. Please try again.") {
  const detail = err?.response?.data?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail) && detail.length > 0) {
    return detail.map((d) => d.msg || JSON.stringify(d)).join("; ");
  }
  return err?.message || fallback;
}

// --- User Portal APIs ---
export async function checkBackendHealth() {
  const res = await api.get("/api/health");
  return res.data;
}

export async function loginWithLdap(username, password) {
  const res = await api.post("/api/login", { username, password });
  return res.data;
}

export async function logoutUser() {
  const res = await api.post(
    "/api/user/logout",
    {},
    { headers: userAuthHeaders() }
  );
  return res.data;
}

export async function fetchAttemptStatus(whatsappNumber = "") {
  const params = whatsappNumber ? { whatsapp_number: whatsappNumber } : {};
  const res = await api.get("/api/user/attempt-status", {
    params,
    headers: userAuthHeaders(),
  });
  return res.data;
}

export async function sendWhatsappOtp(payload) {
  const res = await api.post("/api/user/send-otp", payload, {
    headers: userAuthHeaders(),
  });
  return res.data;
}

export async function verifyWhatsappOtp(whatsappNumber, otp) {
  const res = await api.post(
    "/api/user/verify-otp",
    { whatsapp_number: whatsappNumber, otp },
    { headers: userAuthHeaders() }
  );
  return res.data;
}

export async function resetWhatsappOtp(payload) {
  const res = await api.post("/api/user/reset-otp", payload, {
    headers: userAuthHeaders(),
  });
  return res.data;
}

export async function submitRegistration(payload) {
  const res = await api.post("/api/user/register", payload, {
    headers: userAuthHeaders(),
  });
  return res.data;
}

// --- Admin Portal APIs ---
export async function adminLogin(username, password) {
  const res = await api.post("/api/admin/login", { username, password });
  return res.data;
}

export async function adminLogout() {
  const res = await api.post(
    "/api/admin/logout",
    {},
    { headers: adminAuthHeaders() }
  );
  return res.data;
}

export async function fetchDashboardStats() {
  const res = await api.get("/api/admin/dashboard-stats", {
    headers: adminAuthHeaders(),
  });
  return res.data;
}

export async function fetchRegistrations(params = {}) {
  const res = await api.get("/api/admin/registrations", {
    params,
    headers: adminAuthHeaders(),
  });
  return res.data;
}

export async function fetchAttemptRecords(params = {}) {
  const res = await api.get("/api/admin/blocked-users", {
    params,
    headers: adminAuthHeaders(),
  });
  return res.data;
}

export async function unblockUserAttempt(attemptId) {
  const res = await api.post(
    `/api/admin/unblock/${attemptId}`,
    {},
    { headers: adminAuthHeaders() }
  );
  return res.data;
}

export async function deleteUserAttempt(attemptId) {
  const res = await api.delete(`/api/admin/users/${attemptId}`, {
    headers: adminAuthHeaders(),
  });
  return res.data;
}

export async function deleteRegistrationRecord(registrationId) {
  const res = await api.delete(`/api/admin/registrations/${registrationId}`, {
    headers: adminAuthHeaders(),
  });
  return res.data;
}

export async function fetchAuditLogs(params = {}) {
  const res = await api.get("/api/admin/audit-logs", {
    params,
    headers: adminAuthHeaders(),
  });
  return res.data;
}

export async function downloadExportFile(type, params = {}) {
  const endpoint =
    type === "excel" ? "/api/admin/export/excel" : "/api/admin/export/pdf";
  const res = await api.get(endpoint, {
    params,
    headers: adminAuthHeaders(),
    responseType: "blob",
  });
  const filename =
    type === "excel"
      ? "iitm_whatsapp_registrations.xlsx"
      : "iitm_whatsapp_registrations.pdf";
  const url = window.URL.createObjectURL(new Blob([res.data]));
  const link = document.createElement("a");
  link.href = url;
  link.setAttribute("download", filename);
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.URL.revokeObjectURL(url);
}
