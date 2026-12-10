// Small client for the CARA FastAPI backend (backend/app). The browser only ever talks to this public API: no
// database key, Supabase secret or LLM endpoint is used or stored in frontend code.
//
// Base URL: VITE_CARA_API_URL (see frontend/.env.example), default http://127.0.0.1:8000.
// Every call has a timeout. A failed call throws ApiError with a plain-language message; screens then fall back to
// the labelled frontend simulation instead of showing stale or invented values.

export const API_BASE = (import.meta.env?.VITE_CARA_API_URL || 'http://127.0.0.1:8000').replace(/\/+$/, '');

// The first Llama 3 call after start-up loads the model (about 50 s measured on the dev laptop), so explanations get
// a long timeout. Everything else is fast.
const DEFAULT_TIMEOUT_MS = 15000;
export const EXPLAIN_TIMEOUT_MS = 120000;

export class ApiError extends Error {
  constructor(message, { status = null, offline = false } = {}) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.offline = offline;
  }
}

function detailText(detail) {
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail)) return detail.map((d) => d.msg ?? JSON.stringify(d)).join('; ');
  return detail ? JSON.stringify(detail) : '';
}

// Sign-in: AuthContext registers how to get the current access token (refreshing it when it is about to expire) and
// what to do when the API says the session is no longer valid. Requests made before sign-in go out without a token.
const auth = { getToken: async () => null, onUnauthorized: () => {} };
export function configureAuth({ getToken, onUnauthorized }) {
  auth.getToken = getToken;
  auth.onUnauthorized = onUnauthorized;
}

export async function request(path, { method = 'GET', body, timeoutMs = DEFAULT_TIMEOUT_MS, signal, anonymous = false } = {}) {
  const token = anonymous ? null : await auth.getToken().catch(() => null);
  const headers = {};
  if (body) headers['Content-Type'] = 'application/json';
  if (token) headers.Authorization = `Bearer ${token}`;
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(new DOMException('timeout', 'TimeoutError')), timeoutMs);
  const onOuterAbort = () => ctrl.abort(signal.reason);
  signal?.addEventListener('abort', onOuterAbort, { once: true });
  let res;
  try {
    res = await fetch(`${API_BASE}${path}`, {
      method,
      headers,
      body: body ? JSON.stringify(body) : undefined,
      signal: ctrl.signal,
    });
  } catch (e) {
    if (signal?.aborted) throw e; // the caller cancelled: not an error to show
    const timedOut = ctrl.signal.reason?.name === 'TimeoutError';
    throw new ApiError(
      timedOut
        ? `The CARA API did not answer within ${Math.round(timeoutMs / 1000)} s.`
        : `Cannot reach the CARA API at ${API_BASE}. Is the backend running?`,
      { offline: !timedOut },
    );
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener('abort', onOuterAbort);
  }
  let data = null;
  try {
    data = await res.json();
  } catch {
    /* non-JSON body */
  }
  if (!res.ok) {
    if (res.status === 401 && token) auth.onUnauthorized();
    throw new ApiError(`API error ${res.status}: ${detailText(data?.detail) || res.statusText}`, { status: res.status });
  }
  return data;
}

// ---------------------------------------------------------------- endpoints
export const getHealth = (opts) => request('/health', { timeoutMs: 5000, ...opts });

// Table II on direct inputs. `ers` must be the UNROUNDED ERS, as in utils/decisionRules.js.
export const postDecision = ({ components, driverState, ers }, opts) =>
  request('/decision', { method: 'POST', body: { components, driver_state: driverState, ers }, ...opts });

export const getDemoOptions = (opts) => request('/demo/options', opts);

// End-to-end assessment on real public records (labelled) plus self-reported driver inputs.
export function getDemoSnapshot(params, { explain = false, store = false, ...opts } = {}) {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== '' && v !== null && v !== undefined) q.set(k, String(v));
  if (explain) q.set('explain', 'true');
  if (store) q.set('store', 'true');
  return request(`/demo/snapshot?${q}`, { timeoutMs: explain ? EXPLAIN_TIMEOUT_MS : 30000, ...opts });
}

// A random test scenario (real/proxy/synthetic records + simulated driver and environment). `seed` repeats one
// exactly; `reportedMood` replaces the random mood with what the driver said in the conversation.
export function getDemoRandom({ seed, reportedMood, store = false } = {}, opts = {}) {
  const q = new URLSearchParams();
  if (seed) q.set('seed', String(seed));
  if (reportedMood) q.set('reported_mood', reportedMood);
  if (store) q.set('store', 'true');
  return request(`/demo/random?${q}`, { timeoutMs: 30000, ...opts });
}

// CARA's conversation. mode "briefing" summarises a new assessment; mode "chat" answers the driver's last message.
export const postChat = ({ mode = 'chat', messages = [], facts = null }, opts) =>
  request('/chat', {
    method: 'POST',
    body: { mode, messages: messages.map(({ role, content }) => ({ role, content })), ...(facts ? { facts } : {}) },
    timeoutMs: EXPLAIN_TIMEOUT_MS,
    ...opts,
  });

export const listAssessments = (limit = 20, opts) => request(`/assessments?limit=${limit}`, opts);
export const clearAssessments = (opts) => request('/assessments', { method: 'DELETE', ...opts });
export const getInsights = (days = 30, opts) => request(`/insights?days=${days}`, opts);
// Apps: YouTube search through the API (the key stays on the server). Playback is YouTube's own embedded player.
export const youtubeSearch = (q, kind = 'video', opts) =>
  request(`/apps/youtube/search?q=${encodeURIComponent(q)}&kind=${kind}&limit=8`, { timeoutMs: 15000, ...opts });
export const youtubeStatus = (opts) => request('/apps/youtube/status', opts);
// "Sign in with Google" for the YouTube app (read-only): status, start (Google's page address), sign out, and
// the driver's own lists: subscriptions, playlists, liked videos, one playlist.
export const youtubeAccount = (opts) => request('/apps/youtube/account', opts);
export const youtubeConnect = (opts) => request('/apps/youtube/account/connect', { method: 'POST', ...opts });
export const youtubeDisconnect = (opts) => request('/apps/youtube/account', { method: 'DELETE', ...opts });
export const youtubeMine = (what, id, opts) =>
  request(`/apps/youtube/mine/${what}${id ? `?id=${encodeURIComponent(id)}` : ''}`, { timeoutMs: 20000, ...opts });
// The YouTube app's home (trending in the driver's country) and channel pages (by name or channel id).
export const youtubeHome = (opts) => request('/apps/youtube/home', { timeoutMs: 15000, ...opts });
export const youtubeChannel = ({ q, id }, opts) =>
  request(`/apps/youtube/channel?${id ? `id=${encodeURIComponent(id)}` : `q=${encodeURIComponent(q)}`}`, { timeoutMs: 20000, ...opts });

// ---------------------------------------------------------------- account (sign-in, profile, avatar)
export const postLogin = (loginId, password) =>
  request('/auth/login', { method: 'POST', body: { login_id: loginId, password }, anonymous: true });
export const postRegister = ({ loginId, password, displayName }) =>
  request('/auth/register', {
    method: 'POST',
    body: { login_id: loginId, password, ...(displayName ? { display_name: displayName } : {}) },
    anonymous: true,
    timeoutMs: 30000,
  });
export const postRefresh = (refreshToken) =>
  request('/auth/refresh', { method: 'POST', body: { refresh_token: refreshToken }, anonymous: true });
export const postLogout = (accessToken) =>
  fetch(`${API_BASE}/auth/logout`, { method: 'POST', headers: { Authorization: `Bearer ${accessToken}` } }).catch(() => null);
export const getMe = (opts) => request('/me', opts);
export const postChangePassword = ({ currentPassword, newPassword }) =>
  request('/me/password', { method: 'POST', body: { current_password: currentPassword, new_password: newPassword }, timeoutMs: 30000 });
export const putMe = (fields, opts) => request('/me', { method: 'PUT', body: fields, ...opts });
export const putAvatar = (dataUrl, opts) => request('/me/avatar', { method: 'PUT', body: { data_url: dataUrl }, timeoutMs: 30000, ...opts });
export const deleteAvatar = (opts) => request('/me/avatar', { method: 'DELETE', ...opts });
export const getAssessment = (id, opts) => request(`/assessments/${encodeURIComponent(id)}`, opts);

export const explainFacts = (facts, opts) =>
  request('/explain', { method: 'POST', body: facts, timeoutMs: EXPLAIN_TIMEOUT_MS, ...opts });

// ---------------------------------------------------------------- helpers
// Does the backend's Table II result match the browser simulation? Compares the selected priority, which is what
// decides the recommendation. Returns null if either side is missing.
export function decisionsAgree(frontend, backend) {
  if (!frontend || !backend) return null;
  return frontend.priority === backend.priority;
}
